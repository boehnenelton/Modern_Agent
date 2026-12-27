# Domains: [global, python, bejson105, libraries_105]
"""
lib_bejson_modern_agent_engine_hud_wrap_tool.py | Failure-proof HUD telemetry decorator for ToolExecutorInterface (D11/I5) | 10109 | 2026-12-02 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
"""
from __future__ import annotations
import logging
_AST_AUDIT_LOG = logging.getLogger(__name__)

from typing import Any, Mapping

from agent_core.spi.lib_bejson_modern_agent_hud_interfaces import (
    HUD_EVENT_TOOL_COMPLETED,
    HUD_EVENT_TOOL_OUTPUT,
    HUD_EVENT_TOOL_STARTED,
    HudEvent,
)
from agent_core.spi.lib_bejson_modern_agent_interfaces import (
    ActionRequest,
    AuthorizationDecision,
    EngineLifecycleMixin,
    ToolExecutionResult,
    ToolExecutorInterface,
)

VERSION = 10109


class ToolTelemetryWrapper(EngineLifecycleMixin, ToolExecutorInterface):
    """Observes ToolExecutorInterface.execute() without altering return values."""

    def __init__(self, inner: ToolExecutorInterface, config: Any = None, telemetry_bus: Any = None, **ignored: Any):
        self._inner = inner
        self._config = config
        self._bus = telemetry_bus

    def _emit(self, event_type: str, payload: Mapping[str, Any], session_uuid: str) -> None:
        if self._bus is None:
            return
        try:
            self._bus.emit_nowait(HudEvent(0.0, "", 0, session_uuid, "T5", event_type, payload=payload))
        except Exception as _exc:
            _AST_AUDIT_LOG.debug("suppressed error in %s:%d: %s", __name__, 39, _exc)

    def tool_declarations(self) -> tuple:
        return self._inner.tool_declarations()

    async def execute(
        self,
        action_request: ActionRequest,
        decision: AuthorizationDecision,
        environment: Mapping[str, str],
    ) -> ToolExecutionResult:
        call_id = str(action_request.tool_call.call_identifier)
        tool_name = str(action_request.tool_call.tool_name)
        risk_level = str(decision.assessment.risk_level_enum)
        args_obj = action_request.tool_call.arguments
        cmd_text = ""
        if isinstance(args_obj, Mapping):
            for k in ("command", "cmd", "script", "argv"):
                v = args_obj.get(k)
                if v is not None:
                    cmd_text = " ".join(str(x) for x in v) if isinstance(v, (list, tuple)) else str(v)
                    break
        cmd_text = " ".join(cmd_text.splitlines()).strip()[:160]
        self._emit(
            HUD_EVENT_TOOL_STARTED,
            {
                "call_id": call_id,
                "tool_name": tool_name,
                "target_summary": str(args_obj)[:120],
                "command_text": cmd_text,
                "risk_level": risk_level,
            },
            action_request.session_uuid,
        )
        try:
            result = await self._inner.execute(action_request, decision, environment)
        except Exception:
            self._emit(
                HUD_EVENT_TOOL_COMPLETED,
                {"call_id": call_id, "tool_name": tool_name, "status": "ERROR", "duration_ms": 0},
                action_request.session_uuid,
            )
            raise
        if result.output_text:
            self._emit(
                HUD_EVENT_TOOL_OUTPUT,
                {"call_id": call_id, "tool_name": tool_name, "output_preview": result.output_text[:240]},
                action_request.session_uuid,
            )
        self._emit(
            HUD_EVENT_TOOL_COMPLETED,
            {
                "call_id": call_id,
                "tool_name": tool_name,
                "status": "OK" if result.exit_code == 0 else "ERROR",
                "duration_ms": int(result.duration_ms),
            },
            action_request.session_uuid,
        )
        return result

    def health_check(self) -> Any:
        return self._inner.health_check()

    def capabilities(self) -> Any:
        return self._inner.capabilities()

    def close(self) -> Any:
        return self._inner.close()

    def __getattr__(self, item: str) -> Any:
        return getattr(self._inner, item)
