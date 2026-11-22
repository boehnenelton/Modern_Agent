"""
core_bootstrap.py | Locates the vendored libraries_105 Core relative to this file and exposes its public API | 10102 | 2026-11-10 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
"""
import sys
from pathlib import Path

VERSION = 10102

PROJECT_ROOT_PATH = Path(__file__).resolve().parents[2]
VENDORED_CORE_DIRECTORY_PATH = PROJECT_ROOT_PATH / "lib" / "Core"

if not VENDORED_CORE_DIRECTORY_PATH.is_dir():
    raise ImportError(f"Vendored Core not found: {VENDORED_CORE_DIRECTORY_PATH}")
if str(VENDORED_CORE_DIRECTORY_PATH) not in sys.path:
    sys.path.insert(0, str(VENDORED_CORE_DIRECTORY_PATH))


import lib_bejson_Core_bejson_core as core_module  # noqa: E402
import lib_bejson_Core_bejson_errors as core_errors_module  # noqa: E402

BEJSONCoreError = core_module.BEJSONCoreError
ResilientPIDLock = core_module.ResilientPIDLock
core_get_field_map = core_module.bejson_core_get_field_map
core_define_field = core_module.bejson_core_define_field
core_add_record_105 = core_module.bejson_core_add_record_105
core_verify_105_integrity = core_module.bejson_core_verify_105_integrity
core_serialize = core_module.bejson_core_serialize
core_load_file = core_module.bejson_core_load_file
core_create_104a = core_module.bejson_core_create_104a
