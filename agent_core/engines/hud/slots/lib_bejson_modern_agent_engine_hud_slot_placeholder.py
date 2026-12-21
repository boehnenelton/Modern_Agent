# Domains: [global, python, data_bejson, libraries_105]
"""
lib_bejson_modern_agent_engine_hud_slot_placeholder.py | PlaceholderSlotEngine for staged/unbuilt HUD panel slots | 10109 | 2026-12-03 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | ef63544a-b55d-45a0-9338-2701860be0a4
"""
from __future__ import annotations

import json
from typing import Any, List, Optional, Tuple

from agent_core.hud.lib_bejson_modern_agent_hud_formatting import clip_visible
from agent_core.primitives.lib_bejson_modern_agent_core_bootstrap import PROJECT_ROOT_PATH
from agent_core.spi.lib_bejson_modern_agent_hud_interfaces import (
    HudCommand,
    HudPanelSlotInterface,
    HudSnapshot,
)
from agent_core.spi.lib_bejson_modern_agent_interfaces import EngineHealthReport

VERSION = 10109


class PlaceholderSlotEngine(HudPanelSlotInterface):
    """Read-only staged placeholder slot supporting Context Bubble & MFDB/Logs inspection safely."""

    def __init__(self, slot_descriptor: Any = None, config: Any = None, **ignored: Any):
        self._desc = slot_descriptor
        self._config = config
        self._slot_id = str(getattr(slot_descriptor, "slot_id", "slot.placeholder"))
        self._title = str(getattr(slot_descriptor, "desktop_title", "Staged Slot"))
        self._description = str(getattr(slot_descriptor, "description", "Staged placeholder slot."))

    def slot_id(self) -> str:
        return self._slot_id

    def health_check(self) -> EngineHealthReport:
        return EngineHealthReport(
            healthy=True,
            engine_name=type(self).__name__,
            capabilities=self.capabilities(),
        )

    def capabilities(self) -> Tuple[str, ...]:
        return ("staged", "placeholder")

    def telemetry_badge(self, snapshot: HudSnapshot) -> str:
        return "STGD"

    def _extra_staged_lines(self, snapshot: HudSnapshot) -> List[str]:
        if self._slot_id == "slot.context_bubble":
            lines: List[str] = []
            reg_path = PROJECT_ROOT_PATH / "config" / "context_bubble.105a.bejson"
            if reg_path.is_file():
                try:
                    doc = json.loads(reg_path.read_text(encoding="utf-8"))
                    rows = doc.get("Values", [])
                    norm = doc.get("Normalize_Baselines", False)
                    lines.append(f"Registry: {len(rows)} allotments (norm={norm})")
                except Exception:
                    lines.append("Registry: unreadable")
            else:
                lines.append("Registry: not present")
            state_path = PROJECT_ROOT_PATH / "data" / "context" / "bubble_state.json"
            lines.append(f"State file: {'present' if state_path.is_file() else 'none'}")
            return lines

        if self._slot_id == "slot.mfdb_logs":
            db_mfdb = PROJECT_ROOT_PATH / "db" / "105a.mfdb.bejson"
            cog_mfdb = PROJECT_ROOT_PATH / "data" / "cognitive" / "105a.mfdb.bejson"
            cog_gate = PROJECT_ROOT_PATH / "config" / "cognitive_core_gate.105a.bejson"
            tq_path = PROJECT_ROOT_PATH / "data" / "cognitive" / "data" / "task_queue.bejson"
            tq_summary = "absent"
            if tq_path.is_file():
                try:
                    tq_doc = json.loads(tq_path.read_text(encoding="utf-8"))
                    tq_summary = f"{len(tq_doc.get('Values', []))} queued"
                except Exception:
                    tq_summary = "unreadable"
            lines = [
                f"MFDB 1.40 (db): {'OK' if db_mfdb.is_file() else 'ABSENT'}",
                f"MFDB 1.40 (cognitive): {'OK' if cog_mfdb.is_file() else 'ABSENT'}",
                f"Cognitive gate: {'present' if cog_gate.is_file() else 'absent'}",
                f"TaskQueue: {tq_summary}",
                f"Redacted logs buffered: {len(snapshot.recent_logs)}",
            ]
            return lines

        return [f"Status: STAGED ({self._title})", self._description]

    def render_mobile_submenu_lines(self, snapshot: HudSnapshot, max_width: int) -> Tuple[str, ...]:
        raw = self._extra_staged_lines(snapshot)
        return tuple(clip_visible(line, max_width) for line in raw)

    def render_desktop_pane_lines(self, snapshot: HudSnapshot, width: int, height: int) -> Tuple[str, ...]:
        raw = self._extra_staged_lines(snapshot)
        return tuple(clip_visible(line, width) for line in raw[: max(1, height)])

    def handle_slot_input(self, raw_input: str, snapshot: HudSnapshot) -> Optional[HudCommand]:
        return None
