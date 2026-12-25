# Domains: [global, python, bejson105, libraries_105]
"""
lib_bejson_modern_agent_hud_confirmation_bridge.py | Request-bound fail-closed confirmation bridge (I9/M1/D7) | 10109 | 2026-12-02 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e7a8b674-bad7-4777-b380-e4a2a171cfa5
"""
from __future__ import annotations
import logging
_AST_AUDIT_LOG = logging.getLogger(__name__)

import asyncio
import hashlib
import secrets
import time
from dataclasses import dataclass
from typing import Dict, Optional

from agent_core.hud.lib_bejson_modern_agent_hud_redactor import HudRedactor
from agent_core.lib_bejson_modern_agent_constants import (
    HUD_CONFIRM_ARMING_DELAY_SEC,
    HUD_CONFIRM_GUARD_MARGIN_SEC,
    HUD_CONFIRM_NONCE_HEX_LEN,
    HUD_CONFIRM_RESULT_APPROVED,
    HUD_CONFIRM_RESULT_DECLINED,
    HUD_CONFIRM_RESULT_TIMEOUT,
)
from agent_core.spi.lib_bejson_modern_agent_hud_interfaces import (
    FEEDBACK_KIND_ERROR,
    HUD_EVENT_CONFIRM_REQUESTED,
    HUD_EVENT_CONFIRM_RESOLVED,
    HUD_EVENT_FEEDBACK_SET,
    HudEvent,
    TelemetryBusInterface,
)

VERSION = 10109


@dataclass
class _PendingEntry:
    request_id: str
    session_uuid: str
    future: asyncio.Future
    nonce: str
    tool_name: str
    risk_level: str
    reason: str
    sanitized_args_preview: str
    arm_after: float
    deadline: float


