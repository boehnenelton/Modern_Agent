"""
DEPRECATED (D4/I10): Do NOT run — destructive 3-column legacy schema. Use dev/tools/patch_hud_config_104a.py instead.
generate_component_config.py | Writes config/config.json (BEJSON 104a ScriptConfig) with subsystem/component enable booleans and implementation paths | 10102 | 2026-11-10 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
"""
import argparse
import json
import logging
import sys
from pathlib import Path

SCRIPT_PATH = Path(__file__).resolve().parent
PROJECT_ROOT_PATH = SCRIPT_PATH.parents[1]
sys.path.insert(0, str(PROJECT_ROOT_PATH))

from agent_core.primitives.lib_bejson_modern_agent_core_bootstrap import core_create_104a  # noqa: E402

VERSION = 10102
ENGINES_PACKAGE = "agent_core.engines."

BASE_SETTINGS = [
    ("local_lib_directory", "lib/", "Relative path to local dependency folder."),
    ("master_lib_source", "ENV:ADMIN_LIBRARIES_105", "Pointer to master Core library; resolved from definitions at runtime."),
    ("log_level", "INFO", "Default logging level."),
    ("component_import_allow_prefixes", ["agent_core.engines."], "Implementation class paths must start with one of these."),
    ("shard_row_cap", 256, "Maximum rows per shard before sealing."),
    ("payload_inline_cap", 65536, "Maximum inline turn payload bytes before blob spill."),
    ("max_tool_iterations_per_turn", 16, "Tool loop bound per turn."),
    ("process_grace_period_seconds", 1.5, "SIGTERM grace before SIGKILL on the process group."),
    ("process_group_empty_deadline_seconds", 2.0, "Bounded wait for the group to empty after termination."),
    ("process_escapee_sweep_enabled", True, "Sweep descendants that left the process group."),
    ("process_subreaper_enabled", False, "Request PR_SET_CHILD_SUBREAPER (feature-detected)."),
    ("probe_byte_cap", 1048576, "Maximum probe channel bytes read per command."),
    ("provider_credential_key_reference", "GEMINI_KEY_1", "Symbolic key name in secureenv_file.json."),
    ("provider_auth_header_name", "x-goog-api-key", "HTTP header used for provider authentication."),
    ("provider_base_url", "https://generativelanguage.googleapis.com/v1beta", "Provider REST base URL."),
    ("provider_model_name", "Gemini_3_8_Flash", "Canonical Name_Case model alias resolved via lib_bejson_AI_Core_models."),
    ("stream_pinned_cap_bytes", 262144, "Maximum bytes for pinned tool call metadata per response."),
    ("stream_narrative_cap_bytes", 2097152, "Maximum bytes for narrative text per response."),
    ("stream_line_cap_bytes", 1048576, "Maximum bytes for a single stream line/frame."),
    ("stream_deadline_seconds", 300.0, "Maximum wall-clock seconds for a streaming response."),
    ("provider_request_timeout_seconds", 30.0, "Per-request socket timeout seconds."),
    ("provider_max_retries", 3, "Maximum retry attempts on transient HTTP/network failures."),
    ("provider_initial_backoff_seconds", 0.1, "Initial exponential backoff seconds."),
    ("provider_max_backoff_seconds", 5.0, "Maximum backoff seconds."),
    ("provider_circuit_failure_threshold", 3, "Consecutive failures before opening circuit breaker."),
    ("provider_circuit_cooldown_seconds", 10.0, "Cooldown seconds while circuit breaker is open."),
    ("provider_ai_core_provider", "geminirest", "AI_Core provider path used by AICoreProviderTransport (only geminirest carries tools)."),
    ("provider_ai_core_use_key_rotation", True, "True: AI_Core resolves and rotates GEMINI_KEY_* from the vault; False: use the single credential resolver key."),
    ("provider_ai_core_max_key_retries", 2, "Key rotations AI_Core may attempt on 429/401/403 before failing."),
    ("provider_tool_channel", "native", "Tool channel for AICoreProviderTransport: native (functionCall) or xml (strict action tags)."),
    ("provider_action_tags_enabled", False, "Master switch for the XML action-tag channel (default off)."),
    ("provider_action_tags_max_per_response", 16, "Maximum action tags accepted in one response."),
    ("provider_action_tags_max_payload_bytes", 262144, "Maximum payload bytes per action tag."),
    ("gatekeeper_auto_approve_up_to", "HIGH", "Highest risk level automatically approved by default policy."),
    ("gatekeeper_require_confirmation_from", "HIGH", "Lowest risk level routed through ConfirmationDispatcher."),
    ("gatekeeper_confirmation_timeout_seconds", 10.0, "Confirmation callback timeout seconds."),
    ("containment_require_namespace_sandbox", False, "Require external sandbox binary (e.g. bwrap) when true."),
]

