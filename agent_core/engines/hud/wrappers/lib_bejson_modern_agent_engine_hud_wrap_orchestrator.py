# Domains: [global, python, bejson105, libraries_105]
"""
lib_bejson_modern_agent_engine_hud_wrap_orchestrator.py | Failure-proof HUD telemetry decorator for OrchestratorInterface (D11/I5) | 10109 | 2026-12-02 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
"""
from __future__ import annotations
import logging
_AST_AUDIT_LOG = logging.getLogger(__name__)

from typing import Any, Mapping, Optional

from agent_core.spi.lib_bejson_modern_agent_hud_interfaces import (
    HUD_EVENT_TURN_COMPLETED,
    HUD_EVENT_TURN_STARTED,
    HudEvent,
)
from agent_core.spi.lib_bejson_modern_agent_interfaces import (
    EngineLifecycleMixin,
    OrchestratorInterface,
    SessionStateContext,
    TurnOutcome,
)

VERSION = 10109


class OrchestratorTelemetryWrapper(EngineLifecycleMixin, OrchestratorInterface):
    """Observes OrchestratorInterface.run_turn() without altering return values."""

    def __init__(self, inner: OrchestratorInterface, config: Any = None, telemetry_bus: Any = None, **ignored: Any):
        self._inner = inner
        self._config = config
        self._bus = telemetry_bus

    def _emit(self, event_type: str, payload: Mapping[str, Any], session_uuid: str) -> None:
        if self._bus is None:
            return
        try:
            self._bus.emit_nowait(HudEvent(0.0, "", 0, session_uuid, "T6", event_type, payload=payload))
        except Exception as _exc:
            _AST_AUDIT_LOG.debug("suppressed error in %s:%d: %s", __name__, 37, _exc)

    async def start(self) -> dict:
        return await self._inner.start()

    async def open_session(
        self,
        session_uuid: Optional[str] = None,
        environment: Optional[Mapping[str, str]] = None,
    ) -> SessionStateContext:
        return await self._inner.open_session(session_uuid=session_uuid, environment=environment)

    async def run_turn(self, session_uuid: str, prompt_text: str, *args: Any, **kwargs: Any) -> TurnOutcome:
        self._emit(
            HUD_EVENT_TURN_STARTED,
            {"prompt_text": prompt_text},
            session_uuid,
        )
        outcome = await self._inner.run_turn(session_uuid, prompt_text, *args, **kwargs)
        self._emit(
            HUD_EVENT_TURN_COMPLETED,
            {
                "outcome_enum": outcome.outcome_enum,
                "final_text": outcome.final_text,
                "tool_iterations": outcome.tool_iterations,
                "error_code": outcome.error_code,
                "error_text": outcome.error_text,
            },
            session_uuid,
        )
        return outcome

    async def cancel_turn(self, session_uuid: str) -> bool:
        return await self._inner.cancel_turn(session_uuid)

    async def shutdown(self) -> None:
        await self._inner.shutdown()

    async def steer_turn(self, session_uuid: str, prompt_text: str) -> bool:
        return await self._inner.steer_turn(session_uuid, prompt_text)

    def health_check(self) -> Any:
        return self._inner.health_check()

    def capabilities(self) -> Any:
        return self._inner.capabilities()

    def close(self) -> Any:
        return self._inner.close()

    def __getattr__(self, item: str) -> Any:
        return getattr(self._inner, item)
