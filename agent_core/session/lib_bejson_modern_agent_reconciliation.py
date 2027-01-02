# Domains: [global, python, bejson105, libraries_105]
"""
lib_bejson_modern_agent_reconciliation.py | Startup reconciliation engine: PID-safe tmp cleanup, session-state crash repair, broken chains, and owner-guarded orphan sweep | 10110 | 2026-12-29 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
Single concern: deterministic crash recovery and startup reconciliation per spec 9.1.
"""
import contextlib
import logging
import os
import re
import signal
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

from agent_core.lib_bejson_modern_agent_errors import AgentError
from agent_core.primitives.lib_bejson_modern_agent_core_bootstrap import (
    ResilientPIDLock,
    core_atomic_write,
    core_get_field_map,
    core_load_file,
)
from agent_core.primitives.lib_bejson_modern_agent_row_digest import (
    compute_row_digest,
    digest_field_name,
    row_values_excluding_digest,
)
from agent_core.spi.lib_bejson_modern_agent_interfaces import (
    AUDIT_PHASE_COMPLETED, AUDIT_PHASE_INTENT, AUDIT_PHASE_UNKNOWN,
    PROCESS_STATE_ORPHAN_SWEPT, PROCESS_STATE_RUNNING, PROCESS_STATE_SPAWNING,
    PROCESS_STATE_UNKNOWN_AFTER_CRASH, ProcessInspectorInterface,
    ReconcilerInterface, SchemaRegistryInterface, ShardStoreInterface,
    SIDE_EFFECT_UNKNOWN,
)

VERSION = 10110
LOGGER = logging.getLogger("modern_agent.reconcile")
AUDIT_SHARD_ENTITY = "audit_shard"
PROCESS_SHARD_ENTITY = "process_shard"
_TMP_PID_RE = re.compile(r"\.tmp_(\d+)(?:[^0-9]|$)")
_STALE_TMP_AGE_SECONDS = 60.0


def _pid_is_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def _read_ppid(pid: int) -> Optional[int]:
    """Read parent PID from /proc/<pid>/stat on Linux; return None if unavailable."""
    try:
        stat_text = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8")
        rparen = stat_text.rfind(")")
        if rparen < 0:
            return None
        parts = stat_text[rparen + 2:].split()
        if len(parts) >= 2:
            return int(parts[1])
    except (OSError, ValueError):
        return None
    return None


