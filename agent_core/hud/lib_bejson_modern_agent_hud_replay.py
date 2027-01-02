# Domains: [global, python, bejson105, libraries_105]
"""
lib_bejson_modern_agent_hud_replay.py | Registered BEJSON 105a hud_replay ledger writer and deterministic replay driver (D14/I14/§8.3/§11.9) | 10109 | 2026-12-03 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | 0131a383-dc86-41bc-a17b-84594a4f96d9
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable, List, Optional, Tuple

from agent_core.hud.lib_bejson_modern_agent_hud_reducer import reduce_hud_state
from agent_core.lib_bejson_modern_agent_constants import (
    HUD_REPLAY_PAYLOAD_MAX_BYTES,
    PROJECT_VERSION,
)
from agent_core.lib_bejson_modern_agent_errors import E_AGENT_HUD_REPLAY_CORRUPT, AgentError
from agent_core.primitives.lib_bejson_modern_agent_core_bootstrap import PROJECT_ROOT_PATH, core_get_field_map
from agent_core.spi.lib_bejson_modern_agent_hud_interfaces import (
    HUD_EVENT_BUS_DROPPED,
    HudEngineInterface,
    HudEvent,
    HudSnapshot,
    TerminalCapabilities,
)

VERSION = 10109


class HudReplayLedger:
    """Appends redacted HudEvents to data/logs/hud_replay_<session_uuid>.105a.bejson using registered entity_documents."""

    def __init__(
        self,
        storage_stack: Any,
        session_uuid: str,
        logs_dir: Optional[Path] = None,
    ):
        self._storage = storage_stack
        self._session_uuid = str(session_uuid or "default")
        self._logs_dir = Path(logs_dir) if logs_dir else (PROJECT_ROOT_PATH / "data" / "logs")
        self._logs_dir.mkdir(parents=True, exist_ok=True)
        self._path = self._logs_dir / f"hud_replay_{self._session_uuid}.105a.bejson"
        self._doc: Optional[dict] = None
        self._append_count: int = 0
        self._verify_every_n: int = 25

    @property
    def path(self) -> Path:
        return self._path

    def _ensure_doc(self) -> dict:
        if self._doc is not None:
            return self._doc
        if self._path.is_file():
            self._doc = json.loads(self._path.read_text(encoding="utf-8"))
            return self._doc
        self._doc = self._storage.entity_documents.build_entity_document(
            self._storage.schema_registry,
            "hud_replay",
            Session_Identifier=self._session_uuid,
            Shard_Kind="HUDREPLAY",
            Shard_Sequence_Index=1,
            Shard_Previous_SHA256="",
            Shard_Sealed=False,
        )
        return self._doc

    def append_event(self, event: HudEvent, agent_state: str = "IDLE") -> str:
        doc = self._ensure_doc()
        payload_text = json.dumps(dict(event.payload), sort_keys=True, default=str)
        if len(payload_text.encode("utf-8")) > HUD_REPLAY_PAYLOAD_MAX_BYTES:
            payload_text = json.dumps({"truncated": True, "preview": payload_text[:512]})
        row_values = [
            str(event.ts_utc),
            int(event.event_seq),
            str(event.session_uuid or self._session_uuid),
            str(event.tier_origin),
            str(event.event_type),
            str(agent_state),
            str(event.status),
            str(event.confidence),
            payload_text,
        ]
        record_uuid = self._storage.entity_documents.append_row(doc, row_values)
        self._append_count += 1
        if self._append_count == 1 or (self._append_count % self._verify_every_n == 0):
            self._storage.entity_documents.verify_document(doc)
        self._storage.atomic_writer.write_document(self._path, doc)
        return record_uuid


def load_and_validate_replay_events(ledger_path: Path, storage_stack: Any) -> Tuple[HudEvent, ...]:
    """Load hud_replay .105a ledger, verify digests & marker-covered seq gaps; raise E585 on tamper/unmarked gap."""
    path = Path(ledger_path)
    if not path.is_file():
        raise AgentError(f"replay ledger not found: {path}", E_AGENT_HUD_REPLAY_CORRUPT)
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise AgentError(f"replay ledger unreadable: {exc}", E_AGENT_HUD_REPLAY_CORRUPT) from exc

    try:
        storage_stack.entity_documents.verify_document(doc)
    except Exception as exc:
        raise AgentError(f"replay ledger digest/schema verification failed: {exc}", E_AGENT_HUD_REPLAY_CORRUPT) from exc

    cols = core_get_field_map(doc)
    required = (
        "event_ts_utc", "event_seq", "event_session_uuid", "event_tier_origin",
        "event_type", "event_status_enum", "event_confidence_enum", "event_payload_json",
    )
    for req in required:
        if req not in cols:
            raise AgentError(f"replay ledger missing column {req!r}", E_AGENT_HUD_REPLAY_CORRUPT)

    events: List[HudEvent] = []
    expected_next_seq: Optional[int] = None
    covered_gaps: List[Tuple[int, int]] = []

    for row in doc.get("Values", []):
        seq = int(row[cols["event_seq"]])
        et = str(row[cols["event_type"]])
        try:
            payload = json.loads(str(row[cols["event_payload_json"]]))
        except Exception as exc:
            raise AgentError(f"replay payload_json invalid at seq {seq}: {exc}", E_AGENT_HUD_REPLAY_CORRUPT) from exc

        if et == HUD_EVENT_BUS_DROPPED:
            gap = payload.get("seq_gap")
            if isinstance(gap, list) and len(gap) == 2:
                covered_gaps.append((int(gap[0]), int(gap[1])))

        if expected_next_seq is not None and seq > expected_next_seq:
            # Check if the gap [expected_next_seq, seq - 1] is covered by a drop marker
            # Note: drop marker may be the current row itself (with seq = gap_last + 1) or a preceding marker
            gap_start = expected_next_seq
            gap_end = seq - 1
            covered = any(lo <= gap_start and hi >= gap_end for lo, hi in covered_gaps)
            if not covered:
                raise AgentError(
                    f"unmarked sequence gap [{gap_start}..{gap_end}] before seq {seq}",
                    E_AGENT_HUD_REPLAY_CORRUPT,
                )
        elif expected_next_seq is not None and seq < expected_next_seq:
            raise AgentError(f"non-monotonic event_seq {seq} < {expected_next_seq}", E_AGENT_HUD_REPLAY_CORRUPT)

        expected_next_seq = seq + 1
        events.append(
            HudEvent(
                ts_monotonic=float(seq),
                ts_utc=str(row[cols["event_ts_utc"]]),
                event_seq=seq,
                session_uuid=str(row[cols["event_session_uuid"]]),
                tier_origin=str(row[cols["event_tier_origin"]]),
                event_type=et,
                status=str(row[cols["event_status_enum"]]),
                confidence=str(row[cols["event_confidence_enum"]]),
                payload=payload,
            )
        )
    return tuple(events)


def replay_hud_ledger(
    ledger_path: Path,
    storage_stack: Any,
    renderer: Optional[HudEngineInterface] = None,
    *,
    initial_snapshot: Optional[HudSnapshot] = None,
    on_frame: Optional[Callable[[HudSnapshot], None]] = None,
) -> HudSnapshot:
    """Deterministic virtual-clock replay of a validated hud_replay ledger."""
    events = load_and_validate_replay_events(ledger_path, storage_stack)
    caps = TerminalCapabilities(False, 80, 24, 0, False, False, False, False, False)
    snap = initial_snapshot or HudSnapshot(
        version_tag=PROJECT_VERSION,
        viewport_mode=renderer.engine_mode_id() if renderer else "headless",
        capabilities=caps,
        active_session_uuid=events[0].session_uuid if events else "",
        known_session_uuids=(),
    )
    virtual_ts = [0.0]
    scheduler = None
    if renderer is not None:
        from agent_core.hud.lib_bejson_modern_agent_hud_controller import RenderScheduler
        scheduler = RenderScheduler(unthrottled=True, clock_fn=lambda: virtual_ts[0])
    for ev in events:
        virtual_ts[0] = float(ev.ts_monotonic)
        snap = reduce_hud_state(snap, ev)
        if renderer is not None and scheduler is not None:
            scheduler.maybe_render(renderer, snap)
        if on_frame is not None:
            on_frame(snap)
    return snap
