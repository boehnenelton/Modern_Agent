# Domains: [global, python, bejson105, libraries_105]
"""
shard_writer.py | Per-session append shards: row cap, seal, hash chain, blob spill, bounded commit cost | 10102 | 2026-11-10 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | bf649137-6ad3-407f-9149-6af2d81dfa8f
"""
import hashlib
from datetime import datetime, timezone
import asyncio
from pathlib import Path
from typing import List

from agent_core.lib_bejson_modern_agent_errors import (
    E_AGENT_SHARD_CHAIN_BROKEN, E_AGENT_SHARD_SEAL_VIOLATION, AgentError,
)
from agent_core.primitives.lib_bejson_modern_agent_core_bootstrap import core_get_field_map, core_load_file
from agent_core.spi.lib_bejson_modern_agent_interfaces import (
    AtomicWriterInterface, EntityDocumentsInterface, PathLockInterface, SchemaRegistryInterface,
)

VERSION = 10102
SHARD_ROW_CAP_DEFAULT = 256
PAYLOAD_INLINE_CAP_DEFAULT = 65536
SHARD_INDEX_ENTITY = "shard_index"


def utc_timestamp() -> str:
    return datetime.now(timezone.utc).isoformat()


def file_sha256(file_path: Path) -> str:
    return hashlib.sha256(Path(file_path).read_bytes()).hexdigest()


