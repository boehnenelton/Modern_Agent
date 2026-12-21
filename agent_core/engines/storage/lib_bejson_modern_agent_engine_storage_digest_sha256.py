# Domains: [global, python, data_bejson, libraries_105]
"""
lib_bejson_modern_agent_engine_storage_digest_sha256.py | Canonical Tier 1 SHA-256 row digest engine | 10108 | 2026-11-29 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
"""
from typing import Any, Sequence
from agent_core.primitives import lib_bejson_modern_agent_row_digest as row_digest_module
from agent_core.spi.lib_bejson_modern_agent_interfaces import EngineLifecycleMixin, RowDigestInterface

VERSION = 10108


class Sha256RowDigestEngine(EngineLifecycleMixin, RowDigestInterface):
    def __init__(self, **_ignored_options: Any):
        pass

    def compute_row_digest(self, record_uuid: str, row_values_excluding_digest: Sequence) -> str:
        return row_digest_module.compute_row_digest(record_uuid, row_values_excluding_digest)
