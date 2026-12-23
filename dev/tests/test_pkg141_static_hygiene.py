#!/usr/bin/env python3
# Domains: [global, python, testing]
"""
PKG141 (#04 Code Quality & Static Hygiene Audit) Regression Tests.

Enforces static hygiene invariants across agent_core/ and run_agent.py:
  1. Zero missing type annotations on public functions and methods.
  2. Zero dead ctx.* local variable assignments in tool_handlers.py.
  3. Zero print() calls in agent_core/ production modules.
  4. Named constants exported for HUD formatting, context meter thresholds, and Termux width.
"""

from __future__ import annotations

import ast
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from agent_core.hud.lib_bejson_modern_agent_hud_formatting import TRUECOLOR_DEPTH_THRESHOLD
from agent_core.hud.lib_bejson_modern_agent_hud_capabilities import TERMUX_MOBILE_MAX_COLS
from agent_core.engines.hud.lib_bejson_modern_agent_engine_hud_desktop_decstbm import (
    CONTEXT_METER_CRITICAL_PCT,
    CONTEXT_METER_WARNING_PCT,
)


class Pkg141StaticHygieneTests(unittest.TestCase):
    def test_01_zero_missing_public_type_annotations(self) -> None:
        py_files = sorted((REPO_ROOT / "agent_core").rglob("*.py")) + [REPO_ROOT / "run_agent.py"]
        missing = []
        for path in py_files:
            rel = str(path.relative_to(REPO_ROOT))
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=rel)
            for node in tree.body:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and not node.name.startswith("_"):
                    if node.returns is None:
                        missing.append(f"{rel}:{node.lineno} {node.name} (return)")
                    for arg in node.args.args + node.args.kwonlyargs:
                        if arg.annotation is None:
                            missing.append(f"{rel}:{node.lineno} {node.name}({arg.arg})")
            for node in ast.walk(tree):
                if isinstance(node, ast.ClassDef):
                    for item in node.body:
                        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and not item.name.startswith("_"):
                            if item.returns is None:
                                missing.append(f"{rel}:{item.lineno} {node.name}.{item.name} (return)")
                            for arg in item.args.args[1:] + item.args.kwonlyargs:
                                if arg.annotation is None:
                                    missing.append(f"{rel}:{item.lineno} {node.name}.{item.name}({arg.arg})")
        self.assertEqual(missing, [], f"Missing public type annotations: {missing}")

    def test_02_zero_dead_ctx_unpacking_in_tool_handlers(self) -> None:
        th_path = REPO_ROOT / "agent_core/action/lib_bejson_modern_agent_tool_handlers.py"
        tree = ast.parse(th_path.read_text(encoding="utf-8"), filename=str(th_path))
        dead = []
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("_handle_"):
                loaded = {n.id for n in ast.walk(node) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}
                for stmt in node.body:
                    if (
                        isinstance(stmt, ast.Assign)
                        and len(stmt.targets) == 1
                        and isinstance(stmt.targets[0], ast.Name)
                        and isinstance(stmt.value, ast.Attribute)
                        and isinstance(stmt.value.value, ast.Name)
                        and stmt.value.value.id == "ctx"
                    ):
                        if stmt.targets[0].id not in loaded:
                            dead.append(f"{node.name}:{stmt.lineno} ({stmt.targets[0].id})")
        self.assertEqual(dead, [], f"Dead ctx.* assignments found: {dead}")

    def test_03_zero_print_calls_in_agent_core(self) -> None:
        violations = []
        for path in sorted((REPO_ROOT / "agent_core").rglob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "print":
                    violations.append(f"{path.relative_to(REPO_ROOT)}:{node.lineno}")
        self.assertEqual(violations, [], f"print() calls in agent_core/: {violations}")

    def test_04_named_hud_constants_defined(self) -> None:
        self.assertEqual(TRUECOLOR_DEPTH_THRESHOLD, 16777216)
        self.assertEqual(TERMUX_MOBILE_MAX_COLS, 70)
        self.assertEqual(CONTEXT_METER_CRITICAL_PCT, 90.0)
        self.assertEqual(CONTEXT_METER_WARNING_PCT, 60.0)


if __name__ == "__main__":
    unittest.main()
