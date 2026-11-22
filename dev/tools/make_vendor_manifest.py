"""
make_vendor_manifest.py | Writes lib/VENDOR_MANIFEST.104a.bejson (SHA-256 of every vendored library file) so drift from libraries_105 is detectable | 10103 | 2026-11-19 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | 3e6ea783-bc66-400c-853b-d2570297055e
"""
import hashlib
import json
import logging
import sys
from pathlib import Path

PROJECT_ROOT_PATH = Path(__file__).resolve().parents[2]
LIB_PATH = PROJECT_ROOT_PATH / "lib"
MANIFEST_PATH = LIB_PATH / "VENDOR_MANIFEST.104a.bejson"
VERSION = 10103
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
        "Format": "BEJSON", "Format_Version": "104a", "Format_Creator": "Elton Boehnen",
        "Records_Type": ["VendoredFile"],
        "Source": "libraries_105 (BEJSON/ ledger version recorded in bejson_project.json BEJSON_Lib_Version)",
        "Fields": [{"name": "relative_path", "type": "string"}, {"name": "sha256", "type": "string"}],
        "Values": collect_vendored_hashes(),
    }
    MANIFEST_PATH.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
    LOGGER.info("wrote %s (%d files)", MANIFEST_PATH, len(document["Values"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
