# Domains: [global, python, data_bejson, libraries_105]
"""
entity_documents.py | Build, append to, and verify Format 105 entity documents via Core public API | 10102 | 2026-11-10 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
"""
from agent_core.lib_bejson_modern_agent_errors import E_AGENT_ROW_DIGEST_MISMATCH, AgentError
from agent_core.primitives.lib_bejson_modern_agent_core_bootstrap import (
    BEJSONCoreError, core_add_record_105, core_define_field, core_get_field_map,
    core_verify_105_integrity,
)
from agent_core.primitives.lib_bejson_modern_agent_row_digest import (
    compute_row_digest, digest_field_name, row_values_excluding_digest,
)
from agent_core.primitives.lib_bejson_modern_agent_sanitizer import sanitize_row
from agent_core.primitives.lib_bejson_modern_agent_schema_registry import SchemaRegistry
import lib_bejson_Core_bejson_errors as core_errors

VERSION = 10102
GLOBAL_FORMAT_VERSION = "105"
SHARD_FORMAT_VERSION = "105a"


def build_entity_document(registry: SchemaRegistry, entity_name: str, **custom_headers) -> dict:
    """Empty entity document; fields are added only through Core define_field."""
    is_shard = registry.entity_kind(entity_name) == "shard"
    document = {
        "Format": "BEJSON",
        "Format_Version": SHARD_FORMAT_VERSION if is_shard else GLOBAL_FORMAT_VERSION,
        "Format_Creator": "Elton Boehnen",
        "Records_Type": [entity_name],
    }
    if is_shard:
        document.update(custom_headers)
    document["Fields"] = []
    document["Values"] = []
    for field_entry in registry.fields(entity_name):
        core_define_field(
            document, field_entry["name"], field_entry["type"],
            fk_target_entity=field_entry["fk_target_entity"], fk_on_delete=field_entry["fk_on_delete"],
        )
    return document


def append_row(document: dict, values_without_uuid_and_digest: list) -> str:
    """Append a row; returns the record_uuid. The digest cell is filled after Core mints the uuid."""
    sanitized_values = sanitize_row(list(values_without_uuid_and_digest)) + [""]
    record_uuid = core_add_record_105(document, sanitized_values)
    appended_row = document["Values"][-1]
    digest_row_index = core_get_field_map(document)[digest_field_name(document)]
    appended_row[digest_row_index] = compute_row_digest(
        record_uuid, row_values_excluding_digest(document, appended_row)
    )
    return record_uuid


def refresh_row_digest(document: dict, row: list) -> None:
    """Recompute a row's digest after an in-place cell update (global tables only)."""
    digest_row_index = core_get_field_map(document)[digest_field_name(document)]
    row[digest_row_index] = compute_row_digest(row[0], row_values_excluding_digest(document, row))


def verify_document(document: dict) -> None:
    """Core integrity check, then agent-layer digest check."""
    report = core_verify_105_integrity(document)
    if not report["ok"]:
        failure_code = (
            core_errors.E_INVALID_FIELDS
            if any("field" in str(error_text).lower() for error_text in report["errors"])
            else core_errors.E_INVALID_VALUES
        )
        raise BEJSONCoreError(f"integrity failure: {report['errors']}", code=failure_code)
    digest_row_index = core_get_field_map(document)[digest_field_name(document)]
    for row in document["Values"]:
        expected_digest = compute_row_digest(row[0], row_values_excluding_digest(document, row))
        if row[digest_row_index] != expected_digest:
            raise AgentError(f"row digest mismatch for {row[0]}", E_AGENT_ROW_DIGEST_MISMATCH)
