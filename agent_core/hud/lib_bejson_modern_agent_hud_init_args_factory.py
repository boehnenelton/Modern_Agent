# Domains: [global, python, bejson105, libraries_105]
"""
lib_bejson_modern_agent_hud_init_args_factory.py | ComponentInitArgsFactory mirroring composer kwargs for live EngineSwitchCoordinator swaps (H10/§11.5) | 10109 | 2026-12-02 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Optional

from agent_core.lib_bejson_modern_agent_constants import (
    DEFAULT_ACTION_TAGS_MAX_PAYLOAD_BYTES,
    DEFAULT_ACTION_TAGS_MAX_PER_RESPONSE,
    DEFAULT_AI_CORE_MAX_KEY_RETRIES,
    DEFAULT_CIRCUIT_COOLDOWN_SECONDS,
    DEFAULT_CIRCUIT_FAILURE_THRESHOLD,
    DEFAULT_CONTEXT_BUBBLE_REBUILD_INTERVAL,
    DEFAULT_INITIAL_BACKOFF_SECONDS,
    DEFAULT_MAX_BACKOFF_SECONDS,
    DEFAULT_PAYLOAD_INLINE_CAP_BYTES,
    DEFAULT_PROVIDER_AI_CORE_PROVIDER,
    DEFAULT_PROVIDER_BASE_URL,
    DEFAULT_PROVIDER_MAX_RETRIES,
    DEFAULT_PROVIDER_MODEL_NAME,
    DEFAULT_PROVIDER_TOOL_CHANNEL,
    DEFAULT_REQUEST_TIMEOUT_SECONDS,
    DEFAULT_STREAM_DEADLINE_SECONDS,
    DEFAULT_STREAM_LINE_CAP_BYTES,
    DEFAULT_STREAM_NARRATIVE_CAP_BYTES,
    DEFAULT_STREAM_PINNED_CAP_BYTES,
)
from agent_core.primitives.lib_bejson_modern_agent_config import ModularConfig

VERSION = 10109


class ComponentInitArgsFactory:
    """Provides verified constructor kwargs for IDLE-boundary EngineSwitchCoordinator swaps."""

    def __init__(
        self,
        config: ModularConfig,
        *,
        storage_stack: Any = None,
        process_stack: Any = None,
        session_stack: Any = None,
        provider_stack: Any = None,
        action_stack: Any = None,
        data_root_path: Optional[Path] = None,
    ):
        self.config = config
        self.storage_stack = storage_stack
        self.process_stack = process_stack
        self.session_stack = session_stack
        self.provider_stack = provider_stack
        self.action_stack = action_stack
        self.data_root_path = Path(data_root_path) if data_root_path else Path("data")

    def kwargs_for(self, subsystem: str, component: str) -> Dict[str, Any]:
        c = self.config
        key = (subsystem, component)
        if key == ("provider", "provider_transport") and self.provider_stack is not None:
            return {
                "credential_resolver": self.provider_stack.credential_resolver,
                "base_url": str(c.get("provider_base_url", DEFAULT_PROVIDER_BASE_URL)),
                "model_name": str(c.get("provider_model_name", DEFAULT_PROVIDER_MODEL_NAME)),
                "pinned_cap_bytes": int(c.get("stream_pinned_cap_bytes", DEFAULT_STREAM_PINNED_CAP_BYTES)),
                "narrative_cap_bytes": int(c.get("stream_narrative_cap_bytes", DEFAULT_STREAM_NARRATIVE_CAP_BYTES)),
                "line_cap_bytes": int(c.get("stream_line_cap_bytes", DEFAULT_STREAM_LINE_CAP_BYTES)),
                "stream_deadline_seconds": float(c.get("stream_deadline_seconds", DEFAULT_STREAM_DEADLINE_SECONDS)),
                "request_timeout_seconds": float(c.get("provider_request_timeout_seconds", DEFAULT_REQUEST_TIMEOUT_SECONDS)),
                "max_retries": int(c.get("provider_max_retries", DEFAULT_PROVIDER_MAX_RETRIES)),
                "initial_backoff_seconds": float(c.get("provider_initial_backoff_seconds", DEFAULT_INITIAL_BACKOFF_SECONDS)),
                "max_backoff_seconds": float(c.get("provider_max_backoff_seconds", DEFAULT_MAX_BACKOFF_SECONDS)),
                "circuit_failure_threshold": int(c.get("provider_circuit_failure_threshold", DEFAULT_CIRCUIT_FAILURE_THRESHOLD)),
                "circuit_cooldown_seconds": float(c.get("provider_circuit_cooldown_seconds", DEFAULT_CIRCUIT_COOLDOWN_SECONDS)),
                "ai_core_provider": str(c.get("provider_ai_core_provider", DEFAULT_PROVIDER_AI_CORE_PROVIDER)),
                "ai_core_use_key_rotation": bool(c.get("provider_ai_core_use_key_rotation", True)),
                "ai_core_max_key_retries": int(c.get("provider_ai_core_max_key_retries", DEFAULT_AI_CORE_MAX_KEY_RETRIES)),
                "tool_channel": str(c.get("provider_tool_channel", DEFAULT_PROVIDER_TOOL_CHANNEL)),
                "action_tags_enabled": bool(c.get("provider_action_tags_enabled", False)),
                "action_tags_max_per_response": int(c.get("provider_action_tags_max_per_response", DEFAULT_ACTION_TAGS_MAX_PER_RESPONSE)),
                "action_tags_max_payload_bytes": int(c.get("provider_action_tags_max_payload_bytes", DEFAULT_ACTION_TAGS_MAX_PAYLOAD_BYTES)),
                "context_bubble_enabled": bool(c.get("gate.provider.context_bubble_enabled", True)),
                "context_bubble_rebuild_interval": int(c.get("provider_context_bubble_rebuild_interval", DEFAULT_CONTEXT_BUBBLE_REBUILD_INTERVAL)),
            }

        if key == ("session", "session_manager") and self.storage_stack and self.session_stack and self.process_stack:
            return {
                "registry": self.storage_stack.schema_registry,
                "shard_store": self.storage_stack.shard_store,
                "audit_trail": self.session_stack.audit_trail,
                "state_machine": self.session_stack.state_machine,
                "inspector": self.process_stack.inspector,
                "database_root_path": self.storage_stack.shard_store.database_root_path,
                "data_root_path": self.data_root_path,
                "payload_inline_cap": int(c.get("payload_inline_cap", DEFAULT_PAYLOAD_INLINE_CAP_BYTES)),
            }

        if key == ("action", "tool_executor") and self.action_stack and self.process_stack and self.storage_stack:
            return {
                "gatekeeper": self.action_stack.gatekeeper,
                "containment": self.action_stack.containment,
                "process_supervisor": self.process_stack.supervisor,
                "atomic_writer": self.storage_stack.atomic_writer,
            }

        if key == ("process", "process_recorder") and self.storage_stack:
            return {
                "shard_store": self.storage_stack.shard_store,
                "registry": self.storage_stack.schema_registry,
            }

        if key == ("event_loop", "orchestrator") and self.session_stack and self.provider_stack and self.action_stack:
            return {
                "session_manager": self.session_stack.session_manager,
                "reconciler": self.session_stack.reconciler,
                "provider_transport": self.provider_stack.provider_transport,
                "gatekeeper": self.action_stack.gatekeeper,
                "tool_executor": self.action_stack.tool_executor,
                "data_root_path": self.data_root_path,
                "loop_detector_enabled": c.gate_enabled("gate.execution.loop_detector_enabled", default=True),
                "concurrent_read_batching_enabled": c.gate_enabled("gate.execution.concurrent_read_batching_enabled", default=True),
                "three_tier_memory_enabled": c.gate_enabled("gate.storage.three_tier_memory_enabled", default=True),
            }

        return {}
