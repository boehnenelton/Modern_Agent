"""
test_phase10_integration_invariants.py | Drift guards: reserved error range, no legacy lib/AI, vendored libraries match lib/VENDOR_MANIFEST | 10103 | 2026-11-19 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | a8969ce2-68db-45d7-8cf8-f3c518fae2bc
"""
import hashlib
import json
import sys
import unittest
from pathlib import Path

PROJECT_ROOT_PATH = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT_PATH))
sys.path.insert(0, str(PROJECT_ROOT_PATH / "dev" / "tools"))

from agent_core import lib_bejson_modern_agent_errors as agent_errors  # noqa: E402
import make_vendor_manifest  # noqa: E402

# Ranges owned by other libraries_105 families (libraries_105 AGENTS.MD section 6.9).
FOREIGN_RANGES = {"Core": (1, 99), "Nesting": (130, 159), "Extension": (160, 189), "AI": (200, 249),
                  "Standards": (250, 269), "Cognition": (270, 289), "BEHTML": (300, 359), "Terminal_Menus": (360, 389),
                  "Job": (390, 419), "Diagrams": (420, 449), "Bookmaker": (450, 479), "Lists": (480, 499),
                  "Graphics": (500, 519)}


class IntegrationInvariantTests(unittest.TestCase):
    def test_agent_codes_inside_reserved_agent_core_range(self):
        for name, code in agent_errors.agent_error_registry().items():
            self.assertTrue(520 <= code <= 579, f"{name}={code}")

    def test_agent_codes_disjoint_from_every_foreign_family_range(self):
        for name, code in agent_errors.agent_error_registry().items():
            for family, (low, high) in FOREIGN_RANGES.items():
                self.assertFalse(low <= code <= high, f"{name}={code} collides with {family} {low}-{high}")

    def test_legacy_pre_rename_ai_library_absent(self):
        self.assertFalse((PROJECT_ROOT_PATH / "lib" / "AI").exists())

    def test_vendored_files_match_manifest(self):
        manifest = json.loads(make_vendor_manifest.MANIFEST_PATH.read_text(encoding="utf-8"))
        expected = {row[0]: row[1] for row in manifest["Values"]}
        actual = {row[0]: row[1] for row in make_vendor_manifest.collect_vendored_hashes()}
        self.assertEqual(sorted(expected), sorted(actual), "vendored file set drifted; re-vendor from libraries_105 and rerun make_vendor_manifest.py")
        for relative_path, digest in expected.items():
            self.assertEqual(actual[relative_path], digest, f"{relative_path} drifted from the recorded libraries_105 copy")

    def test_core_is_not_redefined_by_agent(self):
        self.assertFalse(any(name.startswith("E_") and not name.startswith("E_AGENT_") and isinstance(value, int)
                             for name, value in vars(agent_errors).items()))


if __name__ == "__main__":
    unittest.main()
