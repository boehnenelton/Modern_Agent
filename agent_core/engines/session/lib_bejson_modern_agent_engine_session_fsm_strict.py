# Domains: [global, python, data_bejson, libraries_105]
"""
lib_bejson_modern_agent_engine_session_fsm_strict.py | Canonical Tier 3 strict turn state-machine engine | 10108 | 2026-11-29 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
"""
from agent_core.session.lib_bejson_modern_agent_state_machine import StateMachineValidator
from agent_core.spi.lib_bejson_modern_agent_interfaces import EngineLifecycleMixin

VERSION = 10108


class StrictTurnStateMachineEngine(EngineLifecycleMixin, StateMachineValidator):
    pass
