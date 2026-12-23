# Domains: [global, python, testing]
"""
test_pkg149_cohesion_audit.py | Verification suite for PKG149 cohesion audit remediations: zero cross-object private attribute leaks in switcher/run_agent/slash_commands, decomposed _execute_turn_lifecycle with unified dangling-intent teardown, and O(1) slash action dispatch table | 10110 | 2026-12-21 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | 9e4c1b7a-2d3f-4a8e-91c6-5f8b3d2e1a40
"""
from __future__ import annotations

import ast
import unittest
from pathlib import Path

from agent_core.hud import lib_bejson_modern_agent_slash_commands as slash_mod
from agent_core.primitives.lib_bejson_modern_agent_config import ModularConfig
from agent_core.registry.lib_bejson_modern_agent_component_router import ComponentRouter

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _count_cross_object_private_leaks(file_path: Path) -> list[str]:
    tree = ast.parse(file_path.read_text(encoding="utf-8"), filename=str(file_path))
    leaks: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr.startswith("_") and not node.attr.startswith("__"):
            if isinstance(node.value, ast.Name) and node.value.id not in ("self", "cls"):
                leaks.append(f"L{node.lineno}:{node.value.id}.{node.attr}")
            elif isinstance(node.value, ast.Attribute) and node.value.attr not in ("__class__",):
                leaks.append(f"L{node.lineno}:...{node.value.attr}.{node.attr}")
    return leaks


class Pkg149CohesionAuditTests(unittest.TestCase):
    def test_01_zero_encapsulation_leaks_in_switcher_cli_and_slash(self) -> None:
        checked = [
            PROJECT_ROOT / "agent_core/registry/lib_bejson_modern_agent_engine_switcher.py",
            PROJECT_ROOT / "run_agent.py",
            PROJECT_ROOT / "agent_core/hud/lib_bejson_modern_agent_slash_commands.py",
        ]
        for target in checked:
            leaks = _count_cross_object_private_leaks(target)
            self.assertEqual(leaks, [], f"Encapsulation leaks remain in {target.name}: {leaks}")

    def test_02_public_config_and_router_contracts(self) -> None:
        cfg = ModularConfig({"a": 1})
        cfg.set_setting("component.storage.kv.implementation", "agent_core.Fake")
        items_dict = dict(cfg.items())
        self.assertEqual(items_dict["component.storage.kv.implementation"], "agent_core.Fake")
        with self.assertRaises(ValueError):
            cfg.set_setting("   ", "bad")

        router = ComponentRouter(cfg)
        self.assertIsNone(router.get_cached_instance("storage", "kv"))
        sentinel = object()
        router.commit_swapped_instance("storage", "kv", "agent_core.Swapped", sentinel)
        self.assertIs(router.get_cached_instance("storage", "kv"), sentinel)
        self.assertEqual(cfg.get("component.storage.kv.implementation"), "agent_core.Swapped")

    def test_03_event_loop_turn_lifecycle_decomposed_and_bounded(self) -> None:
        el_path = PROJECT_ROOT / "agent_core/event_loop/lib_bejson_modern_agent_event_loop.py"
        tree = ast.parse(el_path.read_text(encoding="utf-8"))
        methods = {}
        for node in tree.body:
            if isinstance(node, ast.ClassDef) and node.name == "MultiSessionOrchestrator":
                for item in node.body:
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        methods[item.name] = (item.end_lineno or item.lineno) - item.lineno + 1
        for expected_helper in (
            "get_session_messages",
            "_apply_pre_call_compaction",
            "_commit_final_model_response",
            "_execute_single_tool_call",
            "_close_dangling_intent",
        ):
            self.assertIn(expected_helper, methods)
        self.assertLessEqual(
            methods["_execute_turn_lifecycle"],
            110,
            f"_execute_turn_lifecycle regressed in size: {methods['_execute_turn_lifecycle']} LOC",
        )

    def test_04_slash_commands_o1_dispatch_table_and_bounded_dispatcher(self) -> None:
        self.assertGreaterEqual(len(slash_mod.SLASH_ACTION_HANDLERS), 19)
        for cmd in (
            "help", "status", "cd", "model", "engine", "dryrun", "gate",
            "diff", "backups", "checkpoint", "export", "compact", "grep",
            "checkpoints", "validate", "syntax", "tools", "rollback", "checklist",
        ):
            self.assertIn(cmd, slash_mod.SLASH_ACTION_HANDLERS)

        sc_path = PROJECT_ROOT / "agent_core/hud/lib_bejson_modern_agent_slash_commands.py"
        tree = ast.parse(sc_path.read_text(encoding="utf-8"))
        exec_len = None
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and node.name == "execute_operator_slash_action":
                exec_len = (node.end_lineno or node.lineno) - node.lineno + 1
        self.assertIsNotNone(exec_len)
        self.assertLessEqual(exec_len, 35, f"execute_operator_slash_action regressed: {exec_len} LOC")
        self.assertIn("Unknown command:", slash_mod.execute_operator_slash_action("nonexistent_cmd", []))


if __name__ == "__main__":
    unittest.main()