class HudConfirmationBridge:
    """Bridges Tier 5 PolicyConfirmationDispatcher decision_callback to Tier 7 HUD."""

    def __init__(
        self,
        bus: TelemetryBusInterface,
        interactive_enabled: bool,
        timeout_seconds: float = 10.0,
        redactor: Optional[HudRedactor] = None,
        arming_delay_seconds: float = HUD_CONFIRM_ARMING_DELAY_SEC,
    ):
        self._bus = bus
        self._interactive_enabled = bool(interactive_enabled)
        self.timeout_seconds = float(timeout_seconds)
        self._redactor = redactor or HudRedactor()
        self._arming_delay_seconds = float(arming_delay_seconds)
        self._pending: Dict[str, _PendingEntry] = {}
        self._active_session_uuid = ""

    @property
    def interactive_enabled(self) -> bool:
        return self._interactive_enabled

    def register_secret(self, secret: str) -> None:
        """Register a sensitive secret token with the confirmation preview redactor."""
        self._redactor.register_secret(secret)

    def set_active_session(self, session_uuid: str) -> None:
        self._active_session_uuid = str(session_uuid or "")

    def pending_count(self) -> int:
        return len(self._pending)

    def _focused_pending(self) -> Optional[_PendingEntry]:
        if not self._pending:
            return None
        if self._active_session_uuid:
            matching = [e for e in self._pending.values() if e.session_uuid == self._active_session_uuid]
            if matching:
                return matching[-1]
        return list(self._pending.values())[-1]

    def _emit(self, event_type: str, payload: dict, session_uuid: str = "") -> None:
        if self._bus is None:
            return
        try:
            self._bus.emit_nowait(
                HudEvent(
                    ts_monotonic=0.0,
                    ts_utc="",
                    event_seq=0,
                    session_uuid=session_uuid or self._active_session_uuid,
                    tier_origin="T7",
                    event_type=event_type,
                    payload=payload,
                )
            )
        except Exception as _exc:
            _AST_AUDIT_LOG.debug("suppressed error in %s:%d: %s", __name__, 106, _exc)

    def _feedback_error(self, message: str) -> None:
        self._emit(HUD_EVENT_FEEDBACK_SET, {"kind": FEEDBACK_KIND_ERROR, "raw_message": message})

    async def decision_callback(self, action_request: Any, assessment: Any) -> str:
        if not self._interactive_enabled:
            return HUD_CONFIRM_RESULT_DECLINED

        request_id = secrets.token_hex(8)
        nonce = hashlib.sha256(request_id.encode("utf-8")).hexdigest()[:HUD_CONFIRM_NONCE_HEX_LEN]
        now = time.monotonic()
        future = asyncio.get_running_loop().create_future()

        tool_call = getattr(action_request, "tool_call", None)
        tool_name = str(getattr(tool_call, "tool_name", getattr(action_request, "tool_name", "unknown")))
        raw_args = getattr(tool_call, "arguments", getattr(action_request, "arguments", {}))
        session_uuid = str(getattr(action_request, "session_uuid", ""))
        risk_level = str(getattr(assessment, "risk_level_enum", getattr(assessment, "risk_level", "HIGH")))
        reason = str(getattr(assessment, "reason_text", getattr(assessment, "reason", "")))

        entry = _PendingEntry(
            request_id=request_id,
            session_uuid=session_uuid,
            future=future,
            nonce=nonce,
            tool_name=tool_name,
            risk_level=risk_level,
            reason=reason,
            sanitized_args_preview=self._redactor.redact_text(str(raw_args))[:240],
            arm_after=now + self._arming_delay_seconds,
            deadline=now + self.timeout_seconds,
        )
        self._pending[request_id] = entry
        self._emit(
            HUD_EVENT_CONFIRM_REQUESTED,
            {
                "request_id": request_id,
                "confirm_nonce": nonce,
                "session_uuid": entry.session_uuid,
                "tool_name": entry.tool_name,
                "risk_level": entry.risk_level,
                "reason": entry.reason,
                "sanitized_args_preview": entry.sanitized_args_preview,
                "arm_after_monotonic": entry.arm_after,
                "deadline_monotonic": entry.deadline,
            },
            session_uuid=entry.session_uuid,
        )
        try:
            return await asyncio.wait_for(
                future,
                self.timeout_seconds + HUD_CONFIRM_GUARD_MARGIN_SEC,
            )
        except asyncio.TimeoutError:
            self._resolve(request_id, HUD_CONFIRM_RESULT_TIMEOUT, status="TIMEOUT")
            return HUD_CONFIRM_RESULT_TIMEOUT
        except asyncio.CancelledError:
            self._resolve(request_id, None, status="CANCELLED")
            raise

    def set_interactive_enabled(self, enabled: bool) -> None:
        self._interactive_enabled = bool(enabled)
        if not self._interactive_enabled:
            for request_id in list(self._pending):
                self._resolve(request_id, HUD_CONFIRM_RESULT_DECLINED, status="DECLINED")

    def submit_operator_input(self, raw_input: str) -> Optional[str]:
        entry = self._focused_pending()
        if entry is None:
            return None
        text = raw_input.strip().lower()
        if text in ("n", "no"):
            self._resolve(entry.request_id, HUD_CONFIRM_RESULT_DECLINED, status="DECLINED")
            return HUD_CONFIRM_RESULT_DECLINED
        if text in (f"y {entry.nonce}", f"yes {entry.nonce}"):
            if time.monotonic() < entry.arm_after:
                self._feedback_error("too early - prompt is still arming")
                return None
            self._resolve(entry.request_id, HUD_CONFIRM_RESULT_APPROVED, status="APPROVED")
            return HUD_CONFIRM_RESULT_APPROVED
        self._feedback_error(f"ignored; approve with: y {entry.nonce}")
        return None

    def _resolve(self, request_id: str, result: Optional[str], status: str) -> None:
        entry = self._pending.pop(request_id, None)
        if entry is None:
            return
        if result is not None and not entry.future.done():
            entry.future.set_result(result)
        self._emit(
            HUD_EVENT_CONFIRM_RESOLVED,
            {"request_id": request_id, "status": status},
            session_uuid=entry.session_uuid,
        )