class ShardWriter:
    """Appends rows to a session's active shard of one kind; rotates at the row cap."""

    def __init__(self, registry: SchemaRegistryInterface, database_root_path: Path,
                 entity_documents: EntityDocumentsInterface, atomic_writer: AtomicWriterInterface,
                 path_lock: PathLockInterface, shard_row_cap: int = SHARD_ROW_CAP_DEFAULT,
                 payload_blob_spill_enabled: bool = True,
                 shard_sealing_enabled: bool = True,
                 two_tier_locking_enabled: bool = True):
        self.registry = registry
        self.entity_documents = entity_documents
        self.atomic_writer = atomic_writer
        self.path_lock = path_lock
        self.database_root_path = Path(database_root_path)
        self.shard_row_cap = shard_row_cap
        self.payload_blob_spill_enabled = bool(payload_blob_spill_enabled)
        self.shard_sealing_enabled = bool(shard_sealing_enabled)
        self.two_tier_locking_enabled = bool(two_tier_locking_enabled)
        self.shard_index_path = self.database_root_path / "entities" / "shard_index.105.bejson"
        self._active_shard_by_key: dict = {}

    def release_session(self, session_uuid: str) -> None:
        """Evict active-shard cache entries belonging to a terminated session."""
        stale_keys = [k for k in self._active_shard_by_key if isinstance(k, tuple) and k and k[0] == session_uuid]
        for k in stale_keys:
            self._active_shard_by_key.pop(k, None)

    # ---- paths -------------------------------------------------------------
    def session_directory_path(self, session_uuid: str) -> Path:
        return self.database_root_path / "shards" / session_uuid

    def shard_file_path(self, session_uuid: str, shard_kind: str, sequence_index: int) -> Path:
        return self.session_directory_path(session_uuid) / f"{shard_kind.lower()}_{sequence_index:04d}.105a.bejson"

    def relative_shard_path(self, shard_path: Path) -> str:
        return str(shard_path.relative_to(self.database_root_path))

    # ---- shard_index -------------------------------------------------------
    def _load_shard_index(self) -> dict:
        if self.shard_index_path.exists():
            return core_load_file(str(self.shard_index_path))
        return self.entity_documents.build_entity_document(self.registry, SHARD_INDEX_ENTITY)

    def _index_rows_for(self, index_document: dict, session_uuid: str, shard_kind: str) -> List[list]:
        field_map = core_get_field_map(index_document)
        session_column = field_map[self.registry.column(SHARD_INDEX_ENTITY, "session_uuid_fk")]
        kind_column = field_map[self.registry.column(SHARD_INDEX_ENTITY, "kind_enum")]
        sequence_column = field_map[self.registry.column(SHARD_INDEX_ENTITY, "sequence_index")]
        matching_rows = [row for row in index_document["Values"]
                         if row[session_column] == session_uuid and row[kind_column] == shard_kind]
        return sorted(matching_rows, key=lambda row: row[sequence_column])

    def _index_value(self, index_document: dict, row: list, suffix: str):
        return row[core_get_field_map(index_document)[self.registry.column(SHARD_INDEX_ENTITY, suffix)]]

    def _set_index_value(self, index_document: dict, row: list, suffix: str, new_value) -> None:
        row[core_get_field_map(index_document)[self.registry.column(SHARD_INDEX_ENTITY, suffix)]] = new_value
        self.entity_documents.refresh_row_digest(index_document, row)

    # ---- shard creation ----------------------------------------------------
    def _new_shard_document(self, session_uuid: str, shard_kind: str, sequence_index: int,
                            previous_sha256: str) -> dict:
        return self.entity_documents.build_entity_document(
            self.registry, self.registry.entity_for_shard_kind(shard_kind),
            Session_Identifier=session_uuid, Shard_Kind=shard_kind,
            Shard_Sequence_Index=sequence_index, Shard_Previous_SHA256=previous_sha256,
            Shard_Sealed=False,
        )

    # ---- append ------------------------------------------------------------
    async def _resolve_active_shard(self, session_uuid: str, shard_kind: str) -> tuple:
        """Return (sequence_index, path) of the active shard, creating it under the index lock if needed."""
        cache_key = (session_uuid, shard_kind)
        if cache_key in self._active_shard_by_key:
            return self._active_shard_by_key[cache_key]
        def _resolve_sync() -> tuple:
            index_document = self._load_shard_index()
            index_rows = self._index_rows_for(index_document, session_uuid, shard_kind)
            if index_rows and not self._index_value(index_document, index_rows[-1], "sealed_flag"):
                sequence_index = self._index_value(index_document, index_rows[-1], "sequence_index")
                shard_path = self.shard_file_path(session_uuid, shard_kind, sequence_index)
                if not shard_path.exists():
                    previous_sha256 = (self._index_value(index_document, index_rows[-2], "sha256")
                                       if len(index_rows) > 1 else "")
                    self.atomic_writer.write_document(shard_path, self._new_shard_document(
                        session_uuid, shard_kind, sequence_index, previous_sha256))
            else:
                sequence_index = len(index_rows) + 1
                previous_sha256 = (self._index_value(index_document, index_rows[-1], "sha256")
                                   if index_rows else "")
                shard_path = self.shard_file_path(session_uuid, shard_kind, sequence_index)
                self.atomic_writer.write_document(shard_path, self._new_shard_document(
                    session_uuid, shard_kind, sequence_index, previous_sha256))
                self.entity_documents.append_row(index_document, [
                    session_uuid, shard_kind, sequence_index, self.relative_shard_path(shard_path),
                    0, "", previous_sha256, False, utc_timestamp()])
                self.entity_documents.verify_document(index_document)
                self.atomic_writer.write_document(self.shard_index_path, index_document)
            return (sequence_index, shard_path)

        async with self.path_lock.lock(self.shard_index_path):
            resolved = await asyncio.to_thread(_resolve_sync)
            self._active_shard_by_key[cache_key] = resolved
            return resolved

    async def _record_seal(self, session_uuid: str, shard_kind: str, sequence_index: int,
                           shard_path: Path, row_count: int) -> None:
        def _seal_sync() -> None:
            index_document = self._load_shard_index()
            for row in self._index_rows_for(index_document, session_uuid, shard_kind):
                if self._index_value(index_document, row, "sequence_index") == sequence_index:
                    self._set_index_value(index_document, row, "sha256", file_sha256(shard_path))
                    self._set_index_value(index_document, row, "sealed_flag", True)
                    self._set_index_value(index_document, row, "row_count", row_count)
            self.entity_documents.verify_document(index_document)
            self.atomic_writer.write_document(self.shard_index_path, index_document)

        async with self.path_lock.lock(self.shard_index_path):
            await asyncio.to_thread(_seal_sync)
        self._active_shard_by_key.pop((session_uuid, shard_kind), None)

    async def append(self, session_uuid: str, shard_kind: str, values_without_uuid_and_digest: list) -> str:
        """Durably append one row; returns its record_uuid.

        Commit cost is O(shard_row_cap). Sessions lock only their own shard file; the shared
        shard_index is locked only on shard creation and seal.
        """
        sequence_index, shard_path = await self._resolve_active_shard(session_uuid, shard_kind)
        def _append_sync() -> tuple:
            shard_document = core_load_file(str(shard_path))
            if shard_document is None:
                shard_document = self._new_shard_document(session_uuid, shard_kind, sequence_index, "")
            if shard_document.get("Shard_Sealed"):
                self._active_shard_by_key.pop((session_uuid, shard_kind), None)
                raise AgentError(f"write to sealed shard {shard_path.name}", E_AGENT_SHARD_SEAL_VIOLATION)
            rec_uuid = self.entity_documents.append_row(shard_document, values_without_uuid_and_digest)
            self.entity_documents.verify_document(shard_document)
            r_count = len(shard_document["Values"])
            s_now = r_count >= self.shard_row_cap
            if s_now:
                shard_document["Shard_Sealed"] = True
            self.atomic_writer.write_document(shard_path, shard_document)
            return rec_uuid, r_count, s_now

        async with self.path_lock.lock(shard_path):
            record_uuid, row_count, seal_now = await asyncio.to_thread(_append_sync)
        if seal_now:
            await self._record_seal(session_uuid, shard_kind, sequence_index, shard_path, row_count)
        return record_uuid

    # ---- read / verify -----------------------------------------------------
    def load_shards(self, session_uuid: str, shard_kind: str) -> List[dict]:
        index_document = self._load_shard_index()
        return [core_load_file(str(self.database_root_path / self._index_value(index_document, row, "relative_path")))
                for row in self._index_rows_for(index_document, session_uuid, shard_kind)]

    def verify_chain(self, session_uuid: str, shard_kind: str) -> None:
        """Verify sealed hashes, previous-hash linkage, and per-shard integrity/digests."""
        index_document = self._load_shard_index()
        self.entity_documents.verify_document(index_document)
        expected_previous = ""
        for row in self._index_rows_for(index_document, session_uuid, shard_kind):
            shard_path = self.database_root_path / self._index_value(index_document, row, "relative_path")
            shard_document = core_load_file(str(shard_path))
            self.entity_documents.verify_document(shard_document)
            if shard_document.get("Shard_Previous_SHA256") != expected_previous:
                raise AgentError(f"chain broken at {shard_path.name}", E_AGENT_SHARD_CHAIN_BROKEN)
            if self._index_value(index_document, row, "sealed_flag"):
                recorded_sha256 = self._index_value(index_document, row, "sha256")
                if file_sha256(shard_path) != recorded_sha256:
                    raise AgentError(f"sealed shard hash mismatch {shard_path.name}", E_AGENT_SHARD_CHAIN_BROKEN)
                expected_previous = recorded_sha256
            else:
                expected_previous = ""

    # ---- blobs -------------------------------------------------------------
    def write_blob(self, blob_directory_path: Path, payload_bytes: bytes) -> str:
        """Write-once content-addressed blob; returns its sha256."""
        blob_sha256 = hashlib.sha256(payload_bytes).hexdigest()
        blob_path = Path(blob_directory_path) / blob_sha256
        if not blob_path.exists():
            self.atomic_writer.replace_content(blob_path, payload_bytes)
        return blob_sha256