class StartupReconciler(ReconcilerInterface):
    def __init__(self, database_root_path: Path, shard_store: ShardStoreInterface,
                 registry: SchemaRegistryInterface, inspector: ProcessInspectorInterface):
        self.database_root_path = Path(database_root_path)
        self.shard_store = shard_store
        self.registry = registry
        self.inspector = inspector

    def clean_abandoned_temp_files(self) -> int:
        """Removes abandoned .*.tmp_* files only when their owning PID is dead (FUN-12)."""
        cleaned = 0
        now_epoch = time.time()
        seen: Set[Path] = set()
        for pattern in [".*.tmp_*", "*.tmp_*"]:
            for tmp_file in self.database_root_path.rglob(pattern):
                if tmp_file in seen or not tmp_file.is_file():
                    continue
                seen.add(tmp_file)
                match = _TMP_PID_RE.search(tmp_file.name)
                if match is not None:
                    owner_pid = int(match.group(1))
                    if owner_pid == os.getpid() or _pid_is_alive(owner_pid):
                        continue
                else:
                    try:
                        age = now_epoch - tmp_file.stat().st_mtime
                        if age < _STALE_TMP_AGE_SECONDS:
                            continue
                    except OSError:
                        continue
                with contextlib.suppress(OSError):
                    tmp_file.unlink()
                    cleaned += 1
        return cleaned

    def reconcile_session_states(self) -> List[str]:
        """Reset any non-IDLE/non-TERMINATED session state in session_registry back to IDLE (FUN-09)."""
        reg_path = self.database_root_path / "entities" / "session_registry.105.bejson"
        if not reg_path.is_file():
            return []
        repaired: List[str] = []
        with ResilientPIDLock(str(reg_path)):
            doc = core_load_file(str(reg_path))
            if not isinstance(doc, dict):
                return []
            fmap = core_get_field_map(doc)
            state_col_name = self.registry.column("session_registry", "state_enum")
            updated_col_name = self.registry.column("session_registry", "updated_at")
            if state_col_name not in fmap:
                return []
            state_idx = fmap[state_col_name]
            updated_idx = fmap.get(updated_col_name)
            try:
                d_idx = fmap[digest_field_name(doc)]
            except ValueError:
                d_idx = -1
            now_utc = datetime.now(timezone.utc).isoformat()
            changed = False
            for row in doc.get("Values", []):
                if not isinstance(row, list) or len(row) <= state_idx:
                    continue
                cur_state = str(row[state_idx] or "")
                if cur_state not in ("IDLE", "TERMINATED"):
                    row[state_idx] = "IDLE"
                    if updated_idx is not None and updated_idx < len(row):
                        row[updated_idx] = now_utc
                    if d_idx >= 0 and d_idx < len(row):
                        row[d_idx] = compute_row_digest(str(row[0]), row_values_excluding_digest(doc, row))
                    repaired.append(str(row[0]))
                    changed = True
            if changed:
                core_atomic_write(str(reg_path), doc)
        return repaired

    async def reconcile_session_audit(self, session_uuid: str) -> List[str]:
        """Convert any AUDIT INTENT missing a COMPLETED row into an UNKNOWN row."""
        shards = self.shard_store.load_shards(session_uuid, "AUDIT")
        intents_by_uuid: Dict[str, dict] = {}
        completed_intent_uuids: Set[str] = set()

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
        """Reap orphaned processes or mark crashed ones UNKNOWN without killing sibling instances (FUN-13, FUN-14)."""
        shards = self.shard_store.load_shards(session_uuid, "PROCESS")
        # Key by intent_uuid (when present) so pgid=0 SPAWNING rows transition cleanly to RUNNING/REAPED (FUN-13)
        latest_proc_state: Dict[Tuple[str, int], dict] = {}
        resolved_intents: Set[str] = set()

        for shard in shards:
            field_map = core_get_field_map(shard)
            intent_col = field_map[self.registry.column(PROCESS_SHARD_ENTITY, "intent_uuid")]
            pgid_col = field_map[self.registry.column(PROCESS_SHARD_ENTITY, "pgid")]
            pid_col = field_map[self.registry.column(PROCESS_SHARD_ENTITY, "root_pid")]
            ticks_col = field_map[self.registry.column(PROCESS_SHARD_ENTITY, "root_start_ticks")]
            cmd_col = field_map[self.registry.column(PROCESS_SHARD_ENTITY, "command_line_truncated")]
            state_col = field_map[self.registry.column(PROCESS_SHARD_ENTITY, "lifecycle_state_enum")]

            for row in shard.get("Values", []):
                pgid = int(row[pgid_col] or 0)
                pid = int(row[pid_col] or 0)
                ticks = row[ticks_col]
                state = row[state_col]
                intent = str(row[intent_col] or "")
                cmd = row[cmd_col]
                key = (intent, pgid)
                if intent and state not in (PROCESS_STATE_SPAWNING, PROCESS_STATE_RUNNING):
                    resolved_intents.add(intent)
                latest_proc_state[key] = {
                    "pgid": pgid,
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
        my_pid = os.getpid()
        my_pgrp = os.getpgrp()

        for _, info in latest_proc_state.items():
            if info["intent"] and info["intent"] in resolved_intents:
                continue
            if info["state"] in (PROCESS_STATE_SPAWNING, PROCESS_STATE_RUNNING):
                pgid = info["pgid"]
                pid = info["pid"]
                ticks = info["ticks"]
                # Skip pgid=0 SPAWNING buckets that never spawned a real PID (FUN-13)
                if info["state"] == PROCESS_STATE_SPAWNING and pgid == 0 and pid == 0:
                    continue
                live_identity = self.inspector.identity_of(pid) if pid > 0 else None
                if live_identity is not None and live_identity.start_ticks == ticks:
                    # FUN-14: Never SIGKILL a worker owned by another still-live Modern_Agent parent process
                    ppid = _read_ppid(pid)
                    if ppid is not None and ppid not in (1, my_pid) and _pid_is_alive(ppid):
                        LOGGER.info(
                            "Skipping live worker pid=%d (pgid=%d) owned by active sibling parent ppid=%d",
                            pid, pgid, ppid,
                        )
                        continue
                    if pgid > 0 and pgid != my_pgrp:
                        with contextlib.suppress(ProcessLookupError, PermissionError):
                            os.killpg(pgid, signal.SIGKILL)
                    if pid > 0 and pid != my_pid:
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
        repaired_states = self.reconcile_session_states()
        report = {
            "cleaned_temp_files": cleaned_tmp,
            "repaired_session_states": repaired_states,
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

                for kind in ("TURNS", "AUDIT", "PROCESS"):
                    try:
                        self.shard_store.verify_chain(session_uuid, kind)
                    except AgentError as err:
                        LOGGER.error("Shard chain error in session %s (%s): %s", session_uuid, kind, err)
                        raise

                repaired_intents = await self.reconcile_session_audit(session_uuid)
                report["repaired_audit_intents"].extend(repaired_intents)

                swept = await self.reconcile_session_processes(session_uuid)
                report["swept_processes"].extend(swept)

        return report
