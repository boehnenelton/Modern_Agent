"""
lib_bejson_modern_agent_reconciliation.py | Startup reconciliation engine: stale tmp files, broken chains, crash repair | 10102 | 2026-11-10 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
Single concern: deterministic crash recovery and startup reconciliation per spec 9.1.
"""
import contextlib
import logging
import os
import signal
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Set

from agent_core.lib_bejson_modern_agent_errors import (
    E_AGENT_RECONCILE_FAILED, E_AGENT_SIDE_EFFECT_OUTCOME_UNKNOWN, AgentError,
)
from agent_core.primitives.lib_bejson_modern_agent_core_bootstrap import core_get_field_map
from agent_core.spi.lib_bejson_modern_agent_interfaces import (
    AUDIT_PHASE_COMPLETED, AUDIT_PHASE_INTENT, AUDIT_PHASE_UNKNOWN,
    PROCESS_STATE_ORPHAN_SWEPT, PROCESS_STATE_RUNNING, PROCESS_STATE_SPAWNING,
    PROCESS_STATE_UNKNOWN_AFTER_CRASH, ProcessInspectorInterface,
    ReconcilerInterface, SchemaRegistryInterface, ShardStoreInterface,
    SIDE_EFFECT_UNKNOWN,
)

VERSION = 10102
LOGGER = logging.getLogger("modern_agent.reconcile")
AUDIT_SHARD_ENTITY = "audit_shard"
PROCESS_SHARD_ENTITY = "process_shard"


