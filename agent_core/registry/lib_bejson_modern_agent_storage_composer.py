# Domains: [global, python, bejson105, libraries_105]
"""
lib_bejson_modern_agent_storage_composer.py | Builds the storage stack by resolving every component through the config-gated router | 10102 | 2026-11-10 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
"""
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from agent_core.lib_bejson_modern_agent_constants import DEFAULT_SHARD_ROW_CAP
from agent_core.registry.lib_bejson_modern_agent_component_router import ComponentRouter
from agent_core.spi.lib_bejson_modern_agent_interfaces import (
    AtomicWriterInterface, EntityDocumentsInterface, PathLockInterface, RowDigestInterface,
    SanitizerInterface, SchemaRegistryInterface, ShardStoreInterface,
)

VERSION = 10107
STORAGE_SUBSYSTEM = "storage"


@dataclass
class StorageStack:
    sanitizer: SanitizerInterface
    row_digest: RowDigestInterface
    atomic_writer: AtomicWriterInterface
    path_lock: PathLockInterface
    schema_registry: SchemaRegistryInterface
    entity_documents: EntityDocumentsInterface
    shard_store: ShardStoreInterface


def compose_storage_stack(router: ComponentRouter, database_root_path: Path,
                          registry_path: Optional[Path] = None) -> StorageStack:
    """Every piece is resolved through the router; a disabled gate raises its typed error."""
    resolve = lambda component, interface, **arguments: router.resolve(  # noqa: E731
        STORAGE_SUBSYSTEM, component, interface, **arguments)
    sanitizer = resolve("sanitizer", SanitizerInterface)
    row_digest = resolve("row_digest", RowDigestInterface)
    atomic_writer = resolve("atomic_writer", AtomicWriterInterface)
    path_lock = resolve("path_lock", PathLockInterface)
    registry_arguments = {"registry_path": registry_path} if registry_path else {}
    schema_registry = resolve("schema_registry", SchemaRegistryInterface, **registry_arguments)
    entity_documents = resolve("entity_documents", EntityDocumentsInterface)
    shard_store = resolve(
        "shard_store", ShardStoreInterface,
        registry=schema_registry, database_root_path=database_root_path,
        entity_documents=entity_documents, atomic_writer=atomic_writer, path_lock=path_lock,
        shard_row_cap=int(router.config.get("shard_row_cap", DEFAULT_SHARD_ROW_CAP)),
        payload_blob_spill_enabled=router.config.gate_enabled("gate.storage.payload_blob_spill_enabled", True),
        shard_sealing_enabled=router.config.gate_enabled("gate.storage.shard_sealing_enabled", True),
        two_tier_locking_enabled=router.config.gate_enabled("gate.storage.two_tier_locking_enabled", True),
    )
    return StorageStack(sanitizer, row_digest, atomic_writer, path_lock,
                        schema_registry, entity_documents, shard_store)
