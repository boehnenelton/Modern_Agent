# Domains: [global, python, testing]
"""
test_component_routing.py | Config-boolean routing and abstraction-layer tests | 10102 | 2026-11-10 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
"""
import ast
import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT_PATH = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT_PATH))
sys.dont_write_bytecode = True

from agent_core import lib_bejson_modern_agent_errors as errors  # noqa: E402
from agent_core.primitives.lib_bejson_modern_agent_config import ModularConfig  # noqa: E402
from agent_core.registry.lib_bejson_modern_agent_component_router import ComponentRouter, DisabledComponent  # noqa: E402
from agent_core.registry.lib_bejson_modern_agent_storage_composer import compose_storage_stack  # noqa: E402
from agent_core.spi.lib_bejson_modern_agent_interfaces import SanitizerInterface  # noqa: E402

STORAGE_COMPONENTS = ["sanitizer", "row_digest", "atomic_writer", "path_lock",
                      "schema_registry", "entity_documents", "shard_store"]


class UppercaseSanitizer(SanitizerInterface):
    def sanitize_value(self, raw_value):
        return raw_value.strip().upper() if isinstance(raw_value, str) else raw_value

    def sanitize_row(self, row_values):
        return [self.sanitize_value(cell_value) for cell_value in row_values]


class NotASanitizer:
    pass


class RoutingTests(unittest.TestCase):
    def setUp(self):
        self.config = ModularConfig.from_file()
        self.database_root_path = Path(tempfile.mkdtemp())

    def test_stack_composes_with_all_flags_on(self):
        stack = compose_storage_stack(ComponentRouter(self.config), self.database_root_path)
        self.assertIsInstance(stack.sanitizer, SanitizerInterface)

    def test_each_component_flag_off_fails_with_engine_disabled(self):
        for component_name in STORAGE_COMPONENTS:
            config = self.config.with_overrides(**{f"component__storage__{component_name}__enabled": False})
            with self.assertRaises(errors.AgentError, msg=component_name) as caught:
                compose_storage_stack(ComponentRouter(config), self.database_root_path)
            self.assertEqual(caught.exception.code, errors.E_AGENT_ENGINE_DISABLED)

    def test_subsystem_flag_off_cascades(self):
        config = self.config.with_overrides(subsystem__storage__enabled=False)
        with self.assertRaises(errors.AgentError) as caught:
            compose_storage_stack(ComponentRouter(config), self.database_root_path)
        self.assertEqual(caught.exception.code, errors.E_AGENT_GATE_DISABLED_CASCADE)

    def test_disabled_returns_typed_result(self):
        config = self.config.with_overrides(component__storage__sanitizer__enabled=False)
        result = ComponentRouter(config).resolve_or_disabled("storage", "sanitizer", SanitizerInterface)
        self.assertIsInstance(result, DisabledComponent)
        self.assertEqual(result.error_code, errors.E_AGENT_ENGINE_DISABLED)

    def test_path_outside_allow_list_rejected_before_import(self):
        config = self.config.with_overrides(component__storage__sanitizer__implementation="os.path.join")
        sys.modules.pop("antigravity", None)
        config = config.with_overrides(component__storage__sanitizer__implementation="antigravity.Thing")
        with self.assertRaises(errors.AgentError) as caught:
            ComponentRouter(config).resolve("storage", "sanitizer", SanitizerInterface)
        self.assertEqual(caught.exception.code, errors.E_AGENT_ENGINE_PATH_REJECTED)
        self.assertNotIn("antigravity", sys.modules)

    def test_implementation_swap_through_config(self):
        config = self.config.with_overrides(
            component__storage__sanitizer__implementation=f"{__name__}.UppercaseSanitizer",
        )
        config = ModularConfig({**vars(config)["_settings"], "component_import_allow_prefixes": [__name__.split(".")[0] + ".", "agent_core."]})
        sanitizer = ComponentRouter(config).resolve("storage", "sanitizer", SanitizerInterface)
        self.assertEqual(sanitizer.sanitize_value(" ab "), "AB")

    def test_non_conforming_class_rejected(self):
        config = ModularConfig({**vars(self.config)["_settings"],
                                "component_import_allow_prefixes": [__name__.split(".")[0] + "."],
                                "component.storage.sanitizer.implementation": f"{__name__}.NotASanitizer"})
        with self.assertRaises(errors.AgentError) as caught:
            ComponentRouter(config).resolve("storage", "sanitizer", SanitizerInterface)
        self.assertEqual(caught.exception.code, errors.E_AGENT_ENGINE_PATH_REJECTED)


class TierDisciplineTests(unittest.TestCase):
    CONCRETE_MODULES = {"agent_core.engines"}

    def test_no_concrete_engine_imports_outside_engines(self):
        offending = []
        for source_path in (PROJECT_ROOT_PATH / "agent_core").rglob("*.py"):
            if "engines" in source_path.parts:
                continue
            tree = ast.parse(source_path.read_text())
            for node in ast.walk(tree):
                module_name = node.module if isinstance(node, ast.ImportFrom) else None
                names = [alias.name for alias in node.names] if isinstance(node, ast.Import) else []
                for imported in ([module_name] if module_name else []) + names:
                    if imported and imported.startswith("agent_core.engines"):
                        offending.append(f"{source_path.name}: {imported}")
        self.assertEqual(offending, [])


if __name__ == "__main__":
    unittest.main()
