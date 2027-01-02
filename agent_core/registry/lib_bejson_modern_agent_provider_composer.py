# Domains: [global, python, bejson105, libraries_105]
"""
lib_bejson_modern_agent_provider_composer.py | Builds the Tier 4 provider stack by resolving components through the config-gated router | 10102 | 2026-11-17 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
"""
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Optional

from agent_core.lib_bejson_modern_agent_constants import (
    DEFAULT_ACTION_TAGS_MAX_PAYLOAD_BYTES, DEFAULT_ACTION_TAGS_MAX_PER_RESPONSE,
    DEFAULT_AI_CORE_MAX_KEY_RETRIES, DEFAULT_CIRCUIT_COOLDOWN_SECONDS,
    DEFAULT_CIRCUIT_FAILURE_THRESHOLD, DEFAULT_CONTEXT_BUBBLE_REBUILD_INTERVAL,
    DEFAULT_INITIAL_BACKOFF_SECONDS,
    DEFAULT_MAX_BACKOFF_SECONDS, DEFAULT_PROVIDER_AI_CORE_PROVIDER,
    DEFAULT_PROVIDER_AUTH_HEADER_NAME, DEFAULT_PROVIDER_BASE_URL,
    DEFAULT_PROVIDER_CREDENTIAL_KEY_REFERENCE, DEFAULT_PROVIDER_MAX_RETRIES,
    DEFAULT_PROVIDER_MODEL_NAME, DEFAULT_PROVIDER_TOOL_CHANNEL,
    DEFAULT_REQUEST_TIMEOUT_SECONDS, DEFAULT_STREAM_DEADLINE_SECONDS,
    DEFAULT_STREAM_LINE_CAP_BYTES, DEFAULT_STREAM_NARRATIVE_CAP_BYTES,
    DEFAULT_STREAM_PINNED_CAP_BYTES,
)
from agent_core.registry.lib_bejson_modern_agent_component_router import ComponentRouter
from agent_core.spi.lib_bejson_modern_agent_interfaces import (
    CredentialResolverInterface, ProviderTransportInterface,
)

VERSION = 10108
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
        key_reference=str(config.get("provider_credential_key_reference", DEFAULT_PROVIDER_CREDENTIAL_KEY_REFERENCE)),
        header_name=str(config.get("provider_auth_header_name", DEFAULT_PROVIDER_AUTH_HEADER_NAME)),
        secureenv_path=secureenv_path,
        fallback_env=fallback_env,
    )
    provider_transport = resolve(
        "provider_transport",
        ProviderTransportInterface,
        credential_resolver=credential_resolver,
        base_url=base_url_override or str(config.get("provider_base_url", DEFAULT_PROVIDER_BASE_URL)),
        model_name=str(config.get("provider_model_name", DEFAULT_PROVIDER_MODEL_NAME)),
        pinned_cap_bytes=int(config.get("stream_pinned_cap_bytes", DEFAULT_STREAM_PINNED_CAP_BYTES)),
        narrative_cap_bytes=int(config.get("stream_narrative_cap_bytes", DEFAULT_STREAM_NARRATIVE_CAP_BYTES)),
        line_cap_bytes=int(config.get("stream_line_cap_bytes", DEFAULT_STREAM_LINE_CAP_BYTES)),
        stream_deadline_seconds=float(config.get("stream_deadline_seconds", DEFAULT_STREAM_DEADLINE_SECONDS)),
        request_timeout_seconds=float(config.get("provider_request_timeout_seconds", DEFAULT_REQUEST_TIMEOUT_SECONDS)),
        max_retries=int(config.get("provider_max_retries", DEFAULT_PROVIDER_MAX_RETRIES)),
        initial_backoff_seconds=float(config.get("provider_initial_backoff_seconds", DEFAULT_INITIAL_BACKOFF_SECONDS)),
        max_backoff_seconds=float(config.get("provider_max_backoff_seconds", DEFAULT_MAX_BACKOFF_SECONDS)),
        circuit_failure_threshold=int(config.get("provider_circuit_failure_threshold", DEFAULT_CIRCUIT_FAILURE_THRESHOLD)),
        circuit_cooldown_seconds=float(config.get("provider_circuit_cooldown_seconds", DEFAULT_CIRCUIT_COOLDOWN_SECONDS)),
        # Options below are consumed only by AI_Core-based transports; the REST transport ignores them.
        ai_core_provider=str(config.get("provider_ai_core_provider", DEFAULT_PROVIDER_AI_CORE_PROVIDER)),
        ai_core_use_key_rotation=bool(config.get("provider_ai_core_use_key_rotation", True)),
        ai_core_max_key_retries=int(config.get("provider_ai_core_max_key_retries", DEFAULT_AI_CORE_MAX_KEY_RETRIES)),
        tool_channel=str(config.get("provider_tool_channel", DEFAULT_PROVIDER_TOOL_CHANNEL)),
        action_tags_enabled=bool(config.get("provider_action_tags_enabled", False)),
        action_tags_max_per_response=int(config.get("provider_action_tags_max_per_response", DEFAULT_ACTION_TAGS_MAX_PER_RESPONSE)),
        action_tags_max_payload_bytes=int(config.get("provider_action_tags_max_payload_bytes", DEFAULT_ACTION_TAGS_MAX_PAYLOAD_BYTES)),
        context_bubble_enabled=bool(config.get("gate.provider.context_bubble_enabled", True)),
        circuit_breaker_enabled=config.gate_enabled("gate.provider.circuit_breaker_enabled", True),
        query_leak_guard_enabled=config.gate_enabled("gate.provider.query_leak_guard_enabled", True),
        context_bubble_rebuild_interval=int(config.get("provider_context_bubble_rebuild_interval", DEFAULT_CONTEXT_BUBBLE_REBUILD_INTERVAL)),
    )
    return ProviderStack(credential_resolver, provider_transport)
