"""
lib_bejson_modern_agent_event_loop_components.py | Deprecated V10108 compatibility shim re-exporting canonical Tier 6 event loop engines | 10108 | 2026-11-29 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
"""
from agent_core.engines.event_loop.lib_bejson_modern_agent_engine_loop_serial import SerialMultiSessionOrchestratorEngine

VERSION = 10108
DEPRECATED_SHIM = True

DefaultOrchestrator = SerialMultiSessionOrchestratorEngine
