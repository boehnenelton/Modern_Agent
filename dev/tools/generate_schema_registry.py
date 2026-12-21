# Domains: [global, python, data_bejson, libraries_105]
"""
generate_schema_registry.py | Generates config/schema_registry.105a.bejson from the entity definitions in spec section 4.4 | 10102 | 2026-11-10 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
This file is the only place raw field-name literals live; application code resolves names through SchemaRegistry.
"""
import argparse
import json
import logging
import sys
from pathlib import Path

SCRIPT_PATH = Path(__file__).resolve().parent
PROJECT_ROOT_PATH = SCRIPT_PATH.parents[1]
sys.path.insert(0, str(PROJECT_ROOT_PATH))

from agent_core.primitives.lib_bejson_modern_agent_core_bootstrap import core_create_105a, core_serialize  # noqa: E402

VERSION = 10110
SCHEMA_VERSION = "1"
DIGEST_SUFFIX = "row_sha256_digest"

# (entity, kind, prefix, shard_kind, write_owner, [(suffix, type, fk_target, fk_on_delete)])
ENTITY_DEFINITIONS = [
    ("session_registry", "global", "sess", "", "MultiSessionManager", [
        ("working_directory_path", "string", "", ""), ("state_enum", "string", "", ""),
        ("head_turn_uuid", "string", "", ""), ("owner_pid", "integer", "", ""),
        ("owner_start_ticks", "integer", "", ""), ("context_version", "integer", "", ""),
        ("created_at", "string", "", ""), ("updated_at", "string", "", "")]),
    ("shard_index", "global", "shard", "", "shard_writer", [
        ("session_uuid_fk", "string", "session_registry", "restrict"), ("kind_enum", "string", "", ""),
        ("sequence_index", "integer", "", ""), ("relative_path", "string", "", ""),
        ("row_count", "integer", "", ""), ("sha256", "string", "", ""),
        ("previous_sha256", "string", "", ""), ("sealed_flag", "boolean", "", ""),
        ("created_at", "string", "", "")]),
    ("engine_registry", "global", "engine", "", "EngineRegistry", [
        ("subsystem_domain_enum", "string", "", ""), ("identifier", "string", "", ""),
        ("module_class_path", "string", "", ""), ("enabled_flag", "boolean", "", ""),
        ("active_flag", "boolean", "", ""), ("priority_rank", "integer", "", ""),
        ("fallback_identifier", "string", "", ""), ("parameters_json", "string", "", ""),
        ("created_at", "string", "", ""), ("updated_at", "string", "", "")]),
    ("feature_gates", "global", "gate", "", "HierarchicalGateRegistry", [
        ("parent_uuid_fk", "string", "feature_gates", "restrict"), ("path", "string", "", ""),
        ("depth_level", "integer", "", ""), ("tier_type_enum", "string", "", ""),
        ("enabled_flag", "boolean", "", ""), ("active_implementation_id", "string", "", ""),
        ("override_parameters_json", "string", "", ""),
        ("created_at", "string", "", ""), ("updated_at", "string", "", "")]),
    ("credential_reference", "global", "cred", "", "CredentialResolver", [
        ("provider_identifier", "string", "", ""), ("transport_header_name", "string", "", ""),
        ("env_key_name_reference", "string", "", ""), ("mask_hint", "string", "", ""),
        ("active_flag", "boolean", "", ""), ("created_at", "string", "", "")]),
    ("turns_shard", "shard", "turn", "TURNS", "MultiSessionManager", [
        ("parent_uuid", "string", "", ""), ("actor_role_enum", "string", "", ""),
        ("payload_content_text", "string", "", ""), ("payload_blob_sha256", "string", "", ""),
        ("token_count_metric", "integer", "", ""), ("created_at", "string", "", "")]),
    ("audit_shard", "shard", "audit", "AUDIT", "MultiSessionManager", [
        ("turn_uuid", "string", "", ""), ("intent_uuid", "string", "", ""),
        ("phase_enum", "string", "", ""), ("tool_name", "string", "", ""),
        ("surface_enum", "string", "", ""), ("sanitized_arguments_json", "string", "", ""),
        ("risk_level_enum", "string", "", ""), ("confirmation_status_enum", "string", "", ""),
        ("side_effect_class_enum", "string", "", ""), ("exit_code", "integer", "", ""),
        ("duration_ms", "integer", "", ""), ("created_at", "string", "", "")]),
    ("process_shard", "shard", "proc", "PROCESS", "ProcessSupervisor", [
        ("intent_uuid", "string", "", ""), ("pgid", "integer", "", ""),
        ("root_pid", "integer", "", ""), ("root_start_ticks", "integer", "", ""),
        ("command_line_truncated", "string", "", ""), ("lifecycle_state_enum", "string", "", ""),
        ("created_at", "string", "", "")]),
    ("hud_replay", "shard", "event", "HUDREPLAY", "HudReplayLedger", [
        ("ts_utc", "string", "", ""),
        ("seq", "integer", "", ""),
        ("session_uuid", "string", "", ""),
        ("tier_origin", "string", "", ""),
        ("type", "string", "", ""),
        ("agent_state", "string", "", ""),
        ("status_enum", "string", "", ""),
        ("confidence_enum", "string", "", ""),
        ("payload_json", "string", "", ""),
    ]),
]

REGISTRY_COLUMNS = [
    ("entity_name", "string"), ("entity_kind", "string"), ("entity_prefix", "string"),
    ("shard_kind", "string"), ("field_name", "string"), ("field_type", "string"),
    ("fk_target_entity", "string"), ("fk_on_delete", "string"),
    ("primary_key_flag", "boolean"), ("write_owner", "string"),
]


def build_registry_document() -> dict:
    fields = [{"name": column_name, "type": column_type} for column_name, column_type in REGISTRY_COLUMNS]
    values = []
    for entity_name, kind, prefix, shard_kind, write_owner, field_rows in ENTITY_DEFINITIONS:
        for suffix, field_type, fk_target, fk_on_delete in field_rows + [(DIGEST_SUFFIX, "string", "", "")]:
            values.append([entity_name, kind, prefix, shard_kind, f"{prefix}_{suffix}",
                           field_type, fk_target, fk_on_delete, False, write_owner])
    return core_create_105a("SchemaRegistryField", fields, values, Schema_Version=SCHEMA_VERSION)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    argument_parser = argparse.ArgumentParser(description="Generate schema_registry.105a.bejson")
    argument_parser.add_argument("--output", default=str(PROJECT_ROOT_PATH / "config" / "schema_registry.105a.bejson"))
    arguments = argument_parser.parse_args()
    document = build_registry_document()
    Path(arguments.output).write_text(json.dumps(core_serialize(document), indent=2) + "\n", encoding="utf-8")
    logging.info("wrote %s (%d field rows)", arguments.output, len(document["Values"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
