# Domains: [global, python, hud, bejson105]
"""
lib_bejson_modern_agent_slash_session_ops.py | Session transcript export (Markdown/BEJSON 105a) and message compaction helpers extracted from slash_commands.py | 10110 | 2026-12-23 | Elton Boehnen - boehnenelton2024@gmail.com - boehnenelton2024.pages.dev - github.com/boehnenelton | 09825fa8-6cc5-43a0-9c40-79b3c9c5e9ed
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, List, Optional, Tuple

from agent_core.primitives.lib_bejson_modern_agent_atomic_writer import atomic_replace_file_content
from agent_core.primitives.lib_bejson_modern_agent_core_bootstrap import (
    ResilientPIDLock,
    core_add_record_105,
    core_atomic_write,
    core_create_105a,
    core_define_field,
    core_validate,
    local_guard_redact_secrets,
    utc_now_iso,
)
from agent_core.spi.lib_bejson_modern_agent_interfaces import ProviderMessage

VERSION = 10110
_SAFE_EXPORT_FILENAME_RE = re.compile(r"^[A-Za-z0-9._-]+$")
# Supplementary patterns not yet covered by vendored local_guard.redact_secrets()
# (PEM blocks, glpat-, npm_, AKIA, xoxb-, and quoted/colon-delimited key-value secrets).
_EXPORT_SECRET_SUPPLEMENT_RE = re.compile(
    r"(-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----"
    r"|\bglpat-[A-Za-z0-9_-]{20,}|\bnpm_[A-Za-z0-9]{20,}|\bAKIA[0-9A-Z]{16}|\bxoxb-[0-9A-Za-z-]+"
    r"|(?i:\b(?:api[_-]?key|token|secret|password|passwd)\s*[=:]\s*(?:\x22[^\x22]{8,}\x22|'[^']{8,}'|[^\s,;\x22']{8,})))"
)


def _redact_export_text(text: str) -> str:
    cleaned = local_guard_redact_secrets(text, max_chars=max(len(text), 1))
    cleaned = cleaned.replace("[REDACTED_API_KEY]", "[REDACTED_SECRET]").replace("[REDACTED_TOKEN]", "[REDACTED_SECRET]")
    return _EXPORT_SECRET_SUPPLEMENT_RE.sub("[REDACTED_SECRET]", cleaned)


def _resolve_session_messages(orchestrator: Any, session_uuid: str) -> Optional[List[ProviderMessage]]:
    from agent_core.hud.lib_bejson_modern_agent_slash_commands import _resolve_session_messages as _impl
    return _impl(orchestrator, session_uuid)


def _export_session_transcript(
    ws_root: Path,
    session_uuid: str,
    messages: List[ProviderMessage],
    fmt: str,
    requested_filename: str = "",
    *,
    redact_secrets: bool = True,
) -> Tuple[bool, str]:
    """Atomically export active session messages to exports/ as Markdown or strict BEJSON 105a."""
    fmt_norm = fmt.strip().lower()
    if fmt_norm in ("markdown", "md"):
        fmt_norm = "md"
    elif fmt_norm in ("bejson", "105a", "json"):
        fmt_norm = "bejson"
    else:
        return False, f"export error: unsupported format {fmt!r} (use md or bejson)"

    exports_dir = (ws_root / "exports").resolve()
    exports_dir.mkdir(parents=True, exist_ok=True)
    ts_slug = utc_now_iso().replace(":", "").replace("-", "").replace(".", "")[:15]
    sess_slug = re.sub(r"[^A-Za-z0-9_-]", "", (session_uuid or "session")[:12]) or "session"
    default_ext = ".md" if fmt_norm == "md" else ".105a.bejson"

    if requested_filename:
        clean_name = Path(requested_filename).name
        if clean_name != requested_filename or not _SAFE_EXPORT_FILENAME_RE.match(clean_name) or clean_name in (".", ".."):
            return False, f"export denied: filename {requested_filename!r} must be a simple filename inside exports/"
        if fmt_norm == "bejson" and not clean_name.endswith(".bejson"):
            clean_name = f"{clean_name}.105a.bejson"
        elif fmt_norm == "md" and not clean_name.endswith(".md"):
            clean_name = f"{clean_name}.md"
        filename = clean_name
    else:
        filename = f"transcript_{sess_slug}_{ts_slug}{default_ext}"

    raw_dest = exports_dir / filename
    if raw_dest.is_symlink():
        return False, "export denied: destination is a symlink"
    dest = raw_dest.resolve()
    try:
        dest.relative_to(exports_dir)
    except ValueError:
        return False, "export denied: path escapes exports/ directory"

    exported_at = utc_now_iso()
    if fmt_norm == "md":
        md_lines = [
            f"# Session Transcript ({session_uuid or 'unknown'})",
            f"- Exported UTC: `{exported_at}`",
            f"- Messages: `{len(messages)}`",
            "",
        ]
        for idx, msg in enumerate(messages, start=1):
            role = str(getattr(msg, "actor_role_enum", "unknown") or "unknown")
            tool_name = str(getattr(msg, "tool_result_tool_name", "") or "")
            header = f"## {idx}. {role}" + (f" ({tool_name})" if tool_name else "")
            md_lines.append(header)
            body = str(getattr(msg, "content_text", "") or "").strip()
            if redact_secrets and body:
                body = _redact_export_text(body)
            if body:
                max_tildes = max((len(m.group(0)) for m in re.finditer(r"~+", body)), default=2)
                fence = "~" * max(3, max_tildes + 1)
                md_lines.append(f"{fence}text")
                md_lines.append(body)
                md_lines.append(fence)
            tool_calls = getattr(msg, "tool_calls", ()) or ()
            if tool_calls:
                for tc in tool_calls:
                    tc_name = re.sub(r"[`\r\n]", "", str(getattr(tc, "tool_name", "tool") or "tool"))
                    tc_id = re.sub(r"[`\r\n]", "", str(getattr(tc, "call_identifier", "") or ""))
                    md_lines.append(f"- tool_call: `{tc_name}` (`{tc_id}`)")
            md_lines.append("")
        lock = ResilientPIDLock(dest, timeout_seconds=10)
        if not lock.acquire():
            return False, f"export error: could not acquire PID lock for {dest.name}"
        try:
            atomic_replace_file_content(dest, ("\n".join(md_lines)).encode("utf-8"))
        finally:
            lock.release()
    else:
        doc = core_create_105a("SessionTranscriptExport", [])
        doc["Session_UUID"] = str(session_uuid or "")
        doc["Exported_UTC"] = exported_at
        doc["Message_Count"] = len(messages)
        for fname, ftype in (
            ("message_index", "integer"),
            ("actor_role_enum", "string"),
            ("tool_name", "string"),
            ("tool_call_count", "integer"),
            ("content_text", "string"),
        ):
            core_define_field(doc, fname, ftype)
        for idx, msg in enumerate(messages, start=1):
            role = str(getattr(msg, "actor_role_enum", "unknown") or "unknown")
            tool_name = str(getattr(msg, "tool_result_tool_name", "") or "")
            tool_calls = getattr(msg, "tool_calls", ()) or ()
            body = str(getattr(msg, "content_text", "") or "")
            if redact_secrets and body:
                body = _redact_export_text(body)
            core_add_record_105(doc, [idx, role, tool_name, len(tool_calls), body])
        core_validate(doc)
        lock = ResilientPIDLock(dest, timeout_seconds=10)
        if not lock.acquire():
            return False, f"export error: could not acquire PID lock for {dest.name}"
        try:
            core_atomic_write(str(dest), doc)
        finally:
            lock.release()

    rel_display = dest.relative_to(ws_root.resolve()).as_posix()
    return True, f"Exported {len(messages)} message(s) ({fmt_norm}) -> {rel_display}"


def _compact_session_messages(
    orchestrator: Any,
    session_uuid: str,
    keep_tail: int = 4,
) -> Tuple[bool, str]:
    """Compact older in-memory session messages into a single summary message."""
    messages = _resolve_session_messages(orchestrator, session_uuid)
    if messages is None:
        return False, "compact error: no active session attached"
    keep = max(1, min(50, int(keep_tail)))
    before_count = len(messages)
    if before_count <= keep:
        return True, f"No compaction needed ({before_count} message(s) <= keep_tail={keep})."

    before_chars = sum(len(str(getattr(m, "content_text", "") or "")) for m in messages)
    older = messages[:-keep]
    tail = messages[-keep:]

    role_counts: dict[str, int] = {}
    highlights: List[str] = []
    for msg in older:
        role = str(getattr(msg, "actor_role_enum", "unknown") or "unknown")
        role_counts[role] = role_counts.get(role, 0) + 1
        snippet = " ".join(str(getattr(msg, "content_text", "") or "").split())
        if snippet and len(highlights) < 8:
            highlights.append(f"- [{role}] {snippet[:140]}")

    summary_lines = [
        f"[COMPACTED CONTEXT SUMMARY | {utc_now_iso()}]",
        f"Compacted {len(older)} earlier message(s): "
        + ", ".join(f"{r}={c}" for r, c in sorted(role_counts.items())),
    ]
    if highlights:
        summary_lines.append("Key earlier excerpts:")
        summary_lines.extend(highlights)
    summary_text = "\n".join(summary_lines)

    compacted_list = [
        ProviderMessage(actor_role_enum="USER", content_text=summary_text),
        *tail,
    ]
    sess_map = getattr(orchestrator, "_session_messages", None)
    if isinstance(sess_map, dict):
        sess_map[session_uuid] = compacted_list

    after_chars = sum(len(str(getattr(m, "content_text", "") or "")) for m in compacted_list)
    return (
        True,
        f"Compacted session {session_uuid[:12]}: {before_count} -> {len(compacted_list)} message(s) "
        f"({before_chars} -> {after_chars} chars, kept last {keep}).",
    )
