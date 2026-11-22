"""
lib_bejson_modern_agent_storage_components.py | Default implementations of the storage interfaces (selected via config, never imported directly by callers) | 10102 | 2026-11-10 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
"""
from pathlib import Path
from typing import Any, Sequence

from agent_core.primitives import lib_bejson_modern_agent_atomic_writer as atomic_writer_module
from agent_core.primitives import lib_bejson_modern_agent_entity_documents as entity_documents_module
from agent_core.primitives import lib_bejson_modern_agent_row_digest as row_digest_module
from agent_core.primitives import lib_bejson_modern_agent_sanitizer as sanitizer_module
from agent_core.primitives.lib_bejson_modern_agent_schema_registry import SchemaRegistry
from agent_core.primitives.lib_bejson_modern_agent_shard_writer import ShardWriter
from agent_core.primitives.lib_bejson_modern_agent_path_lock import TwoTierPathLock
from agent_core.spi.lib_bejson_modern_agent_interfaces import (
    AtomicWriterInterface, EntityDocumentsInterface, PathLockInterface, RowDigestInterface,
    SanitizerInterface, SchemaRegistryInterface, ShardStoreInterface,
)

VERSION = 10102


class DefaultSanitizer(SanitizerInterface):
    def sanitize_value(self, raw_value: Any) -> Any:
        return sanitizer_module.sanitize_value(raw_value)

    def sanitize_row(self, row_values: list) -> list:
        return sanitizer_module.sanitize_row(row_values)


class DefaultRowDigest(RowDigestInterface):
    def compute_row_digest(self, record_uuid: str, row_values_excluding_digest: Sequence) -> str:
        return row_digest_module.compute_row_digest(record_uuid, row_values_excluding_digest)


class DefaultAtomicWriter(AtomicWriterInterface):
    def replace_content(self, destination_file_path: Path, serialized_document_bytes: bytes) -> None:
        atomic_writer_module.atomic_replace_file_content(destination_file_path, serialized_document_bytes)

    def write_document(self, destination_file_path: Path, document: dict) -> None:
        atomic_writer_module.write_document_atomically(destination_file_path, document)


class DefaultPathLock(PathLockInterface):
    def lock(self, target_resource_path: Path, timeout_seconds: int = 10):
        return TwoTierPathLock(target_resource_path, timeout_seconds)


class DefaultSchemaRegistry(SchemaRegistry, SchemaRegistryInterface):
    pass


class DefaultEntityDocuments(EntityDocumentsInterface):
    def build_entity_document(self, registry: SchemaRegistryInterface, entity_name: str, **custom_headers) -> dict:
        return entity_documents_module.build_entity_document(registry, entity_name, **custom_headers)

    def append_row(self, document: dict, values_without_uuid_and_digest: list) -> str:
        return entity_documents_module.append_row(document, values_without_uuid_and_digest)

    def refresh_row_digest(self, document: dict, row: list) -> None:
        entity_documents_module.refresh_row_digest(document, row)

    def verify_document(self, document: dict) -> None:
        entity_documents_module.verify_document(document)


class DefaultShardStore(ShardWriter, ShardStoreInterface):
    """ShardWriter with every collaborator injected through interfaces."""
