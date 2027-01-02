# Domains: [global, python, bejson105, libraries_105]
"""
core_bootstrap.py | Locates the vendored libraries_105 Core (Release 320) relative to this file and exposes its strict BEJSON 105 & MFDB v1.40 public API | 10110 | 2026-12-21 | Elton Boehnen - boehnenelton2024@gmail.com - boehnenelton2024.pages.dev - github.com/boehnenelton | 636c01f2-a1fd-45e4-a8ea-8c69d53ffd17
"""
import sys
from datetime import datetime, timezone
from pathlib import Path

VERSION = 10110

PROJECT_ROOT_PATH = Path(__file__).resolve().parents[2]
VENDORED_CORE_DIRECTORY_PATH = PROJECT_ROOT_PATH / "lib" / "Core"

if not VENDORED_CORE_DIRECTORY_PATH.is_dir():
    raise ImportError(f"Vendored Core not found: {VENDORED_CORE_DIRECTORY_PATH}")
if str(VENDORED_CORE_DIRECTORY_PATH) not in sys.path:
    sys.path.insert(0, str(VENDORED_CORE_DIRECTORY_PATH))

VENDORED_AI_CORE_DIRECTORY_PATH = PROJECT_ROOT_PATH / "lib" / "AI_Core"
if VENDORED_AI_CORE_DIRECTORY_PATH.is_dir() and str(VENDORED_AI_CORE_DIRECTORY_PATH) not in sys.path:
    sys.path.insert(0, str(VENDORED_AI_CORE_DIRECTORY_PATH))

import lib_bejson_Core_bejson_core as core_module  # noqa: E402
import lib_bejson_Core_bejson_path_guard as core_path_guard_module  # noqa: E402
import lib_bejson_Core_bejson_validator as core_validator_module  # noqa: E402
import lib_bejson_Core_mfdb_core as mfdb_core_module  # noqa: E402
import lib_bejson_Core_mfdb_validator as mfdb_validator_module  # noqa: E402
import lib_bejson_AI_Core_local_guard as local_guard_module  # noqa: E402

BEJSONCoreError = core_module.BEJSONCoreError
ResilientPIDLock = core_module.ResilientPIDLock
core_get_field_map = core_module.bejson_core_get_field_map
core_define_field = core_module.bejson_core_define_field
core_add_record_105 = core_module.bejson_core_add_record_105
core_verify_105_integrity = core_module.bejson_core_verify_105_integrity
core_serialize = core_module.bejson_core_serialize
core_load_file = core_module.bejson_core_load_file
core_create_105 = core_module.bejson_core_create_105
core_create_105a = core_module.bejson_core_create_105a
core_atomic_write = core_module.bejson_core_atomic_write
core_validate = core_validator_module.validate_bejson
core_validate_file = core_validator_module.bejson_validator_validate_file

mfdb_core_create_database = mfdb_core_module.mfdb_core_create_database
mfdb_core_create_entity_file = mfdb_core_module.mfdb_core_create_entity_file
mfdb_core_enable_ref_integrity = mfdb_core_module.mfdb_core_enable_ref_integrity
mfdb_core_add_entity_record_105 = mfdb_core_module.mfdb_core_add_entity_record_105
mfdb_core_update_entity_record_105 = mfdb_core_module.mfdb_core_update_entity_record_105
mfdb_core_query_entity = mfdb_core_module.mfdb_core_query_entity
mfdb_core_load_manifest = mfdb_core_module.mfdb_core_load_manifest
mfdb_core_load_entity = mfdb_core_module.mfdb_core_load_entity
mfdb_core_deep_verify = mfdb_core_module.mfdb_core_deep_verify
mfdb_core_self_heal = mfdb_core_module.mfdb_core_self_heal
validate_mfdb_database = mfdb_validator_module.validate_mfdb_database

bejson_safe_join = core_path_guard_module.bejson_safe_join
bejson_mfdb_escapes_root = core_path_guard_module._bejson_mfdb_escapes_root

LocalGuardError = local_guard_module.LocalGuardError
local_guard_redact_secrets = local_guard_module.redact_secrets
local_guard_install_flask_guard = local_guard_module.install_flask_guard
local_guard_is_public_address = local_guard_module.is_public_address
local_guard_build_guarded_opener = local_guard_module._build_guarded_opener
local_guard_validate_fetch_url = local_guard_module.validate_fetch_url


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
