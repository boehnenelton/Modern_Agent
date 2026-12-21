# Domains: [global, python, data_bejson, libraries_105]
"""
lib_bejson_modern_agent_engine_hud_headless_cli.py | 49-col CLI / NDJSON headless HUD renderer (stdout write/flush only per I2) | 10109 | 2026-12-02 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
"""
from __future__ import annotations

import json
import sys
from typing import Awaitable, Callable, Optional, Tuple

from agent_core.lib_bejson_modern_agent_constants import (
    HUD_CLI_MAX_COLS,
    HUD_VIEWPORT_HEADLESS,
)
from agent_core.spi.lib_bejson_modern_agent_hud_interfaces import (
    HudCommand,
    HudEngineInterface,
    HudSnapshot,
)
from agent_core.spi.lib_bejson_modern_agent_interfaces import EngineHealthReport

VERSION = 10109
DIVIDER_49 = "-" * HUD_CLI_MAX_COLS


class HeadlessCliHudEngine(HudEngineInterface):
    """49-col CLI narrative and NDJSON headless HUD renderer."""

    def __init__(
        self,
        output_format: str = "text",
        stdout_stream=None,
        **ignored,
    ):
        self._format = (output_format or "text").strip().lower()
        self._stdout = stdout_stream if stdout_stream is not None else sys.stdout
        self._started = False
        self._last_transcript_len = 0
        self._command_sink: Optional[Callable[[HudCommand], Awaitable[None]]] = None

    def engine_mode_id(self) -> str:
        return HUD_VIEWPORT_HEADLESS

    def health_check(self) -> EngineHealthReport:
        return EngineHealthReport(
            healthy=True,
            engine_name=type(self).__name__,
            capabilities=self.capabilities(),
        )

    def capabilities(self) -> Tuple[str, ...]:
        return ("headless", "ndjson", "cli_49")

    def _write(self, text: str) -> None:
        self._stdout.write(text)
        self._stdout.flush()

    async def hud_start(
        self,
        initial_snapshot: HudSnapshot,
        command_sink: Callable[[HudCommand], Awaitable[None]],
    ) -> None:
        self._started = True
        self._command_sink = command_sink
        self._last_transcript_len = len(initial_snapshot.transcript)
        self.render_snapshot(initial_snapshot)

    def render_snapshot(self, snapshot: HudSnapshot) -> None:
        if self._format == "ndjson":
            record = {
                "seq": snapshot.last_event_seq,
                "version": snapshot.version_tag,
                "mode": snapshot.viewport_mode,
                "session_uuid": snapshot.active_session_uuid,
                "state": snapshot.agent_state,
                "provider": snapshot.active_provider_engine,
                "model": snapshot.active_model_name,
                "dropped_events": snapshot.dropped_event_count,
                "feedback": {
                    "kind": snapshot.feedback.kind,
                    "message": snapshot.feedback.raw_message,
                },
            }
            if len(snapshot.transcript) > self._last_transcript_len:
                record["latest_transcript"] = list(snapshot.transcript[self._last_transcript_len:])
                self._last_transcript_len = len(snapshot.transcript)
            self._write(json.dumps(record, sort_keys=True) + "\n")
            return

        if len(snapshot.transcript) > self._last_transcript_len:
            new_entries = snapshot.transcript[self._last_transcript_len:]
            self._last_transcript_len = len(snapshot.transcript)
            for role, ts, text in new_entries:
                self._write(f"{DIVIDER_49}\n[{role} {ts}] {text}\n{DIVIDER_49}\n")

    async def hud_stop(self) -> None:
        self._started = False

    async def hud_eject(self) -> None:
        self._started = False
        self._command_sink = None
