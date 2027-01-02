# Domains: [global, python, bejson105, libraries_105]
"""
lib_bejson_modern_agent_session_manager.py | Multi-session concurrency, CAS context swaps, turn commits, and revert enforcement | 10102 | 2026-11-10 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | 684cce77-0975-4290-a3cd-7fc7a9a04977
"""
import asyncio
import threading
import logging
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Mapping, Optional

from agent_core.lib_bejson_modern_agent_errors import (
    E_AGENT_GRAPH_POINTER_DESYNC, E_AGENT_REVERT_LOCK_VIOLATION,
    E_AGENT_SESSION_ISOLATION_BREACH, AgentError,
)
from agent_core.primitives.lib_bejson_modern_agent_atomic_writer import write_document_atomically
from agent_core.primitives.lib_bejson_modern_agent_core_bootstrap import core_get_field_map, core_load_file
from agent_core.primitives.lib_bejson_modern_agent_entity_documents import (
    append_row, build_entity_document, refresh_row_digest, verify_document,
)
from agent_core.primitives.lib_bejson_modern_agent_path_lock import TwoTierPathLock
from agent_core.session.lib_bejson_modern_agent_audit_trail import AuditTrailManager
from agent_core.session.lib_bejson_modern_agent_state_machine import StateMachineValidator
from agent_core.spi.lib_bejson_modern_agent_interfaces import (
    AGENT_STATE_IDLE, AGENT_STATE_TERMINATED, AuditCompletionRequest, AuditIntentRequest,
    ProcessInspectorInterface, SchemaRegistryInterface,
    SessionManagerInterface, SessionStateContext, ShardStoreInterface,
    TurnRequest,
)

LOGGER = logging.getLogger("modern_agent.session")
VERSION = 10102
SESSION_REGISTRY_ENTITY = "session_registry"
TURNS_SHARD_KIND = "TURNS"
DEFAULT_PAYLOAD_INLINE_CAP = 65536


