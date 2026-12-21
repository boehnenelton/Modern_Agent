# Domains: [global, python, data_bejson, libraries_105]
"""
lib_bejson_modern_agent_engine_provider_aicore_rest.py | Canonical Tier 4 AI_Core Gemini REST provider transport engine | 10108 | 2026-11-29 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
"""
from agent_core.provider.lib_bejson_modern_agent_ai_core_transport import (
    AICoreProviderTransport, _load_ai_core,
)
from agent_core.spi.lib_bejson_modern_agent_interfaces import EngineLifecycleMixin

VERSION = 10108


class AiCoreGeminiRestTransportEngine(EngineLifecycleMixin, AICoreProviderTransport):
    pass
