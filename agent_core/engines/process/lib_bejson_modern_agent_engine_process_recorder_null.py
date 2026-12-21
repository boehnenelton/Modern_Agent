# Domains: [global, python, data_bejson, libraries_105]
"""
lib_bejson_modern_agent_engine_process_recorder_null.py | Canonical Tier 2 no-op process recorder engine | 10108 | 2026-11-29 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
"""
from agent_core.process.lib_bejson_modern_agent_process_recorder import NullProcessRecorder
from agent_core.spi.lib_bejson_modern_agent_interfaces import EngineLifecycleMixin

VERSION = 10108


class NullProcessRecorderEngine(EngineLifecycleMixin, NullProcessRecorder):
    def __init__(self, **_unused_arguments):
        pass
