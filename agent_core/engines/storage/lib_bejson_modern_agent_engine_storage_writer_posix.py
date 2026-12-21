# Domains: [global, python, data_bejson, libraries_105]
"""
lib_bejson_modern_agent_engine_storage_writer_posix.py | Canonical Tier 1 POSIX atomic writer engine | 10108 | 2026-11-29 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
"""
from pathlib import Path
from typing import Any
from agent_core.primitives import lib_bejson_modern_agent_atomic_writer as atomic_writer_module
from agent_core.spi.lib_bejson_modern_agent_interfaces import AtomicWriterInterface, EngineLifecycleMixin

VERSION = 10108


class PosixAtomicWriterEngine(EngineLifecycleMixin, AtomicWriterInterface):
    def __init__(self, **_ignored_options: Any):
        pass

    def replace_content(self, destination_file_path: Path, serialized_document_bytes: bytes) -> None:
        atomic_writer_module.atomic_replace_file_content(destination_file_path, serialized_document_bytes)

    def write_document(self, destination_file_path: Path, document: dict) -> None:
        atomic_writer_module.write_document_atomically(destination_file_path, document)
