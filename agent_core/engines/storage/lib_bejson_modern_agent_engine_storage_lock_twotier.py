# Domains: [global, python, data_bejson, libraries_105]
"""
lib_bejson_modern_agent_engine_storage_lock_twotier.py | Canonical Tier 1 two-tier async + PID path lock engine | 10108 | 2026-11-29 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
"""
from pathlib import Path
from typing import Any
from agent_core.primitives.lib_bejson_modern_agent_path_lock import TwoTierPathLock
from agent_core.spi.lib_bejson_modern_agent_interfaces import EngineLifecycleMixin, PathLockInterface

VERSION = 10108


class TwoTierPidPathLockEngine(EngineLifecycleMixin, PathLockInterface):
    def __init__(self, **_ignored_options: Any):
        pass

    def lock(self, target_resource_path: Path, timeout_seconds: int = 10) -> TwoTierPathLock:
        return TwoTierPathLock(target_resource_path, timeout_seconds)
