# Domains: [global, python, data_bejson, libraries_105]
"""
lib_bejson_modern_agent_engine_storage_sanitizer_boundary.py | Canonical Tier 1 BEJSON boundary sanitizer engine | 10108 | 2026-11-29 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
"""
from typing import Any
from agent_core.primitives import lib_bejson_modern_agent_sanitizer as sanitizer_module
from agent_core.spi.lib_bejson_modern_agent_interfaces import EngineLifecycleMixin, SanitizerInterface

VERSION = 10108


class BejsonBoundarySanitizerEngine(EngineLifecycleMixin, SanitizerInterface):
    def __init__(self, **_ignored_options: Any):
        pass

    def sanitize_value(self, raw_value: Any) -> Any:
        return sanitizer_module.sanitize_value(raw_value)

    def sanitize_row(self, row_values: list) -> list:
        return sanitizer_module.sanitize_row(row_values)