# subsystem -> (implementation module, [(component, implementation class name)])
COMPONENT_TABLE = {
    "storage": ("lib_bejson_modern_agent_storage_components", [
        ("sanitizer", "DefaultSanitizer"), ("row_digest", "DefaultRowDigest"),
        ("atomic_writer", "DefaultAtomicWriter"), ("path_lock", "DefaultPathLock"),
        ("schema_registry", "DefaultSchemaRegistry"), ("entity_documents", "DefaultEntityDocuments"),
        ("shard_store", "DefaultShardStore"),
    ]),
    "process": ("lib_bejson_modern_agent_process_components", [
        ("process_inspector", "DefaultProcessInspector"), ("probe_channel", "DefaultProbeChannel"),
        ("process_recorder", "DefaultShardProcessRecorder"), ("process_supervisor", "DefaultProcessSupervisor"),
    ]),
    "session": ("lib_bejson_modern_agent_session_components", [
        ("state_machine", "DefaultStateMachineValidator"), ("audit_trail", "DefaultAuditTrailManager"),
        ("session_manager", "DefaultSessionManager"), ("reconciler", "DefaultReconciler"),
    ]),
    "provider": ("lib_bejson_modern_agent_provider_components", [
        ("credential_resolver", "DefaultCredentialResolver"),
        ("provider_transport", "DefaultProviderTransport"),
    ]),
    "action": ("lib_bejson_modern_agent_action_components", [
        ("capability_tokens", "DefaultCapabilityTokens"),
        ("confirmation_dispatcher", "DefaultConfirmationDispatcher"),
        ("gatekeeper", "DefaultActionGatekeeper"),
        ("containment", "DefaultProcessContainment"),
        ("tool_executor", "DefaultActionExecutor"),
    ]),
    "event_loop": ("lib_bejson_modern_agent_event_loop_components", [
        ("orchestrator", "DefaultOrchestrator"),
    ]),
}


def build_config_document() -> dict:
    fields = [{"name": "setting_name", "type": "string"}, {"name": "setting_value", "type": "any"},
              {"name": "description", "type": "string"}]
    values = [list(row) for row in BASE_SETTINGS]
    for subsystem_name, (module_name, components) in COMPONENT_TABLE.items():
        values.append([f"subsystem.{subsystem_name}.enabled", True, f"Master gate for {subsystem_name}."])
        for component_name, class_name in components:
            prefix = f"component.{subsystem_name}.{component_name}"
            values.append([f"{prefix}.enabled", True, f"Gate for {subsystem_name}/{component_name}."])
            values.append([f"{prefix}.implementation", f"{ENGINES_PACKAGE}{module_name}.{class_name}",
                           f"Implementation of {component_name}."])
    return core_create_104a("ScriptConfig", fields, values)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    argument_parser = argparse.ArgumentParser(description="Generate config/config.json")
    argument_parser.add_argument("--output", default=str(PROJECT_ROOT_PATH / "config" / "config.json"))
    arguments = argument_parser.parse_args()
    document = build_config_document()
    Path(arguments.output).write_text(json.dumps(document, indent=2), encoding="utf-8")
    logging.info("wrote %s (%d settings)", arguments.output, len(document["Values"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
