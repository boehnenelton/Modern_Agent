# Domains: [global, python, data_bejson, libraries_105]
"""
lib_bejson_modern_agent_engine_hud_slot_mfdb_logs.py | Active MfdbLogsSlotEngine inspecting db/105a.mfdb.bejson, data/cognitive/105a.mfdb.bejson, active session shards, TaskQueue, and redacted HUD logs | 10109 | 2026-12-17 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | 1b5d9e34-7a2c-4f81-9e63-4c8a2d1f7b90
"""
from __future__ import annotations

from typing import Any, List, Optional, Tuple

from agent_core.hud.lib_bejson_modern_agent_hud_formatting import clip_visible
from agent_core.primitives.lib_bejson_modern_agent_core_bootstrap import (
    PROJECT_ROOT_PATH,
    core_load_file,
)
from agent_core.spi.lib_bejson_modern_agent_hud_interfaces import (
    HudCommand,
    HudPanelSlotInterface,
    HudSnapshot,
)
from agent_core.spi.lib_bejson_modern_agent_interfaces import EngineHealthReport

VERSION = 10109


class MfdbLogsSlotEngine(HudPanelSlotInterface):
    """Live read-only HUD panel for MFDB 1.40 health, session shards, TaskQueue, and redacted logs."""

    def __init__(self, slot_descriptor: Any = None, config: Any = None, **ignored: Any):
        self._desc = slot_descriptor
        self._config = config
        self._slot_id = str(getattr(slot_descriptor, "slot_id", "slot.mfdb_logs"))

    def slot_id(self) -> str:
        return self._slot_id

    def health_check(self) -> EngineHealthReport:
        return EngineHealthReport(
            healthy=True,
            engine_name=type(self).__name__,
            capabilities=self.capabilities(),
        )

    def capabilities(self) -> Tuple[str, ...]:
        return ("active", "mfdb_logs", "read_only")

    def telemetry_badge(self, snapshot: HudSnapshot) -> str:
        return f"L:{len(snapshot.recent_logs)}"

    def _build_lines(self, snapshot: HudSnapshot) -> List[str]:
        db_mfdb = PROJECT_ROOT_PATH / "db" / "105a.mfdb.bejson"
        cog_mfdb = PROJECT_ROOT_PATH / "data" / "cognitive" / "105a.mfdb.bejson"
        cog_gate = PROJECT_ROOT_PATH / "config" / "cognitive_core_gate.105a.bejson"
        tq_path = PROJECT_ROOT_PATH / "data" / "cognitive" / "data" / "task_queue.bejson"

        tq_summary = "absent"
        if tq_path.is_file():
            tq_doc = core_load_file(str(tq_path))
            tq_summary = f"{len(tq_doc.get('Values', []))} queued" if tq_doc is not None else "unreadable"

        shard_summary = "none"
        sid = snapshot.active_session_uuid
        if sid:
            sdir = PROJECT_ROOT_PATH / "db" / "shards" / sid
            if sdir.is_dir():
                shards = sorted(p.name for p in sdir.glob("*.bejson"))
                shard_summary = f"{len(shards)} shard file(s)"

        lines = [
            f"MFDB 1.40 (db): {'OK' if db_mfdb.is_file() else 'ABSENT'}",
            f"MFDB 1.40 (cognitive): {'OK' if cog_mfdb.is_file() else 'ABSENT'}",
            f"Cognitive gate: {'present' if cog_gate.is_file() else 'absent'}",
            f"Active session shards: {shard_summary}",
            f"TaskQueue: {tq_summary}",
            f"Redacted logs buffered: {len(snapshot.recent_logs)}",
        ]
        for entry in list(snapshot.recent_logs)[-5:]:
            lines.append(f"  {entry}")
        return lines

    def render_mobile_submenu_lines(self, snapshot: HudSnapshot, max_width: int) -> Tuple[str, ...]:
        return tuple(clip_visible(line, max_width) for line in self._build_lines(snapshot))

    def render_desktop_pane_lines(self, snapshot: HudSnapshot, width: int, height: int) -> Tuple[str, ...]:
        return tuple(clip_visible(line, width) for line in self._build_lines(snapshot)[: max(1, height)])

    def handle_slot_input(self, raw_input: str, snapshot: HudSnapshot) -> Optional[HudCommand]:
        return None
