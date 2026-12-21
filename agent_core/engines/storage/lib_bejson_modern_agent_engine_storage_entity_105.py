# Domains: [global, python, data_bejson, libraries_105]
"""
lib_bejson_modern_agent_engine_storage_entity_105.py | Canonical Tier 1 BEJSON 105 entity document engine | 10108 | 2026-11-29 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
"""
from typing import Any
from agent_core.primitives import lib_bejson_modern_agent_entity_documents as entity_documents_module
from agent_core.spi.lib_bejson_modern_agent_interfaces import (
    EngineLifecycleMixin, EntityDocumentsInterface, SchemaRegistryInterface,
)

VERSION = 10108


class Bejson105EntityDocumentEngine(EngineLifecycleMixin, EntityDocumentsInterface):
    def __init__(self, **_ignored_options: Any):
        pass

    def build_entity_document(self, registry: SchemaRegistryInterface, entity_name: str, **custom_headers) -> dict:
        return entity_documents_module.build_entity_document(registry, entity_name, **custom_headers)

    def append_row(self, document: dict, values_without_uuid_and_digest: list) -> str:
        return entity_documents_module.append_row(document, values_without_uuid_and_digest)

    def refresh_row_digest(self, document: dict, row: list) -> None:
        entity_documents_module.refresh_row_digest(document, row)

    def verify_document(self, document: dict) -> None:
        entity_documents_module.verify_document(document)
