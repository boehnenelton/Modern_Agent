"""
lib_bejson_modern_agent_provider_components.py | Default implementations of Tier 4 provider interfaces (selected via config only) | 10102 | 2026-11-17 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
"""
from agent_core.engines.lib_bejson_modern_agent_ai_core_transport import AICoreProviderTransport
from agent_core.provider.lib_bejson_modern_agent_credentials import VaultCredentialResolver
from agent_core.provider.lib_bejson_modern_agent_provider_transport import RestProviderTransport

VERSION = 10102

DefaultCredentialResolver = VaultCredentialResolver
DefaultProviderTransport = RestProviderTransport
RestTransport = RestProviderTransport
AICoreTransport = AICoreProviderTransport  # default in config.json via component.provider.provider_transport.implementation
