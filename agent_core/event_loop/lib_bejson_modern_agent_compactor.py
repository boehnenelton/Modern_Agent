# Domains: [global, python, bejson105, libraries_105]
"""
lib_bejson_modern_agent_compactor.py | Five-Stage Pre-Call Context Compaction Pipeline (Budget Guard, Microcompact Blob Spill, Snip, Context Collapse, Auto-Compact) for Modern_Agent | 10110 | 2026-12-20 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | 4f8a2d19-6c3e-4b91-a705-9e2d1c8b3f64
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Set, Tuple

from agent_core.primitives.lib_bejson_modern_agent_atomic_writer import atomic_replace_file_content
from agent_core.spi.lib_bejson_modern_agent_interfaces import (
    ACTOR_ROLE_MODEL,
    ACTOR_ROLE_TOOL,
    ACTOR_ROLE_USER,
    ProviderMessage,
)

VERSION = 10110
LOGGER = logging.getLogger("modern_agent.compactor")

DEFAULT_CONTEXT_TOKEN_BUDGET: int = 128000
DEFAULT_MICROCOMPACT_CHAR_LIMIT: int = 4096
DEFAULT_MICROCOMPACT_PREVIEW_CHARS: int = 600
DEFAULT_MICROCOMPACT_PROTECT_RECENT_TURNS: int = 2
SNIP_UTILIZATION_THRESHOLD: float = 0.65
COLLAPSE_UTILIZATION_THRESHOLD: float = 0.78
AUTOCOMPACT_UTILIZATION_THRESHOLD: float = 0.88
COLLAPSE_PROTECT_RECENT_TURNS: int = 4
CHARS_PER_TOKEN_ESTIMATE: int = 4

_MICROCOMPACT_MARKER = "[MICROCOMPACT:"
_SNIP_MARKER = "[SNIPPED:"
_READ_ONLY_TOOL_NAMES: Set[str] = {
    "read_file",
    "list_directory",
    "list_dir",
    "search_files",
    "grep",
    "find_files",
    "git_status",
    "git_diff",
    "git_log",
    "stat_file",
}
_PATH_PATTERN = re.compile(r"(?:[A-Za-z0-9_.\-]+/)+[A-Za-z0-9_.\-]+\.[A-Za-z0-9]{1,8}")
_CHECKLIST_PATTERN = re.compile(r"^\s*[-*]\s*\[[ xX/]\]\s+.+$", re.MULTILINE)
_ERROR_LINE_PATTERN = re.compile(
    r"^.*(?:error|exception|traceback|failed|errno|exit_code=[1-9]).*$",
    re.IGNORECASE | re.MULTILINE,
)


@dataclass(frozen=True)
class CompactionReport:
    """Telemetry record describing which compaction stages executed before a provider call."""

    stages_applied: Tuple[str, ...] = ()
    before_tokens: int = 0
    after_tokens: int = 0
    before_messages: int = 0
    after_messages: int = 0
    blobs_spilled: int = 0
    blob_paths: Tuple[str, ...] = ()
    snipped_count: int = 0
    collapsed_count: int = 0
    auto_compacted: bool = False
    utilization_before: float = 0.0
    utilization_after: float = 0.0


def _estimate_message_chars(message: ProviderMessage) -> int:
    total = len(message.content_text or "")
    for tc in message.tool_calls or ():
        total += len(getattr(tc, "tool_name", "") or "")
        args = getattr(tc, "arguments", None)
        if args:
            try:
                total += len(json.dumps(args, sort_keys=True, default=str))
            except Exception:  # noqa: BLE001
                total += len(str(args))
    return total


def _user_turn_cutoff_index(messages: Sequence[ProviderMessage], protect_recent_turns: int) -> int:
    """Return the index before which messages are older than `protect_recent_turns` USER turns."""
    if protect_recent_turns <= 0:
        return len(messages)
    user_indices = [idx for idx, m in enumerate(messages) if m.actor_role_enum == ACTOR_ROLE_USER]
    if len(user_indices) <= protect_recent_turns:
        return 0
    return user_indices[-protect_recent_turns]


def _extract_tool_call_targets(messages: Sequence[ProviderMessage]) -> Dict[str, Tuple[str, str]]:
    """Map tool_call_identifier -> (tool_name, target_path_or_key) for read-only deduplication."""
    targets: Dict[str, Tuple[str, str]] = {}
    for msg in messages:
        if msg.actor_role_enum != ACTOR_ROLE_MODEL:
            continue
        for tc in msg.tool_calls or ():
            call_id = str(getattr(tc, "call_identifier", "") or "")
            tool_name = str(getattr(tc, "tool_name", "") or "")
            args = getattr(tc, "arguments", None) or {}
            if not call_id or not tool_name:
                continue
            target_key = ""
            if isinstance(args, dict):
                for key in ("path", "file_path", "target_path", "directory", "pattern"):
                    if key in args and args[key]:
                        target_key = str(args[key])
                        break
            targets[call_id] = (tool_name, target_key)
    return targets


class ContextCompactor:
    """Five-stage deterministic pre-call compaction pipeline with atomic microcompact blob spill."""

    def __init__(
        self,
        *,
        microcompact_char_limit: int = DEFAULT_MICROCOMPACT_CHAR_LIMIT,
        microcompact_preview_chars: int = DEFAULT_MICROCOMPACT_PREVIEW_CHARS,
        microcompact_protect_turns: int = DEFAULT_MICROCOMPACT_PROTECT_RECENT_TURNS,
        snip_threshold: float = SNIP_UTILIZATION_THRESHOLD,
        collapse_threshold: float = COLLAPSE_UTILIZATION_THRESHOLD,
        autocompact_threshold: float = AUTOCOMPACT_UTILIZATION_THRESHOLD,
        collapse_protect_turns: int = COLLAPSE_PROTECT_RECENT_TURNS,
    ) -> None:
        self.microcompact_char_limit = max(256, int(microcompact_char_limit))
        self.microcompact_preview_chars = max(120, int(microcompact_preview_chars))
        self.microcompact_protect_turns = max(0, int(microcompact_protect_turns))
        self.snip_threshold = float(snip_threshold)
        self.collapse_threshold = float(collapse_threshold)
        self.autocompact_threshold = float(autocompact_threshold)
        self.collapse_protect_turns = max(1, int(collapse_protect_turns))

    @staticmethod
    def estimate_tokens(
        messages: Sequence[ProviderMessage],
        system_instruction_text: str = "",
    ) -> int:
        """Estimate active prompt tokens using deterministic chars // 4 heuristic."""
        total_chars = len(system_instruction_text or "")
        for msg in messages:
            total_chars += _estimate_message_chars(msg)
        return total_chars // CHARS_PER_TOKEN_ESTIMATE

    def _stage2_microcompact(
        self,
        messages: List[ProviderMessage],
        blob_dir: Optional[Path],
    ) -> Tuple[List[ProviderMessage], int, List[str]]:
        """Spill oversized older TOOL outputs (> char limit, older than N user turns) to disk."""
        if blob_dir is None:
            return messages, 0, []
        cutoff = _user_turn_cutoff_index(messages, self.microcompact_protect_turns)
        if cutoff <= 0:
            return messages, 0, []

        spilled_count = 0
        blob_paths: List[str] = []
        half = self.microcompact_preview_chars // 2
        updated: List[ProviderMessage] = list(messages)

        for idx in range(cutoff):
            msg = updated[idx]
            if msg.actor_role_enum != ACTOR_ROLE_TOOL:
                continue
            text = msg.content_text or ""
            if len(text) <= self.microcompact_char_limit or _MICROCOMPACT_MARKER in text:
                continue
            raw_bytes = text.encode("utf-8")
            digest = hashlib.sha256(raw_bytes).hexdigest()
            blob_path = Path(blob_dir) / f"{digest}.txt"
            if not blob_path.exists():
                atomic_replace_file_content(blob_path, raw_bytes)
            head = text[:half]
            tail = text[-half:]
            compact_text = (
                f"{head}\n... {_MICROCOMPACT_MARKER} spilled {len(text)} chars to {blob_path.as_posix()}] ...\n{tail}"
            )
            updated[idx] = replace(msg, content_text=compact_text)
            spilled_count += 1
            blob_paths.append(str(blob_path))

        return updated, spilled_count, blob_paths

    def _stage3_snip(
        self,
        messages: List[ProviderMessage],
    ) -> Tuple[List[ProviderMessage], int]:
        """Replace superseded duplicate read-only tool outputs targeting the same file path."""
        targets = _extract_tool_call_targets(messages)
        seen_latest: Set[Tuple[str, str]] = set()
        snipped = 0
        updated: List[ProviderMessage] = list(messages)

        # Walk backward so the newest read of each (tool_name, path) is preserved
        for idx in range(len(updated) - 1, -1, -1):
            msg = updated[idx]
            if msg.actor_role_enum != ACTOR_ROLE_TOOL:
                continue
            if _SNIP_MARKER in (msg.content_text or ""):
                continue
            call_id = msg.tool_result_call_identifier
            tool_name = msg.tool_result_tool_name
            target_key = ""
            if call_id and call_id in targets:
                tool_name, target_key = targets[call_id]
            if tool_name not in _READ_ONLY_TOOL_NAMES or not target_key:
                continue
            dedup_key = (tool_name, target_key)
            if dedup_key in seen_latest:
                updated[idx] = replace(
                    msg,
                    content_text=f"{_SNIP_MARKER} superseded {tool_name} output for {target_key}]",
                )
                snipped += 1
            else:
                seen_latest.add(dedup_key)

        return updated, snipped

    def _stage4_collapse(
        self,
        messages: List[ProviderMessage],
    ) -> Tuple[List[ProviderMessage], int]:
        """Fold completed tool-call loops older than `collapse_protect_turns` into 1-line digests."""
        cutoff = _user_turn_cutoff_index(messages, self.collapse_protect_turns)
        if cutoff <= 0:
            return messages, 0

        head = messages[:cutoff]
        tail = messages[cutoff:]
        collapsed_head: List[ProviderMessage] = []
        collapsed_count = 0
        idx = 0
        while idx < len(head):
            msg = head[idx]
            if msg.actor_role_enum == ACTOR_ROLE_MODEL and msg.tool_calls:
                tool_names = [str(getattr(tc, "tool_name", "tool")) for tc in msg.tool_calls]
                j = idx + 1
                tool_chars = 0
                while j < len(head) and head[j].actor_role_enum == ACTOR_ROLE_TOOL:
                    tool_chars += len(head[j].content_text or "")
                    j += 1
                digest_line = (
                    f"[COLLAPSED TOOL LOOP: {', '.join(tool_names)} -> {j - idx - 1} result(s), {tool_chars} chars]"
                )
                collapsed_head.append(ProviderMessage(actor_role_enum=ACTOR_ROLE_MODEL, content_text=digest_line))
                collapsed_count += j - idx
                idx = j
                continue
            collapsed_head.append(msg)
            idx += 1

        if collapsed_count == 0:
            return messages, 0
        return collapsed_head + list(tail), collapsed_count

    def _stage5_autocompact(
        self,
        messages: List[ProviderMessage],
    ) -> Tuple[List[ProviderMessage], bool]:
        """Summarize older messages into a structured summary preserving checklist, files, and errors."""
        cutoff = _user_turn_cutoff_index(messages, self.collapse_protect_turns)
        if cutoff <= 1:
            return messages, False

        older = messages[:cutoff]
        tail = messages[cutoff:]

        checklists: List[str] = []
        files_seen: List[str] = []
        errors_seen: List[str] = []
        turn_snippets: List[str] = []

        for msg in older:
            text = (msg.content_text or "").strip()
            if not text:
                continue
            for item in _CHECKLIST_PATTERN.findall(text):
                cleaned = item.strip()
                if cleaned not in checklists:
                    checklists.append(cleaned)
            for path_match in _PATH_PATTERN.findall(text):
                if path_match not in files_seen:
                    files_seen.append(path_match)
            for err_line in _ERROR_LINE_PATTERN.findall(text):
                trimmed_err = err_line.strip()[:160]
                if trimmed_err and trimmed_err not in errors_seen:
                    errors_seen.append(trimmed_err)
            if msg.actor_role_enum in (ACTOR_ROLE_USER, ACTOR_ROLE_MODEL):
                snippet = " ".join(text.split())[:140]
                turn_snippets.append(f"- {msg.actor_role_enum}: {snippet}")

        summary_parts: List[str] = [
            f"[AUTO-COMPACT SUMMARY: condensed {len(older)} earlier message(s)]",
        ]
        if checklists:
            summary_parts.append("Active Checklist:\n" + "\n".join(checklists[:12]))
        if files_seen:
            summary_parts.append("Referenced Files: " + ", ".join(files_seen[:20]))
        if errors_seen:
            summary_parts.append("Unresolved Errors:\n" + "\n".join(f"- {e}" for e in errors_seen[:8]))
        if turn_snippets:
            summary_parts.append("Earlier Turns:\n" + "\n".join(turn_snippets[-8:]))

        summary_msg = ProviderMessage(
            actor_role_enum=ACTOR_ROLE_USER,
            content_text="\n".join(summary_parts),
        )
        return [summary_msg] + list(tail), True

    def compact_messages(
        self,
        messages: Sequence[ProviderMessage],
        token_budget: int = DEFAULT_CONTEXT_TOKEN_BUDGET,
        blob_dir: Optional[Path] = None,
        system_instruction_text: str = "",
    ) -> Tuple[List[ProviderMessage], CompactionReport]:
        """Run the 5-stage compaction pipeline and return (compacted_messages, CompactionReport)."""
        budget = max(1, int(token_budget))
        working = list(messages)
        before_messages = len(working)
        before_tokens = self.estimate_tokens(working, system_instruction_text)
        utilization_before = round(before_tokens / budget, 4)

        stages_applied: List[str] = []
        blobs_spilled = 0
        blob_paths: List[str] = []
        snipped_count = 0
        collapsed_count = 0
        auto_compacted = False

        # Stage 2: Microcompact oversized older TOOL outputs (always runs to prevent single-output bloat)
        working, blobs_spilled, blob_paths = self._stage2_microcompact(working, blob_dir)
        if blobs_spilled > 0:
            stages_applied.append("microcompact")

        # Stage 3: Snip duplicate older read-only tool outputs at > 65% utilization
        current_tokens = self.estimate_tokens(working, system_instruction_text)
        if (current_tokens / budget) > self.snip_threshold:
            working, snipped_count = self._stage3_snip(working)
            if snipped_count > 0:
                stages_applied.append("snip")

        # Stage 4: Collapse older completed tool loops at > 78% utilization
        current_tokens = self.estimate_tokens(working, system_instruction_text)
        if (current_tokens / budget) > self.collapse_threshold:
            working, collapsed_count = self._stage4_collapse(working)
            if collapsed_count > 0:
                stages_applied.append("context_collapse")

        # Stage 5: Auto-Compact older history at > 88% utilization
        current_tokens = self.estimate_tokens(working, system_instruction_text)
        if (current_tokens / budget) > self.autocompact_threshold:
            working, auto_compacted = self._stage5_autocompact(working)
            if auto_compacted:
                stages_applied.append("auto_compact")

        after_tokens = self.estimate_tokens(working, system_instruction_text)
        utilization_after = round(after_tokens / budget, 4)
        report = CompactionReport(
            stages_applied=tuple(stages_applied),
            before_tokens=before_tokens,
            after_tokens=after_tokens,
            before_messages=before_messages,
            after_messages=len(working),
            blobs_spilled=blobs_spilled,
            blob_paths=tuple(blob_paths),
            snipped_count=snipped_count,
            collapsed_count=collapsed_count,
            auto_compacted=auto_compacted,
            utilization_before=utilization_before,
            utilization_after=utilization_after,
        )
        return working, report
