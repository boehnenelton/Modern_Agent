# Domains: [global, python, testing]
"""
test_db_mfdb_105_integrity.py | Verifies Modern Agent db/105a.mfdb.bejson strict_fk=True integrity, AST tool_loop_enabled=False enforcement, 12-slot Context Bubble rank hygiene, and vendored AI_Core Rev 3 router/error alignment | 10108 | 2026-11-29 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | 9f3c7e1a-4b2d-4c8f-a1e6-3d7b9c2f5a18
"""
from __future__ import annotations

import ast
import sys
import tempfile
import unittest
from pathlib import Path

from agent_core.primitives.lib_bejson_modern_agent_core_bootstrap import PROJECT_ROOT_PATH
from agent_core.provider.lib_bejson_modern_agent_context_bubble import (
    CORE_NECESSITY_ALLOTMENT_NAME,
    setup_modern_agent_context_bubble,
)


class DbMfdb105AndEcosystemAlignmentTests(unittest.TestCase):
    def test_db_mfdb_manifest_validates_strict_fk(self) -> None:
        core_dir = PROJECT_ROOT_PATH / "lib" / "Core"
        if str(core_dir) not in sys.path:
            sys.path.insert(0, str(core_dir))
        import lib_bejson_Core_mfdb_validator as mfdb_validator

        manifest_path = PROJECT_ROOT_PATH / "db" / "105a.mfdb.bejson"
        self.assertTrue(manifest_path.is_file(), f"Missing MFDB manifest: {manifest_path}")
        result = mfdb_validator.validate_mfdb_database(str(manifest_path), strict_fk=True)
        self.assertTrue(result.valid, f"MFDB strict_fk validation failed: {result.errors}")
        self.assertEqual(result.errors, [])

    def test_ast_all_dispatcher_calls_enforce_tool_loop_disabled(self) -> None:
        agent_core_dir = PROJECT_ROOT_PATH / "agent_core"
        dispatch_calls_checked = 0
        for py_file in sorted(agent_core_dir.rglob("*.py")):
            tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                if isinstance(node.func, ast.Attribute) and node.func.attr in ("dispatch", "dispatch_async"):
                    # Only inspect calls targeting an AI_Core dispatcher attribute/variable
                    target_src = ast.unparse(node.func.value)
                    if "dispatcher" not in target_src.lower():
                        continue
                    dispatch_calls_checked += 1
                    kw_map = {kw.arg: kw.value for kw in node.keywords if kw.arg is not None}
                    self.assertIn(
                        "tool_loop_enabled",
                        kw_map,
                        f"{py_file}:{node.lineno} calls {target_src}.{node.func.attr}() without explicit tool_loop_enabled=False",
                    )
                    val_node = kw_map["tool_loop_enabled"]
                    self.assertIsInstance(
                        val_node,
                        ast.Constant,
                        f"{py_file}:{node.lineno} tool_loop_enabled must be literal False",
                    )
                    self.assertIs(
                        val_node.value,
                        False,
                        f"{py_file}:{node.lineno} must enforce tool_loop_enabled=False",
                    )
        self.assertGreaterEqual(dispatch_calls_checked, 1, "Expected at least one AI_Core dispatcher call in agent_core/")

    def test_vendored_ai_core_rev3_router_and_error_codes(self) -> None:
        ai_core_dir = PROJECT_ROOT_PATH / "lib" / "AI_Core"
        if str(ai_core_dir) not in sys.path:
            sys.path.insert(0, str(ai_core_dir))
        import lib_bejson_AI_Core_context_bubble as bubble_mod
        import lib_bejson_AI_Core_errors as err_mod
        import lib_bejson_AI_Core_router as router_mod

        self.assertEqual(bubble_mod.BUBBLE_MAX_ALLOTMENTS, 12)
        self.assertEqual(err_mod.ERR_AI_ENGINE_SWITCH_FAILED, 245)
        self.assertEqual(err_mod.ERR_AI_NO_HEALTHY_ENGINE, 249)
        self.assertTrue(hasattr(router_mod, "AICoreRouter"))

    def test_context_bubble_has_no_rank1_collision(self) -> None:
        with tempfile.TemporaryDirectory() as temp_root:
            root = Path(temp_root)
            setup_modern_agent_context_bubble(
                context_dir=root / "context",
                config_dir=root / "config",
                profiles_dir=root / "profiles",
            )
            import lib_bejson_AI_Core_context_bubble as bubble_mod

            ranks = {}
            for name in bubble_mod.ai_bubble_registered_names():
                reg = bubble_mod._registry.get(name)
                if reg is not None:
                    ranks[name] = reg.rank
            self.assertIn("persistent_policy", ranks)
            self.assertIn(CORE_NECESSITY_ALLOTMENT_NAME, ranks)
            self.assertEqual(ranks["persistent_policy"], 1)
            self.assertNotEqual(ranks[CORE_NECESSITY_ALLOTMENT_NAME], ranks["persistent_policy"])
            self.assertGreaterEqual(ranks[CORE_NECESSITY_ALLOTMENT_NAME], 1)


if __name__ == "__main__":
    unittest.main()
