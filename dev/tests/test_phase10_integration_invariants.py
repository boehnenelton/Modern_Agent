# Domains: [global, python, testing]
"""
test_phase10_integration_invariants.py | Drift guards: reserved error range, no legacy lib/AI, vendored libraries match lib/VENDOR_MANIFEST | 10103 | 2026-11-19 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | ea766cf2-99bb-4dab-a23e-1f5faa30cf0a
"""
import hashlib
import json
import os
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
            self.assertTrue(520 <= code <= 599, f"{name}={code}")

    def test_agent_codes_disjoint_from_every_foreign_family_range(self):
        for name, code in agent_errors.agent_error_registry().items():
            for family, (low, high) in FOREIGN_RANGES.items():
                self.assertFalse(low <= code <= high, f"{name}={code} collides with {family} {low}-{high}")

    def test_legacy_pre_rename_ai_library_absent(self):
        self.assertFalse((PROJECT_ROOT_PATH / "lib" / "AI").exists())

    def test_vendored_files_match_manifest(self):
        from lib_bejson_Core_bejson_core import bejson_core_get_field_map, bejson_core_load_file
        from lib_bejson_Core_bejson_validator import validate_bejson

        manifest_document = bejson_core_load_file(str(make_vendor_manifest.MANIFEST_PATH))
        self.assertIsNotNone(manifest_document, "VENDOR_MANIFEST.105a.bejson missing or unreadable")
        self.assertEqual(manifest_document.get("Format_Version"), "105a")
        validation_result = validate_bejson(manifest_document)
        self.assertTrue(validation_result.valid, f"VENDOR_MANIFEST.105a.bejson invalid: {validation_result.errors}")

        manifest_field_map = bejson_core_get_field_map(manifest_document)
        path_col_index = manifest_field_map["relative_path"]
        sha_col_index = manifest_field_map["sha256"]
        expected_hashes = {
            manifest_record_row[path_col_index]: manifest_record_row[sha_col_index]
            for manifest_record_row in manifest_document["Values"]
        }
        actual_hashes = {
            vendored_rel_path: vendored_sha256
            for vendored_rel_path, vendored_sha256 in make_vendor_manifest.collect_vendored_hashes()
        }
        self.assertEqual(
            sorted(expected_hashes),
            sorted(actual_hashes),
            "vendored file set drifted; re-vendor from libraries_105 and rerun make_vendor_manifest.py",
        )
        for relative_path, expected_digest in expected_hashes.items():
            self.assertEqual(
                actual_hashes[relative_path],
                expected_digest,
                f"{relative_path} drifted from the recorded libraries_105 copy",
            )

    def test_core_is_not_redefined_by_agent(self):
        self.assertFalse(any(name.startswith("E_") and not name.startswith("E_AGENT_") and isinstance(value, int)
                             for name, value in vars(agent_errors).items()))


    def test_all_project_bejson_schemas_are_105_except_tracker(self):
        from lib_bejson_Core_bejson_validator import bejson_validator_validate_file

        tracker_path = (PROJECT_ROOT_PATH / "bejson_project.json").resolve()
        checked = 0
        for candidate in sorted(PROJECT_ROOT_PATH.rglob("*")):
            if not candidate.is_file() or candidate.suffix not in (".bejson", ".json"):
                continue
            if ".pytest_cache" in candidate.parts or ".git" in candidate.parts or candidate.resolve() == tracker_path:
                continue
            raw = json.loads(candidate.read_text(encoding="utf-8"))
            if not isinstance(raw, dict) or raw.get("Format") != "BEJSON":
                continue
            bejson_validator_validate_file(str(candidate))
            self.assertIn(raw.get("Format_Version"), ("105", "105a", "105SF"), f"non-105 schema: {candidate}")
            checked += 1
        self.assertGreaterEqual(checked, 10)
        tracker_doc = json.loads(tracker_path.read_text(encoding="utf-8"))
        self.assertEqual(tracker_doc.get("Format_Version"), "104a")


    def test_modular_config_rejects_legacy_104a_config_and_overlay(self):
        import tempfile
        from agent_core.primitives.lib_bejson_modern_agent_config import ModularConfig

        with tempfile.TemporaryDirectory() as td:
            legacy_cfg = Path(td) / "legacy_config.json"
            legacy_cfg.write_text(json.dumps({
                "Format": "BEJSON",
                "Format_Version": "104a",
                "Format_Creator": "Elton Boehnen",
                "Records_Type": ["ScriptConfig"],
                "Fields": [
                    {"name": "setting_name", "type": "string"},
                    {"name": "setting_value", "type": "any"},
                ],
                "Values": [["local_lib_directory", "lib/"]],
            }), encoding="utf-8")
            with self.assertRaises(agent_errors.AgentError) as ctx:
                ModularConfig.from_file(legacy_cfg)
            self.assertEqual(ctx.exception.code, agent_errors.EXIT_SCHEMA_VALIDATION_FAILURE)

            cfg = ModularConfig.from_file()
            with self.assertRaises(agent_errors.AgentError) as ctx2:
                cfg.with_overlay_file(legacy_cfg)
            self.assertEqual(ctx2.exception.code, agent_errors.EXIT_SCHEMA_VALIDATION_FAILURE)

    def test_config_typed_105a_codec_roundtrip(self):
        from agent_core.primitives.lib_bejson_modern_agent_config import (
            decode_setting_value, encode_setting_value,
        )

        samples = ["hello", 42, 3.5, True, False, ["a", "b"], {"k": 1}]
        for item in samples:
            vtype, encoded = encode_setting_value(item)
            self.assertIsInstance(encoded, str)
            decoded = decode_setting_value(encoded, vtype)
            self.assertEqual(decoded, item)
            self.assertIs(type(decoded), type(item))
        with self.assertRaises(ValueError):
            decode_setting_value("maybe", "boolean")
        with self.assertRaises(ValueError):
            decode_setting_value("123", "unknown_type")

    def test_schema_registry_105a_contains_hud_replay_and_validates(self):
        from agent_core.primitives.lib_bejson_modern_agent_schema_registry import (
            DEFAULT_REGISTRY_PATH, SchemaRegistry,
        )

        self.assertEqual(DEFAULT_REGISTRY_PATH.name, "schema_registry.105a.bejson")
        self.assertTrue(DEFAULT_REGISTRY_PATH.is_file())
        self.assertFalse((PROJECT_ROOT_PATH / "config" / "schema_registry.104a.bejson").exists())
        raw = json.loads(DEFAULT_REGISTRY_PATH.read_text(encoding="utf-8"))
        self.assertEqual(raw.get("Format_Version"), "105a")
        self.assertEqual(len(raw.get("Values", [])), 85)
        reg = SchemaRegistry()
        self.assertIn("hud_replay", reg.entity_names())
        self.assertEqual(reg.column("hud_replay", "seq"), "event_seq")

    def test_version_sync_v10110_pkg158(self):
        from agent_core import lib_bejson_modern_agent_constants as constants

        self.assertEqual(constants.PROJECT_VERSION, "10110")
        tracker = json.loads((PROJECT_ROOT_PATH / "bejson_project.json").read_text(encoding="utf-8"))
        self.assertEqual(tracker.get("Project_Version"), "10110")
        self.assertEqual(int(tracker.get("Package_Version")), 158)
        self.assertEqual(tracker.get("Project_GUID"), "GUID_PLACEHOLDER")
        row = tracker["Values"][0]
        fmap = {f["name"]: i for i, f in enumerate(tracker["Fields"])}
        self.assertEqual(row[fmap["Project_Version"]], "10110")
        self.assertEqual(int(row[fmap["Package_Version"]]), 158)
        self.assertEqual(row[fmap["Project_GUID"]], "GUID_PLACEHOLDER")
        self.assertEqual(row[fmap["Archive_Filename"]], "Modern_Agent_Design-V10110-PKG158.zip")


    def test_hostile_audit_migrate_taxonomy_and_strict_bejson_tools(self):
        import tempfile
        import migrate_engine_taxonomy
        from lib_bejson_Core_bejson_validator import bejson_validator_validate_file
        from agent_core.action.lib_bejson_modern_agent_bejson_tools import (
            add_bejson_field, append_bejson_row, delete_bejson_row, set_bejson_cell_value,
        )

        # 1. Old 104a schema registry engine must not exist; 105a engine must exist
        self.assertFalse((PROJECT_ROOT_PATH / "agent_core/engines/storage/lib_bejson_modern_agent_engine_storage_registry_104a.py").exists())
        self.assertTrue((PROJECT_ROOT_PATH / "agent_core/engines/storage/lib_bejson_modern_agent_engine_storage_registry_105a.py").is_file())

        # 2. migrate_engine_taxonomy --dry-run succeeds and its builders emit strict 105a
        self.assertEqual(migrate_engine_taxonomy.main(["--dry-run"]), 0)
        with tempfile.TemporaryDirectory() as td:
            cat_p = Path(td) / "cat.105a.bejson"
            prof_p = Path(td) / "prof.105a.bejson"
            cat_p.write_text(json.dumps(migrate_engine_taxonomy.build_engine_catalog(), indent=2), encoding="utf-8")
            prof_p.write_text(json.dumps(migrate_engine_taxonomy.build_baseline_profile(), indent=2), encoding="utf-8")
            bejson_validator_validate_file(str(cat_p))
            bejson_validator_validate_file(str(prof_p))

            # 3. bejson_tools mutators reject legacy 104a fail-closed
            leg = Path(td) / "legacy.104a.bejson"
            leg.write_text(json.dumps({
                "Format": "BEJSON", "Format_Version": "104a", "Format_Creator": "Elton Boehnen",
                "Records_Type": ["Legacy"], "Fields": [{"name": "k", "type": "string"}], "Values": [["v"]],
            }), encoding="utf-8")
            ok_af, msg_af = add_bejson_field(leg, "k2", "string")
            ok_ar, msg_ar = append_bejson_row(leg, ["v2"])
            ok_sv, msg_sv = set_bejson_cell_value(leg, 0, "k", "v3")
            ok_dr, msg_dr = delete_bejson_row(leg, 0)
            for ok, msg in ((ok_af, msg_af), (ok_ar, msg_ar), (ok_sv, msg_sv), (ok_dr, msg_dr)):
                self.assertFalse(ok)
                self.assertIn("105", msg)


    def test_pkg135_architecture_cohesion_and_taxonomy_invariants(self):
        from agent_core.action.lib_bejson_modern_agent_tool_executor import (
            BUILTIN_TOOL_DECLARATIONS, TOOL_HANDLERS,
        )

        # 1. DefaultToolExecutor decomposition & 34-tool parity
        exec_path = PROJECT_ROOT_PATH / "agent_core/action/lib_bejson_modern_agent_tool_executor.py"
        self.assertLess(len(exec_path.read_text(encoding="utf-8").splitlines()), 154)
        self.assertEqual(len(BUILTIN_TOOL_DECLARATIONS), 34)
        self.assertEqual(len(TOOL_HANDLERS), 34)
        self.assertEqual(set(TOOL_HANDLERS.keys()), {d.tool_name for d in BUILTIN_TOOL_DECLARATIONS})

        # 2. Zero duplicate _utc_now() definitions in agent_core/
        for py in (PROJECT_ROOT_PATH / "agent_core").rglob("*.py"):
            self.assertNotIn("def _utc_now(", py.read_text(encoding="utf-8"), f"Duplicate _utc_now in {py}")

        # 3. Zero legacy *_components.py shims or stray modules at agent_core/engines/ root
        engines_root = PROJECT_ROOT_PATH / "agent_core/engines"
        root_pys = [p.name for p in engines_root.glob("*.py")]
        self.assertEqual(root_pys, ["__init__.py"])
        self.assertTrue((PROJECT_ROOT_PATH / "agent_core/provider/lib_bejson_modern_agent_ai_core_transport.py").is_file())

        # 4. 100% engine/slot filename prefix symmetry across all 7 tiers
        tier_prefixes = {
            "storage": "lib_bejson_modern_agent_engine_storage_",
            "process": "lib_bejson_modern_agent_engine_process_",
            "session": "lib_bejson_modern_agent_engine_session_",
            "provider": "lib_bejson_modern_agent_engine_provider_",
            "action": "lib_bejson_modern_agent_engine_action_",
            "event_loop": "lib_bejson_modern_agent_engine_event_loop_",
            "hud": "lib_bejson_modern_agent_engine_hud_",
            "hud/slots": "lib_bejson_modern_agent_engine_hud_slot_",
            "hud/wrappers": "lib_bejson_modern_agent_engine_hud_wrap_",
        }
        for rel_dir, expected_prefix in tier_prefixes.items():
            for py in sorted((engines_root / rel_dir).glob("*.py")):
                if py.name == "__init__.py":
                    continue
                self.assertTrue(
                    py.name.startswith(expected_prefix),
                    f"Naming drift in {rel_dir}: {py.name} does not start with {expected_prefix}",
                )

        # 5. Active HUD slot badges synced (only slot.subagents remains STGD)
        hud_slots = json.loads((PROJECT_ROOT_PATH / "config/hud_slots.105a.bejson").read_text(encoding="utf-8"))
        sfmap = {f["name"]: i + 1 for i, f in enumerate(hud_slots["Fields"])}
        badges = {r[sfmap["slot_id"]]: r[sfmap["placeholder_badge"]] for r in hud_slots["Values"]}
        self.assertEqual(badges["slot.context_bubble"], "ACTV")
        self.assertEqual(badges["slot.job_runner"], "ACTV")
        self.assertEqual(badges["slot.mfdb_logs"], "ACTV")
        self.assertEqual(badges["slot.subagents"], "STGD")

        # 6. Root & dev/ hygiene
        root_entries = set(os.listdir(PROJECT_ROOT_PATH))
        self.assertIn("AGENTS.md", root_entries)
        self.assertNotIn("agents.md", root_entries)
        self.assertTrue((PROJECT_ROOT_PATH / "docs/FEATURE_MAP.md").is_file())
        self.assertTrue((PROJECT_ROOT_PATH / "dev/tools/test_live_multiturn.py").is_file())
        self.assertFalse((PROJECT_ROOT_PATH / "dev/checklist-20261118-041157.md").exists())
        self.assertFalse((PROJECT_ROOT_PATH / "dev/checklist-20261119-085800.md").exists())


if __name__ == "__main__":
    unittest.main()
