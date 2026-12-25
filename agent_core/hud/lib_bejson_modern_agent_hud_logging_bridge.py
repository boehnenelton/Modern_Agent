# Domains: [global, python, bejson105, libraries_105]
"""
lib_bejson_modern_agent_hud_logging_bridge.py | Thread-marshaled stderr/stdout logging capture handler for Tier 7 HUD (§11.8) | 10109 | 2026-12-02 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
"""
from __future__ import annotations

import logging
import sys
from typing import List, Optional

from agent_core.hud.lib_bejson_modern_agent_hud_redactor import HudRedactor
from agent_core.spi.lib_bejson_modern_agent_hud_interfaces import (
    HUD_EVENT_LOG_RECORD,
    HudEvent,
    TelemetryBusInterface,
)

VERSION = 10109


class HudLoggingBridgeHandler(logging.Handler):
    """Detaches stdout/stderr StreamHandlers from root logger and routes redacted lines to TelemetryBus."""

    def __init__(
        self,
        bus: TelemetryBusInterface,
        redactor: Optional[HudRedactor] = None,
        logger_name: str = "",
    ):
        super().__init__()
        self._bus = bus
        self._redactor = redactor or HudRedactor()
        self._logger_name = logger_name
        self._detached_handlers: List[logging.Handler] = []
        self._attached = False
        self._dropped_count = 0

    @property
    def dropped_count(self) -> int:
        return self._dropped_count

    def install(self) -> None:
        if self._attached:
            return
        root = logging.getLogger(self._logger_name)
        for handler in list(root.handlers):
            if isinstance(handler, logging.StreamHandler) and getattr(handler, "stream", None) in (sys.stdout, sys.stderr):
                root.removeHandler(handler)
                self._detached_handlers.append(handler)
        root.addHandler(self)
        self._attached = True

    def uninstall(self) -> None:
        if not self._attached:
            return
        root = logging.getLogger(self._logger_name)
        root.removeHandler(self)
        for handler in self._detached_handlers:
            if handler not in root.handlers:
                root.addHandler(handler)
        self._detached_handlers.clear()
        self._attached = False

    def emit(self, record: logging.LogRecord) -> None:
        try:
            formatted = self.format(record)
            single_line = " ".join(formatted.splitlines()).strip()
            redacted = self._redactor.redact_text(single_line)
            self._bus.emit_nowait(
                HudEvent(
                    ts_monotonic=0.0,
                    ts_utc="",
                    event_seq=0,
                    session_uuid="",
                    tier_origin="T7",
                    event_type=HUD_EVENT_LOG_RECORD,
                    status="ERROR" if record.levelno >= logging.ERROR else ("WARN" if record.levelno >= logging.WARNING else "OK"),
                    payload={"level": record.levelname, "logger": record.name, "message": redacted},
                )
            )
        except Exception:
            self._dropped_count += 1
            self.handleError(record)
