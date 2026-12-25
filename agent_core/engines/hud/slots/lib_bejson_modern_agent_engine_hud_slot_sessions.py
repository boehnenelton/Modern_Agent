# Domains: [global, python, bejson105, libraries_105]
"""
lib_bejson_modern_agent_engine_hud_slot_sessions.py | Active Slot 2: In-process session switching, read-only TURNS hydration, compact_session feature-detection (D13) | 10109 | 2026-12-02 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
"""
from __future__ import annotations
import logging
_AST_AUDIT_LOG = logging.getLogger(__name__)

from pathlib import Path
from typing import Any, List, Optional, Tuple

from agent_core.hud.lib_bejson_modern_agent_hud_formatting import clip_visible
from agent_core.primitives.lib_bejson_modern_agent_core_bootstrap import PROJECT_ROOT_PATH, core_get_field_map
from agent_core.spi.lib_bejson_modern_agent_hud_interfaces import (
    HudCommand,
    HudPanelSlotInterface,
    HudSnapshot,
)
from agent_core.spi.lib_bejson_modern_agent_interfaces import EngineHealthReport

VERSION = 10109


def hydrate_turns_readonly(storage_stack: Any, session_uuid: str, data_root: Optional[Path] = None) -> Tuple[Tuple[str, str, str], ...]:
    """Read-only TURNS shard hydration with optional blob spill lookup (D13)."""
    if storage_stack is None or not session_uuid:
        return ()
    shard_store = getattr(storage_stack, "shard_store", None)
    if shard_store is None:
        return ()
    try:
        shards = shard_store.load_shards(session_uuid, "TURNS")
    except Exception as _exc:
        _AST_AUDIT_LOG.debug("suppressed error in %s:%d: %s", __name__, 31, _exc)
        return ()
    base_data = Path(data_root) if data_root else (PROJECT_ROOT_PATH / "data")
    entries: List[Tuple[str, str, str]] = []
    for doc in shards:
        fields = core_get_field_map(doc)
        role_i = fields.get("turn_actor_role_enum")
        text_i = fields.get("turn_payload_content_text")
        blob_i = fields.get("turn_payload_blob_sha256")
        ts_i = fields.get("turn_created_at")
        for row in doc.get("Values", []):
            role = str(row[role_i]) if role_i is not None and role_i < len(row) else "USER"
            text = str(row[text_i]) if text_i is not None and text_i < len(row) else ""
            blob_sha = str(row[blob_i]) if blob_i is not None and blob_i < len(row) else ""
            ts_raw = str(row[ts_i]) if ts_i is not None and ts_i < len(row) else ""
            if not text and blob_sha:
                blob_path = base_data / "sessions" / session_uuid / "blobs" / blob_sha
                if blob_path.is_file():
                    try:
                        text = blob_path.read_text(encoding="utf-8", errors="replace")
                    except Exception:
                        text = f"<blob:{blob_sha[:8]}>"
            hhmmss = ts_raw.split("T", 1)[1][:8] if "T" in ts_raw else (ts_raw[:8] or "00:00:00")
            entries.append((role, hhmmss, text))
    return tuple(entries)


class SessionsSlotEngine(HudPanelSlotInterface):
    def __init__(self, slot_descriptor: Any = None, config: Any = None, session_stack: Any = None, storage_stack: Any = None, **ignored: Any):
        self._desc = slot_descriptor
        self._config = config
        self._session_stack = session_stack
        self._storage_stack = storage_stack
        self._compact_supported: Optional[bool] = None

    def slot_id(self) -> str:
        return "slot.sessions"

    def health_check(self) -> EngineHealthReport:
        return EngineHealthReport(healthy=True, engine_name=type(self).__name__, capabilities=self.capabilities())

    def capabilities(self) -> Tuple[str, ...]:
        return ("active", "sessions", "turns_hydration")

    def telemetry_badge(self, snapshot: HudSnapshot) -> str:
        return f"{len(snapshot.known_session_uuids)}S"[:6]

    async def probe_compact_supported(self, session_uuid: str) -> str:
        """Feature-detect compact_session against NotImplementedError (D13)."""
        mgr = getattr(self._session_stack, "session_manager", None)
        if mgr is None:
            return "unsupported by active engine"
        try:
            await mgr.compact_session(session_uuid, summary_text="")
            self._compact_supported = True
            return "supported"
        except NotImplementedError:
            self._compact_supported = False
            return "unsupported by active engine"
        except Exception:
            self._compact_supported = True
            return "supported"

    def render_mobile_submenu_lines(self, snapshot: HudSnapshot, max_width: int) -> Tuple[str, ...]:
        lines: List[str] = ["ID  SESSION      STATE"]
        for idx, sid in enumerate(snapshot.known_session_uuids[:8], 1):
            mark = "ACTIVE" if sid == snapshot.active_session_uuid else "IDLE"
            lines.append(clip_visible(f"{idx})  {sid[:10]:<10}  {mark}", max_width))
        if not snapshot.known_session_uuids:
            lines.append("No active sessions. Type 'new' to open.")
        compact_lbl = "unsupported by active engine" if self._compact_supported is False else "feature-detected"
        lines.append(clip_visible(f"Compact: {compact_lbl}", max_width))
        return tuple(lines)

    def render_desktop_pane_lines(self, snapshot: HudSnapshot, width: int, height: int) -> Tuple[str, ...]:
        return self.render_mobile_submenu_lines(snapshot, width)[: max(1, height)]

    def handle_slot_input(self, raw_input: str, snapshot: HudSnapshot) -> Optional[HudCommand]:
        text = raw_input.strip()
        if not text:
            return None
        if text.lower() in ("n", "new"):
            return HudCommand("new_session", {})
        if text.isdigit():
            idx = int(text) - 1
            if 0 <= idx < len(snapshot.known_session_uuids):
                sid = snapshot.known_session_uuids[idx]
                transcript = hydrate_turns_readonly(self._storage_stack, sid)
                return HudCommand("select_session", {"session_uuid": sid, "transcript": transcript})
        return None
