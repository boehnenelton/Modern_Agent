# Domains: [global, python, bejson105, libraries_105]
"""
lib_bejson_modern_agent_engine_hud_wrap_provider.py | Failure-proof HUD telemetry decorator for ProviderTransportInterface (D11/I5) | 10109 | 2026-12-02 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | cafae66a-4113-46af-b303-903c1a26a8aa
"""
from __future__ import annotations
import logging
_AST_AUDIT_LOG = logging.getLogger(__name__)

from typing import Any, Mapping

from agent_core.spi.lib_bejson_modern_agent_hud_interfaces import (
    HUD_EVENT_TOKEN_METRICS,
    HUD_EVENT_TURN_STARTED,
    HudEvent,
)
from agent_core.spi.lib_bejson_modern_agent_interfaces import (
    EngineLifecycleMixin,
    ProviderRequest,
    ProviderResponse,
    ProviderTransportInterface,
)

VERSION = 10109


class ProviderTelemetryWrapper(EngineLifecycleMixin, ProviderTransportInterface):
    """Observes ProviderTransportInterface.complete() without altering return values."""

    def __init__(self, inner: ProviderTransportInterface, config: Any = None, telemetry_bus: Any = None, **ignored: Any):
        self._inner = inner
        self._config = config
        self._bus = telemetry_bus

    @property
    def inner_transport(self) -> ProviderTransportInterface:
        return self._inner

    def _emit(self, event_type: str, payload: Mapping[str, Any], session_uuid: str) -> None:
        if self._bus is None:
            return
        try:
            self._bus.emit_nowait(HudEvent(0.0, "", 0, session_uuid, "T4", event_type, payload=payload))
        except Exception as _exc:
            _AST_AUDIT_LOG.debug("suppressed error in %s:%d: %s", __name__, 41, _exc)

    async def complete(self, request: ProviderRequest) -> ProviderResponse:
        self._emit(
            HUD_EVENT_TURN_STARTED,
            {"dispatch": True, "message_count": len(request.messages)},
            request.session_uuid,
        )
        response = await self._inner.complete(request)
        tokens = int(getattr(response, "token_count_metric", 0) or 0)
        self._emit(
            HUD_EVENT_TOKEN_METRICS,
            {
                "used_tokens": tokens,
                "finish_reason": str(getattr(response, "finish_reason", "")),
                "tool_call_count": len(getattr(response, "tool_calls", ()) or ()),
            },
            request.session_uuid,
        )
        return response

    def health_check(self) -> Any:
        return self._inner.health_check()

    def capabilities(self) -> Any:
        return self._inner.capabilities()

    def close(self) -> Any:
        return self._inner.close()

    def __getattr__(self, item: str) -> Any:
        return getattr(self._inner, item)
