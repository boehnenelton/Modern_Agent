# Domains: [global, python, data_bejson, libraries_105]
"""
make_vendor_manifest.py | Writes lib/VENDOR_MANIFEST.105a.bejson (SHA-256 of every vendored library file) so drift from libraries_105 is detectable | 10104 | 2026-11-19 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | 3e6ea783-bc66-400c-853b-d2570297055e
"""
import hashlib
import logging
import sys
from pathlib import Path

PROJECT_ROOT_PATH = Path(__file__).resolve().parents[2]
LIB_PATH = PROJECT_ROOT_PATH / "lib"
CORE_LIB_PATH = LIB_PATH / "Core"
if str(CORE_LIB_PATH) not in sys.path:
    sys.path.insert(0, str(CORE_LIB_PATH))

from lib_bejson_Core_bejson_core import (  # noqa: E402
    bejson_core_add_record_105,
    bejson_core_atomic_write,
    bejson_core_define_field,
)
from lib_bejson_Core_bejson_validator import validate_bejson  # noqa: E402

MANIFEST_PATH = LIB_PATH / "VENDOR_MANIFEST.105a.bejson"
VERSION = 10110
LOGGER = logging.getLogger("modern_agent.vendor_manifest")
VENDORED_FAMILIES = ("Core", "AI_Core", "AI_Extensions", "Job")
SKIP_PARTS = {"__pycache__", "tests", "cli"}


def collect_vendored_hashes() -> list:
    rows = []
    for family_name in VENDORED_FAMILIES:
        for file_path in sorted((LIB_PATH / family_name).rglob("*")):
            if not file_path.is_file() or SKIP_PARTS & set(file_path.relative_to(LIB_PATH).parts) or file_path.suffix == ".pyc":
                continue
            rows.append([file_path.relative_to(LIB_PATH).as_posix(), hashlib.sha256(file_path.read_bytes()).hexdigest()])
    return rows


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    document = {
        "Format": "BEJSON",
        "Format_Version": "105a",
        "Format_Creator": "Elton Boehnen",
        "Records_Type": ["VendoredFile"],
        "Source": "libraries_105 V5.9.25 PKG167 (Release 320)",
        "Fields": [],
        "Values": [],
    }
    bejson_core_define_field(document, "relative_path", "string")
    bejson_core_define_field(document, "sha256", "string")
    for relative_path_val, digest_val in collect_vendored_hashes():
        bejson_core_add_record_105(document, [relative_path_val, digest_val])

    validation_result = validate_bejson(document)
    if not validation_result.valid:
        raise ValueError(f"VENDOR_MANIFEST.105a.bejson failed validation: {validation_result.errors}")

    bejson_core_atomic_write(str(MANIFEST_PATH), document)
    LOGGER.info("wrote %s (%d files)", MANIFEST_PATH, len(document["Values"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