class StartupReconciler(ReconcilerInterface):
    def __init__(self, database_root_path: Path, shard_store: ShardStoreInterface,
                 registry: SchemaRegistryInterface, inspector: ProcessInspectorInterface):
        self.database_root_path = Path(database_root_path)
        self.shard_store = shard_store
        self.registry = registry
        self.inspector = inspector

    def clean_abandoned_temp_files(self) -> int:
        """Removes abandoned .*.tmp_* files left from ungraceful writer kills."""
        cleaned = 0
        for pattern in [".*.tmp_*", "*.tmp_*"]:
            for tmp_file in self.database_root_path.rglob(pattern):
                if tmp_file.is_file():
                    with contextlib.suppress(OSError):
                        tmp_file.unlink()
                        cleaned += 1
        return cleaned

    async def reconcile_session_audit(self, session_uuid: str) -> List[str]:
        """Convert any AUDIT INTENT missing a COMPLETED row into an UNKNOWN row."""
        shards = self.shard_store.load_shards(session_uuid, "AUDIT")
        intents_by_uuid: Dict[str, dict] = {}
        completed_intent_uuids: Set[str] = set()

        field_map = None
        for shard in shards:
            field_map = core_get_field_map(shard)
            turn_col = field_map[self.registry.column(AUDIT_SHARD_ENTITY, "turn_uuid")]
            intent_col = field_map[self.registry.column(AUDIT_SHARD_ENTITY, "intent_uuid")]
            phase_col = field_map[self.registry.column(AUDIT_SHARD_ENTITY, "phase_enum")]
            tool_col = field_map[self.registry.column(AUDIT_SHARD_ENTITY, "tool_name")]
            surf_col = field_map[self.registry.column(AUDIT_SHARD_ENTITY, "surface_enum")]

            for row in shard.get("Values", []):
                record_uuid = row[0]
                phase = row[phase_col]
                intent_fk = row[intent_col]
                if phase == AUDIT_PHASE_INTENT:
                    intents_by_uuid[record_uuid] = {
                        "turn_uuid": row[turn_col],
                        "tool_name": row[tool_col],
                        "surface_enum": row[surf_col],
                    }
                elif phase in (AUDIT_PHASE_COMPLETED, AUDIT_PHASE_UNKNOWN):
                    if intent_fk:
                        completed_intent_uuids.add(intent_fk)

        repaired_intents: List[str] = []
        now_utc = datetime.now(timezone.utc).isoformat()
        prefix = self.registry.entity_prefix(AUDIT_SHARD_ENTITY) + "_"
        cols = [field["name"] for field in self.registry.fields(AUDIT_SHARD_ENTITY)][:-1]

        for intent_uuid, info in intents_by_uuid.items():
            if intent_uuid not in completed_intent_uuids:
                # INTENT without COMPLETED! Emit UNKNOWN row
                val_by_suffix = {
                    "turn_uuid": info["turn_uuid"],
                    "intent_uuid": intent_uuid,
                    "phase_enum": AUDIT_PHASE_UNKNOWN,
                    "tool_name": info["tool_name"],
                    "surface_enum": info["surface_enum"],
                    "sanitized_arguments_json": "{}",
                    "risk_level_enum": "HIGH",
                    "confirmation_status_enum": "NOT_REQUIRED",
                    "side_effect_class_enum": SIDE_EFFECT_UNKNOWN,
                    "exit_code": -1,
                    "duration_ms": 0,
                    "created_at": now_utc,
                }
                row_vals = [val_by_suffix[c[len(prefix):]] for c in cols]
                await self.shard_store.append(session_uuid, "AUDIT", row_vals)
                repaired_intents.append(intent_uuid)

        return repaired_intents

    async def reconcile_session_processes(self, session_uuid: str) -> List[int]:
        """Reap or mark UNKNOWN any PROCESS row whose latest state was SPAWNING/RUNNING."""
        shards = self.shard_store.load_shards(session_uuid, "PROCESS")
        latest_proc_state: Dict[int, dict] = {}

        for shard in shards:
            field_map = core_get_field_map(shard)
            intent_col = field_map[self.registry.column(PROCESS_SHARD_ENTITY, "intent_uuid")]
            pgid_col = field_map[self.registry.column(PROCESS_SHARD_ENTITY, "pgid")]
            pid_col = field_map[self.registry.column(PROCESS_SHARD_ENTITY, "root_pid")]
            ticks_col = field_map[self.registry.column(PROCESS_SHARD_ENTITY, "root_start_ticks")]
            cmd_col = field_map[self.registry.column(PROCESS_SHARD_ENTITY, "command_line_truncated")]
            state_col = field_map[self.registry.column(PROCESS_SHARD_ENTITY, "lifecycle_state_enum")]

            for row in shard.get("Values", []):
                pgid = row[pgid_col]
                pid = row[pid_col]
                ticks = row[ticks_col]
                state = row[state_col]
                intent = row[intent_col]
                cmd = row[cmd_col]
                latest_proc_state[pgid] = {
                    "pid": pid,
                    "ticks": ticks,
                    "state": state,
                    "intent": intent,
                    "cmd": cmd,
                }

        swept_pids: List[int] = []
        now_utc = datetime.now(timezone.utc).isoformat()
        prefix = self.registry.entity_prefix(PROCESS_SHARD_ENTITY) + "_"
        cols = [field["name"] for field in self.registry.fields(PROCESS_SHARD_ENTITY)][:-1]

        for pgid, info in latest_proc_state.items():
            if info["state"] in (PROCESS_STATE_SPAWNING, PROCESS_STATE_RUNNING):
                pid = info["pid"]
                ticks = info["ticks"]
                live_identity = self.inspector.identity_of(pid)
                if live_identity is not None and live_identity.start_ticks == ticks:
                    # Still alive! SIGKILL group and pid
                    with contextlib.suppress(ProcessLookupError, PermissionError):
                        os.killpg(pgid, signal.SIGKILL)
                    with contextlib.suppress(ProcessLookupError, PermissionError):
                        os.kill(pid, signal.SIGKILL)
                    next_state = PROCESS_STATE_ORPHAN_SWEPT
                    swept_pids.append(pid)
                else:
                    next_state = PROCESS_STATE_UNKNOWN_AFTER_CRASH

                val_by_suffix = {
                    "intent_uuid": info["intent"],
                    "pgid": pgid,
                    "root_pid": pid,
                    "root_start_ticks": ticks,
                    "command_line_truncated": info["cmd"],
                    "lifecycle_state_enum": next_state,
                    "created_at": now_utc,
                }
                row_vals = [val_by_suffix[c[len(prefix):]] for c in cols]
                await self.shard_store.append(session_uuid, "PROCESS", row_vals)

        return swept_pids

    async def reconcile_startup(self) -> dict:
        """Run complete startup reconciliation across all sessions and entities."""
        cleaned_tmp = self.clean_abandoned_temp_files()
        report = {
            "cleaned_temp_files": cleaned_tmp,
            "sessions_checked": 0,
            "repaired_audit_intents": [],
            "swept_processes": [],
        }

        shards_dir = self.database_root_path / "shards"
        if not shards_dir.exists():
            return report

        for session_dir in shards_dir.iterdir():
            if session_dir.is_dir():
                session_uuid = session_dir.name
                report["sessions_checked"] += 1

                # 1. Verify shard chains
                for kind in ("TURNS", "AUDIT", "PROCESS"):
                    try:
                        self.shard_store.verify_chain(session_uuid, kind)
                    except AgentError as err:
                        LOGGER.error("Shard chain error in session %s (%s): %s", session_uuid, kind, err)
                        raise

                # 2. Reconcile audit trail
                repaired_intents = await self.reconcile_session_audit(session_uuid)
                report["repaired_audit_intents"].extend(repaired_intents)

                # 3. Reconcile process lifecycle
                swept = await self.reconcile_session_processes(session_uuid)
                report["swept_processes"].extend(swept)

        return report
