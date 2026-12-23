# Domains: [global, python, bejson105, libraries_105]
"""
test_pkg152_domain_registry.py | Regression tests for BEJSON MFDB v1.40 DomainRegistry, alias normalization, fail-closed allowlist validation, conflict rejection, Reuse-Before-Creation similarity gate, global-first domain-scoped hook matching, /domains slash command, and repo-wide # Domains header drift check | 10110 | 2026-12-21 | Elton Boehnen - boehnenelton2024@gmail.com - boehnenelton2024.pages.dev - github.com/boehnenelton | 4f8a2d19-7b5e-4c31-9a04-6e2b8d5c1f03
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from agent_core.action.lib_bejson_modern_agent_domain_registry import (
    DOMAIN_REGISTRY_ENTITY_NAME,
    DomainRegistry,
    load_domain_registry,
    parse_file_domain_header,
)
from agent_core.action.lib_bejson_modern_agent_hook_runner import (
    DEFAULT_HOOKS_MFDB_MANIFEST,
    HOOK_EVENT_ENTITY_MAP,
    HOOK_EVENT_POST_TOOL_USE,
    HOOK_EVENT_PRE_TOOL_USE,
    HOOK_FAIL_MODE_FEEDBACK,
    HOOK_RUNS_ENTITY_NAME,
    BejsonHookRunner,
    HookDefinition,
)
from agent_core.hud.lib_bejson_modern_agent_slash_commands import (
    execute_operator_slash_action,
    parse_operator_slash_command,
)
from agent_core.lib_bejson_modern_agent_errors import AgentError
from agent_core.primitives.lib_bejson_modern_agent_core_bootstrap import (
    mfdb_core_load_manifest,
    validate_mfdb_database,
)


class TestPkg152DomainRegistry(unittest.TestCase):
    def test_01_mfdb_includes_domain_registry_and_domain_scope_fields(self) -> None:
        result = validate_mfdb_database(str(DEFAULT_HOOKS_MFDB_MANIFEST), strict_fk=True)
        self.assertTrue(result.valid, f"MFDB validation errors: {result.errors}")

        entries = mfdb_core_load_manifest(str(DEFAULT_HOOKS_MFDB_MANIFEST))
        entity_names = {str(e["entity_name"]) for e in entries}
        expected = (
            {entity_name for entity_name, _ in HOOK_EVENT_ENTITY_MAP.values()}
            | {HOOK_RUNS_ENTITY_NAME, DOMAIN_REGISTRY_ENTITY_NAME}
        )
        self.assertEqual(entity_names, expected)

        for _, rel_path in HOOK_EVENT_ENTITY_MAP.values():
            ent_raw = json.loads((DEFAULT_HOOKS_MFDB_MANIFEST.parent / rel_path).read_text(encoding="utf-8"))
            field_names = {f["name"] for f in ent_raw["Fields"]}
            self.assertIn("domain_scope", field_names, f"domain_scope missing in {rel_path}")

        registry = load_domain_registry(DEFAULT_HOOKS_MFDB_MANIFEST)
        self.assertIn("global", registry.canonical_ids)
        self.assertIn("bejson105", registry.canonical_ids)
        self.assertIn("bejson104", registry.canonical_ids)

    def test_02_alias_normalization_unknown_rejection_and_conflicts(self) -> None:
        registry = load_domain_registry(DEFAULT_HOOKS_MFDB_MANIFEST)

        res = registry.resolve_domains(["data_bejson", "py"])
        self.assertEqual(res.canonical_domains, frozenset({"global", "bejson105", "python"}))
        self.assertEqual(len(res.alias_warnings), 2)

        with self.assertRaises(AgentError) as ctx_unknown:
            registry.resolve_domains(["bejson106"])
        self.assertIn("unknown domain", str(ctx_unknown.exception))
        self.assertIn("bejson105", str(ctx_unknown.exception))

        with self.assertRaises(AgentError) as ctx_conflict:
            registry.resolve_domains(["bejson104", "bejson105"])
        self.assertIn("conflicting domains", str(ctx_conflict.exception))

    def test_03_reuse_before_creation_similarity_gate(self) -> None:
        registry = DomainRegistry.default()

        exact = registry.propose_new_domain("bejson105", "Format 105 schemas")
        self.assertFalse(exact.allowed)
        self.assertIn("bejson105", exact.similar_existing)

        alias_dup = registry.propose_new_domain("data_bejson", "BEJSON data files")
        self.assertFalse(alias_dup.allowed)
        self.assertIn("bejson105", alias_dup.similar_existing)

        near_dup = registry.propose_new_domain("bejson_105_extra", "Integrity Era BEJSON 105 schemas and validation")
        self.assertFalse(near_dup.allowed)
        self.assertIn("bejson105", near_dup.similar_existing)

        distinct = registry.propose_new_domain("embedded_rust", "Bare-metal microcontroller firmware and GPIO drivers")
        self.assertTrue(distinct.allowed)

    def test_04_domain_scoped_hook_matching_is_global_first(self) -> None:
        hooks = [
            HookDefinition(
                hook_id="z_python_lint",
                event_name=HOOK_EVENT_POST_TOOL_USE,
                matcher="write_file",
                command="true",
                enabled=True,
                fail_mode=HOOK_FAIL_MODE_FEEDBACK,
                domain_scope="python",
            ),
            HookDefinition(
                hook_id="a_bejson_val",
                event_name=HOOK_EVENT_POST_TOOL_USE,
                matcher="write_file",
                command="true",
                enabled=True,
                fail_mode=HOOK_FAIL_MODE_FEEDBACK,
                domain_scope="bejson105",
            ),
            HookDefinition(
                hook_id="m_global_floor",
                event_name=HOOK_EVENT_POST_TOOL_USE,
                matcher="write_file",
                command="true",
                enabled=True,
                fail_mode=HOOK_FAIL_MODE_FEEDBACK,
                domain_scope="global",
            ),
            HookDefinition(
                hook_id="b_pre_global",
                event_name=HOOK_EVENT_PRE_TOOL_USE,
                matcher="*",
                command="true",
                enabled=True,
                fail_mode=HOOK_FAIL_MODE_FEEDBACK,
                domain_scope="global",
            ),
        ]
        runner = BejsonHookRunner(hooks)

        py_only = runner.matching_hooks(HOOK_EVENT_POST_TOOL_USE, "write_file", active_domains={"python"})
        self.assertEqual([h.hook_id for h in py_only], ["m_global_floor", "z_python_lint"])

        both = runner.matching_hooks(HOOK_EVENT_POST_TOOL_USE, "write_file", active_domains={"python", "bejson105"})
        self.assertEqual([h.hook_id for h in both], ["m_global_floor", "a_bejson_val", "z_python_lint"])

        unscoped = runner.matching_hooks(HOOK_EVENT_POST_TOOL_USE, "write_file")
        self.assertEqual([h.hook_id for h in unscoped], ["m_global_floor", "a_bejson_val", "z_python_lint"])

    def test_05_slash_domains_and_repo_header_drift_check(self) -> None:
        parsed = parse_operator_slash_command("/domains list")
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed.payload, {"name": "domains", "args": ["list"]})

        listing = execute_operator_slash_action("domains", [])
        self.assertIn("bejson105", listing)
        self.assertIn("bejson104", listing)

        hooks_out = execute_operator_slash_action("hooks", [])
        self.assertIn("domains=python", hooks_out)
        self.assertIn("domains=global", hooks_out)

        with tempfile.TemporaryDirectory() as td:
            sample = Path(td) / "mod.py"
            sample.write_text("# Domains: [python, data_bejson]\nprint('hi')\n", encoding="utf-8")
            self.assertEqual(parse_file_domain_header(sample), ("python", "data_bejson"))

        # Repo-wide drift check: every # Domains header in repo Python files resolves cleanly
        registry = load_domain_registry(DEFAULT_HOOKS_MFDB_MANIFEST)
        checked = 0
        for py_file in sorted(PROJECT_ROOT.rglob("*.py")):
            if "lib" in py_file.parts or "__pycache__" in py_file.parts:
                continue
            tags = parse_file_domain_header(py_file)
            if tags:
                checked += 1
                res = registry.resolve_domains(tags, include_global=True, check_conflicts=True)
                self.assertIn("global", res.canonical_domains)
        self.assertGreater(checked, 100)


if __name__ == "__main__":
    unittest.main()
