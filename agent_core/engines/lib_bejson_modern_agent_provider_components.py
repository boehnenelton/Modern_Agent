"""
lib_bejson_modern_agent_provider_components.py | Deprecated V10108 compatibility shim re-exporting canonical Tier 4 provider engines | 10108 | 2026-11-29 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
"""
from agent_core.engines.provider.lib_bejson_modern_agent_engine_provider_aicore_rest import AiCoreGeminiRestTransportEngine
from agent_core.engines.provider.lib_bejson_modern_agent_engine_provider_cred_vault import SecureEnvVaultCredentialEngine
from agent_core.engines.provider.lib_bejson_modern_agent_engine_provider_stdlib_rest import StdlibGeminiRestTransportEngine

VERSION = 10108
DEPRECATED_SHIM = True

DefaultCredentialResolver = SecureEnvVaultCredentialEngine
DefaultProviderTransport = StdlibGeminiRestTransportEngine
RestTransport = StdlibGeminiRestTransportEngine
AICoreTransport = AiCoreGeminiRestTransportEngine
