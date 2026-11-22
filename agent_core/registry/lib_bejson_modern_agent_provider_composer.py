"""
lib_bejson_modern_agent_provider_composer.py | Builds the Tier 4 provider stack by resolving components through the config-gated router | 10102 | 2026-11-17 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
"""
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Optional

from agent_core.registry.lib_bejson_modern_agent_component_router import ComponentRouter
from agent_core.spi.lib_bejson_modern_agent_interfaces import (
    CredentialResolverInterface, ProviderTransportInterface,
)

VERSION = 10102
PROVIDER_SUBSYSTEM = "provider"


@dataclass
class ProviderStack:
    credential_resolver: CredentialResolverInterface
    provider_transport: ProviderTransportInterface


def compose_provider_stack(router: ComponentRouter,
                           secureenv_path: Optional[Path] = None,
                           fallback_env: Optional[Dict[str, str]] = None,
                           base_url_override: Optional[str] = None) -> ProviderStack:
    config = router.config
    resolve = lambda component, interface, **arguments: router.resolve(  # noqa: E731
        PROVIDER_SUBSYSTEM, component, interface, **arguments)

    credential_resolver = resolve(
        "credential_resolver",
        CredentialResolverInterface,
        key_reference=str(config.get("provider_credential_key_reference", "GEMINI_KEY_1")),
        header_name=str(config.get("provider_auth_header_name", "x-goog-api-key")),
        secureenv_path=secureenv_path,
        fallback_env=fallback_env,
    )
    provider_transport = resolve(
        "provider_transport",
        ProviderTransportInterface,
        credential_resolver=credential_resolver,
        base_url=base_url_override or str(config.get("provider_base_url", "https://generativelanguage.googleapis.com/v1beta")),
        model_name=str(config.get("provider_model_name", "Gemini_3_6_Flash")),
        pinned_cap_bytes=int(config.get("stream_pinned_cap_bytes", 262144)),
        narrative_cap_bytes=int(config.get("stream_narrative_cap_bytes", 2097152)),
        line_cap_bytes=int(config.get("stream_line_cap_bytes", 1048576)),
        stream_deadline_seconds=float(config.get("stream_deadline_seconds", 300.0)),
        request_timeout_seconds=float(config.get("provider_request_timeout_seconds", 30.0)),
        max_retries=int(config.get("provider_max_retries", 3)),
        initial_backoff_seconds=float(config.get("provider_initial_backoff_seconds", 0.1)),
        max_backoff_seconds=float(config.get("provider_max_backoff_seconds", 5.0)),
        circuit_failure_threshold=int(config.get("provider_circuit_failure_threshold", 3)),
        circuit_cooldown_seconds=float(config.get("provider_circuit_cooldown_seconds", 10.0)),
        # Options below are consumed only by AI_Core-based transports; the REST transport ignores them.
        ai_core_provider=str(config.get("provider_ai_core_provider", "geminirest")),
        ai_core_use_key_rotation=bool(config.get("provider_ai_core_use_key_rotation", True)),
        ai_core_max_key_retries=int(config.get("provider_ai_core_max_key_retries", 2)),
        tool_channel=str(config.get("provider_tool_channel", "native")),
        action_tags_enabled=bool(config.get("provider_action_tags_enabled", False)),
        action_tags_max_per_response=int(config.get("provider_action_tags_max_per_response", 16)),
        action_tags_max_payload_bytes=int(config.get("provider_action_tags_max_payload_bytes", 262144)),
    )
    return ProviderStack(credential_resolver, provider_transport)
