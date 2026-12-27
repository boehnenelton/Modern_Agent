# Domains: [global, python, bejson105, libraries_105]
"""
lib_bejson_modern_agent_loop_detector.py | TurnStepEvent, rolling SHA-256 LoopDetector (identical repeats, A->B->A->B oscillation, error streaks), and hybrid read-only/mutating tool batch partitioning | 10110 | 2026-12-27 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | 4d2f8b7a-6c1e-4b93-a2e1-9f3c7d5e8a10
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any, List, Mapping, Optional, Sequence, Tuple

from agent_core.action.lib_bejson_modern_agent_gatekeeper import risk_rank
from agent_core.spi.lib_bejson_modern_agent_interfaces import (
    SIDE_EFFECT_READ_ONLY,
    TurnOutcome,
)

VERSION = 10110

TURN_EVENT_STARTED = "turn_started"
TURN_EVENT_PROVIDER_RESPONSE = "provider_response"
TURN_EVENT_TOOL_BATCH_STARTED = "tool_batch_started"
TURN_EVENT_TOOL_RESULT = "tool_result"
TURN_EVENT_LOOP_DETECTED = "loop_detected"
TURN_EVENT_COMPLETED = "turn_completed"
TURN_EVENT_FAILED = "turn_failed"
TURN_EVENT_CANCELLED = "turn_cancelled"


@dataclass(frozen=True)
class TurnStepEvent:
    """Typed lifecycle event yielded by MultiSessionOrchestrator.run_turn_stream()."""
    event_type: str
    session_uuid: str
    iteration: int = 0
    payload: Mapping[str, Any] = field(default_factory=dict)
    outcome: Optional[TurnOutcome] = None


@dataclass(frozen=True)
class LoopDetectionVerdict:
    """Structured result emitted by LoopDetector when a repeating or oscillating loop is found."""
    loop_detected: bool
    pattern: str = ""
    signature: str = ""
    repeat_count: int = 0
    diagnostic: str = ""


def canonical_tool_call_signature(tool_name: str, arguments: Mapping[str, Any]) -> str:
    """Return a deterministic SHA-256 hex digest for (tool_name, canonical_json_args)."""
    payload = {"tool": str(tool_name), "args": dict(arguments or {})}
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8", errors="replace")).hexdigest()


def canonical_error_signature(tool_name: str, exit_code: int, output_text: str) -> str:
    """Return a deterministic SHA-256 hex digest for a non-zero tool error outcome."""
    normalized = " ".join(str(output_text or "").strip().split())[:512]
    payload = {"tool": str(tool_name), "exit_code": int(exit_code), "error": normalized}
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8", errors="replace")).hexdigest()


class LoopDetector:
    """Detects identical tool call repeats (3x), A->B->A->B oscillation, and repeated identical errors within a turn."""

    def __init__(
        self,
        *,
        max_identical_repeats: int = 3,
        max_error_repeats: int = 3,
        history_window: int = 32,
    ) -> None:
        self.max_identical_repeats = max(2, int(max_identical_repeats))
        self.max_error_repeats = max(2, int(max_error_repeats))
        self.history_window = max(8, int(history_window))
        self._call_history: List[Tuple[str, str]] = []  # (sig_hex, tool_name)
        self._error_streak_sig: str = ""
        self._error_streak_count: int = 0

    def reset(self) -> None:
        self._call_history.clear()
        self._error_streak_sig = ""
        self._error_streak_count = 0

    def record_call(self, tool_name: str, arguments: Mapping[str, Any]) -> LoopDetectionVerdict:
        sig = canonical_tool_call_signature(tool_name, arguments)
        self._call_history.append((sig, str(tool_name)))
        if len(self._call_history) > self.history_window:
            del self._call_history[: len(self._call_history) - self.history_window]

        # 1. Trailing identical repeats (e.g. A -> A -> A)
        trailing = 0
        for prev_sig, _ in reversed(self._call_history):
            if prev_sig == sig:
                trailing += 1
            else:
                break
        if trailing >= self.max_identical_repeats:
            return LoopDetectionVerdict(
                loop_detected=True,
                pattern="identical_repeat",
                signature=sig[:16],
                repeat_count=trailing,
                diagnostic=(
                    f"LoopDetector halted turn: tool '{tool_name}' repeated identical call "
                    f"{trailing} times (sig={sig[:16]})."
                ),
            )

        # 2. Two-call oscillation (A -> B -> A -> B)
        if len(self._call_history) >= 4:
            (s4, n4), (s3, n3), (s2, n2), (s1, n1) = self._call_history[-4:]
            if s4 == s2 and s3 == s1 and s2 != s1:
                pair_sig = f"{s2[:8]}<->{s1[:8]}"
                return LoopDetectionVerdict(
                    loop_detected=True,
                    pattern="oscillation_ab",
                    signature=pair_sig,
                    repeat_count=2,
                    diagnostic=(
                        f"LoopDetector halted turn: oscillating tool sequence "
                        f"'{n4}' -> '{n3}' -> '{n2}' -> '{n1}' ({pair_sig})."
                    ),
                )

        return LoopDetectionVerdict(loop_detected=False)

    def record_error(self, tool_name: str, exit_code: int, output_text: str) -> LoopDetectionVerdict:
        if int(exit_code) == 0:
            self._error_streak_sig = ""
            self._error_streak_count = 0
            return LoopDetectionVerdict(loop_detected=False)

        sig = canonical_error_signature(tool_name, exit_code, output_text)
        if sig == self._error_streak_sig:
            self._error_streak_count += 1
        else:
            self._error_streak_sig = sig
            self._error_streak_count = 1

        if self._error_streak_count >= self.max_error_repeats:
            return LoopDetectionVerdict(
                loop_detected=True,
                pattern="identical_error_repeat",
                signature=sig[:16],
                repeat_count=self._error_streak_count,
                diagnostic=(
                    f"LoopDetector halted turn: tool '{tool_name}' failed with identical error "
                    f"(exit={exit_code}) {self._error_streak_count} consecutive times (sig={sig[:16]})."
                ),
            )
        return LoopDetectionVerdict(loop_detected=False)


def is_concurrent_read_only_eligible(assessment: Any, require_confirm_from: str) -> bool:
    """Return True only when a tool call is strictly read-only, allowed, and needs no interactive confirmation."""
    if getattr(assessment, "denied", True):
        return False
    if getattr(assessment, "side_effect_class_enum", "") != SIDE_EFFECT_READ_ONLY:
        return False
    if risk_rank(getattr(assessment, "risk_level_enum", "HIGH")) >= risk_rank(require_confirm_from):
        return False
    return True


def partition_tool_calls_for_scheduling(
    assessed_calls: Sequence[Tuple[Any, Any, Any]],
    require_confirm_from: str,
) -> List[Tuple[bool, List[Tuple[Any, Any, Any]]]]:
    """
    Partition (tool_call, action_request, assessment) triples into ordered execution batches.

    Contiguous read-only, non-denied, below-confirmation calls are grouped into (True, batch)
    for concurrent asyncio.gather() dispatch. Every mutating, denied, or confirmation-gated
    call is isolated in its own (False, [item]) sequential batch.
    """
    batches: List[Tuple[bool, List[Tuple[Any, Any, Any]]]] = []
    current_ro: List[Tuple[Any, Any, Any]] = []

    for item in assessed_calls:
        _, _, assessment = item
        if is_concurrent_read_only_eligible(assessment, require_confirm_from):
            current_ro.append(item)
        else:
            if current_ro:
                batches.append((True, current_ro))
                current_ro = []
            batches.append((False, [item]))

    if current_ro:
        batches.append((True, current_ro))

    return batches