class MultiSessionManager(SessionManagerInterface):
    def __init__(self, registry: SchemaRegistryInterface, shard_store: ShardStoreInterface,
                 audit_trail: AuditTrailManager, state_machine: StateMachineValidator,
                 inspector: ProcessInspectorInterface, database_root_path: Path,
                 data_root_path: Path, payload_inline_cap: int = DEFAULT_PAYLOAD_INLINE_CAP):
        self.registry = registry
        self.shard_store = shard_store
        self.audit_trail = audit_trail
        self.state_machine = state_machine
        self.inspector = inspector
        self.database_root_path = Path(database_root_path)
        self.data_root_path = Path(data_root_path)
        self.payload_inline_cap = payload_inline_cap
        self.session_registry_path = self.database_root_path / "entities" / "session_registry.105.bejson"

        self._session_contexts: Dict[str, SessionStateContext] = {}
        self._ctx_lock = threading.RLock()
        self._session_locks: Dict[str, asyncio.Lock] = {}

    def _lock_for_session(self, session_uuid: str) -> asyncio.Lock:
        if session_uuid not in self._session_locks:
            self._session_locks[session_uuid] = asyncio.Lock()
        return self._session_locks[session_uuid]

    def _load_registry_document(self) -> dict:
        if self.session_registry_path.exists():
            return core_load_file(str(self.session_registry_path))
        return build_entity_document(self.registry, SESSION_REGISTRY_ENTITY)

    async def create_session(self, working_directory_path: Path, environment: Mapping[str, str],
                             session_uuid: Optional[str] = None) -> SessionStateContext:
        """Create a new session record in session_registry and initialize SessionStateContext."""
        actual_session_uuid = session_uuid or str(uuid.uuid4())
        working_directory_path = Path(working_directory_path).resolve()
        working_directory_path.mkdir(parents=True, exist_ok=True)

        identity = self.inspector.identity_of(os.getpid())
        owner_pid = identity.process_id if identity else os.getpid()
        owner_start_ticks = identity.start_ticks if identity else 0

        now_utc = datetime.now(timezone.utc).isoformat()
        initial_context = SessionStateContext(
            session_uuid=actual_session_uuid,
            working_directory_path=working_directory_path,
            environment_variable_map=dict(environment),
            active_turn_uuid="",
            context_version=1,
            state_enum=AGENT_STATE_IDLE,
            owner_pid=owner_pid,
            owner_start_ticks=owner_start_ticks,
            head_turn_uuid="",
        )

        async with TwoTierPathLock(self.session_registry_path):
            registry_doc = self._load_registry_document()
            row_uuid = append_row(registry_doc, [
                str(working_directory_path),
                AGENT_STATE_IDLE,
                "",  # head_turn_uuid
                owner_pid,
                owner_start_ticks,
                1,  # context_version
                now_utc,
                now_utc,
            ])
            # Set the record UUID to match the requested session_uuid
            registry_doc["Values"][-1][0] = actual_session_uuid
            refresh_row_digest(registry_doc, registry_doc["Values"][-1])
            verify_document(registry_doc)
            write_document_atomically(self.session_registry_path, registry_doc)

        if environment:
            self._save_session_env_sidecar(actual_session_uuid, environment)
        self._session_contexts[actual_session_uuid] = initial_context
        return initial_context

    def get_session(self, session_uuid: str) -> SessionStateContext:
        if session_uuid not in self._session_contexts:
            # Attempt to hydrate from disk
            if self.session_registry_path.exists():
                registry_doc = self._load_registry_document()
                field_map = core_get_field_map(registry_doc)
                prefix = self.registry.entity_prefix(SESSION_REGISTRY_ENTITY) + "_"
                for row in registry_doc.get("Values", []):
                    if row[0] == session_uuid:
                        cwd = Path(row[field_map[prefix + "working_directory_path"]])
                        if not cwd.exists():
                            local_ws = (self.data_root_path / "sessions" / session_uuid / "workspace").resolve()
                            LOGGER.debug(
                                "Session %s workspace %s not present on this device; falling back to %s",
                                session_uuid,
                                cwd,
                                local_ws,
                            )
                            cwd = local_ws
                        state = row[field_map[prefix + "state_enum"]]
                        head = row[field_map[prefix + "head_turn_uuid"]]
                        pid = row[field_map[prefix + "owner_pid"]]
                        ticks = row[field_map[prefix + "owner_start_ticks"]]
                        ver = row[field_map[prefix + "context_version"]]
                        env_map = self._load_session_env_sidecar(session_uuid)
                        ctx = SessionStateContext(
                            session_uuid=session_uuid,
                            working_directory_path=cwd,
                            environment_variable_map=env_map,
                            active_turn_uuid="",
                            context_version=ver,
                            state_enum=state,
                            owner_pid=pid,
                            owner_start_ticks=ticks,
                            head_turn_uuid=head,
                        )
                        with self._ctx_lock:
                            self._session_contexts[session_uuid] = ctx
                        return ctx
            raise AgentError(f"session {session_uuid} not found", E_AGENT_SESSION_ISOLATION_BREACH)
        with self._ctx_lock:
            return self._session_contexts[session_uuid]

    async def swap_context(self, expected_context: SessionStateContext, new_context: SessionStateContext) -> None:
        """Compare-and-swap on context_version; raises E_AGENT_SESSION_ISOLATION_BREACH on stale context."""
        session_uuid = expected_context.session_uuid
        async with self._lock_for_session(session_uuid):
            current = self.get_session(session_uuid)
            if current.context_version != expected_context.context_version:
                raise AgentError(
                    f"CAS failed on session {session_uuid}: expected version {expected_context.context_version}, got {current.context_version}",
                    E_AGENT_SESSION_ISOLATION_BREACH,
                )

            updated = new_context.with_updates(context_version=current.context_version + 1)

            def _persist_swap() -> None:
                registry_doc = self._load_registry_document()
                field_map = core_get_field_map(registry_doc)
                prefix = self.registry.entity_prefix(SESSION_REGISTRY_ENTITY) + "_"
                for row in registry_doc.get("Values", []):
                    if row[0] == session_uuid:
                        row[field_map[prefix + "working_directory_path"]] = str(updated.working_directory_path)
                        row[field_map[prefix + "state_enum"]] = updated.state_enum
                        row[field_map[prefix + "head_turn_uuid"]] = updated.head_turn_uuid
                        row[field_map[prefix + "context_version"]] = updated.context_version
                        row[field_map[prefix + "updated_at"]] = datetime.now(timezone.utc).isoformat()
                        refresh_row_digest(registry_doc, row)
                        break
                verify_document(registry_doc)
                write_document_atomically(self.session_registry_path, registry_doc)

            async with TwoTierPathLock(self.session_registry_path):
                await asyncio.to_thread(_persist_swap)

            if updated.environment_variable_map:
                self._save_session_env_sidecar(session_uuid, updated.environment_variable_map)

            with self._ctx_lock:
                self._session_contexts[session_uuid] = updated

    def _session_env_path(self, session_uuid: str) -> Path:
        return self.data_root_path / "sessions" / session_uuid / "session_env.json"

    def _save_session_env_sidecar(self, session_uuid: str, env_map: Mapping[str, str]) -> None:
        try:
            import json as _json
            from agent_core.primitives.lib_bejson_modern_agent_atomic_writer import atomic_replace_file_content
            from agent_core.primitives.lib_bejson_modern_agent_core_bootstrap import ResilientPIDLock
            p = self._session_env_path(session_uuid)
            p.parent.mkdir(parents=True, exist_ok=True)
            safe = {str(k): str(v) for k, v in env_map.items() if not any(s in str(k).upper() for s in ("KEY", "SECRET", "TOKEN", "PASS", "AUTH"))}
            with ResilientPIDLock(p):
                atomic_replace_file_content(p, (_json.dumps(safe, sort_keys=True) + "\n").encode("utf-8"))
        except Exception as exc:
            LOGGER.debug("session env sidecar save skipped for %s: %s", session_uuid, exc)

    def _load_session_env_sidecar(self, session_uuid: str) -> Dict[str, str]:
        try:
            import json as _json
            p = self._session_env_path(session_uuid)
            if p.is_file():
                data = _json.loads(p.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    return {str(k): str(v) for k, v in data.items()}
        except Exception as exc:
            LOGGER.debug("session env sidecar load skipped for %s: %s", session_uuid, exc)
        return {}

    def update_context(
        self,
        session_uuid: str,
        expected_version: int,
        working_directory_path: Path,
        environment: Optional[Mapping[str, str]] = None,
    ) -> SessionStateContext:
        """Synchronous CAS context update for slash commands like /cd (FUN-03)."""
        from agent_core.primitives.lib_bejson_modern_agent_core_bootstrap import ResilientPIDLock
        current = self.get_session(session_uuid)
        if current.context_version != expected_version:
            raise AgentError(
                f"CAS failed on session {session_uuid}: expected version {expected_version}, got {current.context_version}",
                E_AGENT_SESSION_ISOLATION_BREACH,
            )
        new_env = dict(environment) if environment is not None else dict(current.environment_variable_map)
        updated = current.with_updates(
            working_directory_path=Path(working_directory_path).resolve(),
            environment_variable_map=new_env,
            context_version=current.context_version + 1,
        )
        with ResilientPIDLock(self.session_registry_path):
            registry_doc = self._load_registry_document()
            field_map = core_get_field_map(registry_doc)
            prefix = self.registry.entity_prefix(SESSION_REGISTRY_ENTITY) + "_"
            for row in registry_doc.get("Values", []):
                if row[0] == session_uuid:
                    row[field_map[prefix + "working_directory_path"]] = str(updated.working_directory_path)
                    row[field_map[prefix + "context_version"]] = updated.context_version
                    row[field_map[prefix + "updated_at"]] = datetime.now(timezone.utc).isoformat()
                    refresh_row_digest(registry_doc, row)
                    break
            verify_document(registry_doc)
            write_document_atomically(self.session_registry_path, registry_doc)
        if new_env:
            self._save_session_env_sidecar(session_uuid, new_env)
        with self._ctx_lock:
            self._session_contexts[session_uuid] = updated
        return updated

    def release_session(self, session_uuid: str) -> None:
        """Evict cached in-memory locks/contexts/shard-pointers for a terminated session."""
        with self._ctx_lock:
            self._session_contexts.pop(session_uuid, None)
        self._session_locks.pop(session_uuid, None)
        if hasattr(self.state_machine, "reset_session"):
            self.state_machine.reset_session(session_uuid)
        if hasattr(self.shard_store, "release_session"):
            self.shard_store.release_session(session_uuid)

    async def transition_state(self, session_uuid: str, target_state: str) -> SessionStateContext:
        """Validates and applies a state transition."""
        current = self.get_session(session_uuid)
        self.state_machine.validate_transition(session_uuid, current.state_enum, target_state)
        new_ctx = current.with_updates(state_enum=target_state)
        await self.swap_context(current, new_ctx)
        updated = self.get_session(session_uuid)
        if target_state == AGENT_STATE_TERMINATED:
            self.release_session(session_uuid)
        return updated

    def _get_turn_ancestry_path(self, session_uuid: str, head_uuid: str, target_parent_uuid: str) -> List[str]:
        """Collect list of turn_uuids along the path from head backward to target_parent_uuid."""
        shards = self.shard_store.load_shards(session_uuid, TURNS_SHARD_KIND)
        parent_by_turn: Dict[str, str] = {}
        for shard in shards:
            field_map = core_get_field_map(shard)
            parent_col = field_map[self.registry.column("turns_shard", "parent_uuid")]
            for row in shard.get("Values", []):
                turn_uuid = row[0]
                parent_by_turn[turn_uuid] = row[parent_col]

        path: List[str] = []
        curr = head_uuid
        visited = set()
        while curr:
            if curr in visited:
                raise AgentError("cycle in turn graph ancestry", E_AGENT_GRAPH_POINTER_DESYNC)
            visited.add(curr)
            path.append(curr)
            if curr == target_parent_uuid:
                return path
            curr = parent_by_turn.get(curr, "")
        if target_parent_uuid and target_parent_uuid not in visited:
            raise AgentError(f"parent turn {target_parent_uuid} not found in ancestry", E_AGENT_GRAPH_POINTER_DESYNC)
        return path

    def is_revert_locked(self, session_uuid: str, from_turn_uuid: str) -> bool:
        current = self.get_session(session_uuid)
        head_uuid = current.head_turn_uuid
        if not head_uuid or from_turn_uuid == head_uuid:
            return False
        ancestry = self._get_turn_ancestry_path(session_uuid, head_uuid, from_turn_uuid)
        return self.audit_trail.is_revert_locked(session_uuid, from_turn_uuid, ancestry)

    async def commit_turn(self, session_uuid: str, turn_request: TurnRequest) -> str:
        """
        Durably commits a turn to the session's TURNS shard.
        Checks revert lock if branching from an older parent.
        Handles payload blob spill if payload > payload_inline_cap.
        Updates session head_turn_uuid and context_version.
        """
        async with self._lock_for_session(session_uuid):
            current = self.get_session(session_uuid)

            # Check revert lock if branching from a past parent
            target_parent = turn_request.parent_uuid or current.head_turn_uuid
            if target_parent and current.head_turn_uuid and target_parent != current.head_turn_uuid:
                ancestry = self._get_turn_ancestry_path(session_uuid, current.head_turn_uuid, target_parent)
                if self.audit_trail.is_revert_locked(session_uuid, target_parent, ancestry):
                    raise AgentError(
                        f"branching from {target_parent} blocked by revert lock",
                        E_AGENT_REVERT_LOCK_VIOLATION,
                    )

            # Handle payload blob spill
            payload_bytes = turn_request.payload_content_text.encode("utf-8")
            inline_text = turn_request.payload_content_text
            blob_sha = turn_request.payload_blob_sha256
            if len(payload_bytes) > self.payload_inline_cap:
                blobs_dir = self.data_root_path / "sessions" / session_uuid / "blobs"
                blob_sha = self.shard_store.write_blob(blobs_dir, payload_bytes)
                inline_text = ""

            now_utc = datetime.now(timezone.utc).isoformat()
            values = [
                target_parent,
                turn_request.actor_role_enum,
                inline_text,
                blob_sha,
                turn_request.token_count_metric,
                now_utc,
            ]
            turn_uuid = await self.shard_store.append(session_uuid, TURNS_SHARD_KIND, values)

            # Update context head_turn_uuid
            updated_ctx = current.with_updates(
                head_turn_uuid=turn_uuid,
                active_turn_uuid=turn_uuid,
                context_version=current.context_version + 1,
            )

            def _persist_commit() -> None:
                registry_doc = self._load_registry_document()
                field_map = core_get_field_map(registry_doc)
                prefix = self.registry.entity_prefix(SESSION_REGISTRY_ENTITY) + "_"
                for row in registry_doc.get("Values", []):
                    if row[0] == session_uuid:
                        row[field_map[prefix + "head_turn_uuid"]] = turn_uuid
                        row[field_map[prefix + "context_version"]] = updated_ctx.context_version
                        row[field_map[prefix + "updated_at"]] = now_utc
                        refresh_row_digest(registry_doc, row)
                        break
                verify_document(registry_doc)
                write_document_atomically(self.session_registry_path, registry_doc)

            async with TwoTierPathLock(self.session_registry_path):
                await asyncio.to_thread(_persist_commit)

            with self._ctx_lock:
                self._session_contexts[session_uuid] = updated_ctx
            return turn_uuid

    async def record_intent(self, session_uuid: str, intent_request: AuditIntentRequest) -> str:
        return await self.audit_trail.record_intent(session_uuid, intent_request)

    async def record_completion(self, session_uuid: str, completion_request: AuditCompletionRequest) -> str:
        return await self.audit_trail.record_completion(session_uuid, completion_request)

    def list_active_sessions(self) -> List[SessionStateContext]:
        if not self.session_registry_path.exists():
            return []
        registry_doc = self._load_registry_document()
        sessions = []
        for row in registry_doc.get("Values", []):
            try:
                sessions.append(self.get_session(row[0]))
            except AgentError as exc:
                LOGGER.warning("skipping unreadable session %s in registry: %s", row[0], exc)
        return sessions
