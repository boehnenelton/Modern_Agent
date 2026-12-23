# Domains: [global, python, testing]
"""
test_engine_import_boundaries.py | Static AST boundary checks enforcing strict SPI dependency direction across spi/, registry/, and engines/ | 10108 | 2026-11-29
"""
import ast
import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))
AGENT_CORE_ROOT = PROJECT_ROOT / "agent_core"


def _imported_modules(file_path: Path) -> set:
    tree = ast.parse(file_path.read_text(encoding="utf-8"))
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                found.add(alias.name)
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module)
    return found


class TestEngineImportBoundaries(unittest.TestCase):
    def test_spi_has_zero_engine_or_registry_imports(self) -> None:
        spi_file = AGENT_CORE_ROOT / "spi" / "lib_bejson_modern_agent_interfaces.py"
        for mod in _imported_modules(spi_file):
            self.assertFalse(
                mod.startswith(("agent_core.engines", "agent_core.registry", "agent_core.action",
                                "agent_core.provider", "agent_core.session", "agent_core.process")),
                f"SPI must stay pure; forbidden import {mod!r}",
            )

    def test_registry_never_imports_concrete_engines(self) -> None:
        registry_dir = AGENT_CORE_ROOT / "registry"
        for py_file in sorted(registry_dir.glob("*.py")):
            for mod in _imported_modules(py_file):
                self.assertFalse(
                    mod.startswith("agent_core.engines"),
                    f"{py_file.name} must resolve engines via ComponentRouter, not import {mod!r}",
                )

    def test_session_composer_uses_spi_not_concrete_session_classes(self) -> None:
        sc_file = AGENT_CORE_ROOT / "registry" / "lib_bejson_modern_agent_session_composer.py"
        for mod in _imported_modules(sc_file):
            self.assertFalse(
                mod.startswith("agent_core.session"),
                f"session_composer must resolve via SPI interfaces, not import {mod!r}",
            )

    def test_canonical_engines_do_not_cross_import_sibling_canonical_engines(self) -> None:
        engines_dir = AGENT_CORE_ROOT / "engines"
        for sub_dir in ("storage", "process", "session", "provider", "action", "event_loop", "hud"):
            tier_path = engines_dir / sub_dir
            self.assertTrue(tier_path.is_dir(), f"Missing canonical engine package: {tier_path}")
            for py_file in sorted(tier_path.rglob("lib_bejson_modern_agent_*.py")):
                for mod in _imported_modules(py_file):
                    if mod.startswith(f"agent_core.engines.{sub_dir}.") and not mod.endswith(py_file.stem):
                        self.fail(f"{py_file.name} cross-imports sibling engine {mod!r}")


if __name__ == "__main__":
    unittest.main()
