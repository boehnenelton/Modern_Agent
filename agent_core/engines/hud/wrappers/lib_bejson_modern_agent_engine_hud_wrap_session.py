# Domains: [global, python, bejson105, libraries_105]
"""
lib_bejson_modern_agent_engine_hud_wrap_session.py | Failure-proof HUD telemetry decorator for SessionManagerInterface (D11/I5) | 10109 | 2026-12-02 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
"""
from __future__ import annotations
import logging
_AST_AUDIT_LOG = logging.getLogger(__name__)

from pathlib import Path
from typing import Any, List, Mapping, Optional

from agent_core.spi.lib_bejson_modern_agent_hud_interfaces import (
    HUD_EVENT_SESSION_CREATED,
    HUD_EVENT_STATE_CHANGED,
    HudEvent,
)
from agent_core.spi.lib_bejson_modern_agent_interfaces import (
    AuditCompletionRequest,
    AuditIntentRequest,
    EngineLifecycleMixin,
    ProviderMessage,
    SessionManagerInterface,
    SessionStateContext,
    TurnRequest,
)

VERSION = 10109


class SessionTelemetryWrapper(EngineLifecycleMixin, SessionManagerInterface):
    """Observes SessionManagerInterface without altering return values or raising."""

    def __init__(self, inner: SessionManagerInterface, config: Any = None, telemetry_bus: Any = None, **ignored: Any):
        self._inner = inner
        self._config = config
        self._bus = telemetry_bus

    def _emit(self, event_type: str, payload: Mapping[str, Any], session_uuid: str) -> None:
        if self._bus is None:
            return
        try:
            self._bus.emit_nowait(HudEvent(0.0, "", 0, session_uuid, "T3", event_type, payload=payload))
        except Exception as _exc:
            _AST_AUDIT_LOG.debug("suppressed error in %s:%d: %s", __name__, 41, _exc)

    async def create_session(
        self,
        working_directory_path: Path,
        environment: Mapping[str, str],
        session_uuid: Optional[str] = None,
    ) -> SessionStateContext:
        ctx = await self._inner.create_session(working_directory_path, environment, session_uuid=session_uuid)
        self._emit(
            HUD_EVENT_SESSION_CREATED,
            {"session_uuid": ctx.session_uuid, "state_enum": ctx.state_enum},
            ctx.session_uuid,
        )
        return ctx

    def get_session(self, session_uuid: str) -> SessionStateContext:
        return self._inner.get_session(session_uuid)

    async def swap_context(self, expected_context: SessionStateContext, new_context: SessionStateContext) -> None:
        await self._inner.swap_context(expected_context, new_context)

    async def transition_state(self, session_uuid: str, target_state: str) -> SessionStateContext:
        ctx = await self._inner.transition_state(session_uuid, target_state)
        self._emit(
            HUD_EVENT_STATE_CHANGED,
            {"session_uuid": session_uuid, "state_enum": ctx.state_enum, "target_state": target_state},
            session_uuid,
        )
        return ctx

    async def commit_turn(self, session_uuid: str, turn_request: TurnRequest) -> str:
        return await self._inner.commit_turn(session_uuid, turn_request)

    async def record_intent(self, session_uuid: str, intent_request: AuditIntentRequest) -> str:
        return await self._inner.record_intent(session_uuid, intent_request)

    async def record_completion(self, session_uuid: str, completion_request: AuditCompletionRequest) -> str:
        return await self._inner.record_completion(session_uuid, completion_request)

    def is_revert_locked(self, session_uuid: str, from_turn_uuid: str) -> bool:
        return self._inner.is_revert_locked(session_uuid, from_turn_uuid)

    def list_active_sessions(self) -> List[SessionStateContext]:
        return self._inner.list_active_sessions()

    def hydrate_messages(self, session_uuid: str, max_turns: int = 200) -> List[ProviderMessage]:
        return self._inner.hydrate_messages(session_uuid, max_turns=max_turns)

    async def compact_session(self, session_uuid: str, summary_text: str, kept_tail_turns: int = 4) -> str:
        return await self._inner.compact_session(session_uuid, summary_text, kept_tail_turns=kept_tail_turns)

    def health_check(self) -> Any:
        return self._inner.health_check()

    def capabilities(self) -> Any:
        return self._inner.capabilities()

    def close(self) -> Any:
        return self._inner.close()

    def __getattr__(self, item: str) -> Any:
        return getattr(self._inner, item)
