# Domains: [global, python, bejson105, libraries_105]
"""
test_pkg155_hooks_domain_mgmt.py | Verification suite for V10110-PKG155 seeded domain-scoped hooks, /hooks management UX, /domains propose & BEJSON 105a header audit | 10110 | 2026-12-22 | Elton Boehnen - boehnenelton2024@gmail.com - boehnenelton2024.pages.dev - github.com/boehnenelton | b64d1f92-2a18-4b70-9c12-e307b4a8c501
"""
from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from agent_core.action.lib_bejson_modern_agent_bejson_tools import validate_bejson_file
from agent_core.action.lib_bejson_modern_agent_hook_runner import (
    DEFAULT_HOOKS_MFDB_MANIFEST,
    DEFAULT_SEEDED_HOOKS,
    BejsonHookRunner,
    create_hooks_mfdb,
    load_recent_hook_runs_from_mfdb,
    set_hook_enabled_in_mfdb,
)
from agent_core.hud.lib_bejson_modern_agent_slash_commands import execute_operator_slash_action
from agent_core.primitives.lib_bejson_modern_agent_core_bootstrap import validate_mfdb_database


class TestPkg155HooksAndDomainMgmt(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        self.mfdb_dir = self.tmp_dir / "hooks_mfdb"
        self.manifest = create_hooks_mfdb(self.mfdb_dir, DEFAULT_SEEDED_HOOKS)
        self.runner = BejsonHookRunner.from_mfdb(self.manifest)
        self.ws = self.tmp_dir / "ws"
        self.ws.mkdir(parents=True, exist_ok=True)
        self.orch = SimpleNamespace(
            hook_runner=self.runner,
            workspace_for_session=lambda _sid: str(self.ws),
        )

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_repo_hooks_mfdb_has_all_ten_seeded_disabled_hooks(self) -> None:
        report = validate_mfdb_database(str(DEFAULT_HOOKS_MFDB_MANIFEST), strict_fk=True)
        self.assertTrue(report.valid, msg=f"MFDB errors: {report.errors}")
        runner = BejsonHookRunner.from_mfdb(DEFAULT_HOOKS_MFDB_MANIFEST)
        self.assertEqual(len(runner.hooks), len(DEFAULT_SEEDED_HOOKS))
        self.assertEqual(len(runner.hooks), 10)
        self.assertTrue(all(not h.enabled for h in runner.hooks))
        ids = {h.hook_id for h in runner.hooks}
        self.assertIn("hook_pre_guid_protection", ids)
        self.assertIn("hook_post_python_syntax", ids)
        self.assertIn("hook_post_bejson105_validate", ids)
        self.assertIn("hook_post_web_unsafe_sink_check", ids)

    def test_enable_disable_persists_and_reloads(self) -> None:
        updated_on = set_hook_enabled_in_mfdb(self.manifest, "hook_post_python_syntax", True)
        self.assertTrue(updated_on.enabled)
        self.runner.reload()
        hook_map = {h.hook_id: h for h in self.runner.hooks}
        self.assertTrue(hook_map["hook_post_python_syntax"].enabled)

        out_off = execute_operator_slash_action(
            "hooks", ["disable", "hook_post_python_syntax"], orchestrator=self.orch, session_uuid="s1"
        )
        self.assertIn("OFF", out_off)
        fresh_runner = BejsonHookRunner.from_mfdb(self.manifest)
        self.assertFalse({h.hook_id: h for h in fresh_runner.hooks}["hook_post_python_syntax"].enabled)

    def test_hook_test_and_recent_runs_audit_log(self) -> None:
        sample_py = self.ws / "sample.py"
        sample_py.write_text("x = 1 + 2\n", encoding="utf-8")

        out_test = execute_operator_slash_action(
            "hooks", ["test", "hook_post_python_syntax", "sample.py"], orchestrator=self.orch, session_uuid="s1"
        )
        self.assertIn("exit=0", out_test)

        rows = load_recent_hook_runs_from_mfdb(self.manifest, limit=5)
        self.assertGreaterEqual(len(rows), 1)
        self.assertEqual(rows[0]["hook_id"], "hook_post_python_syntax")

        out_runs = execute_operator_slash_action(
            "hooks", ["runs", "5"], orchestrator=self.orch, session_uuid="s1"
        )
        self.assertIn("hook_post_python_syntax", out_runs)

    def test_domains_propose_blocks_overlap_and_allows_distinct(self) -> None:
        blocked = execute_operator_slash_action(
            "domains", ["propose", "security_tls", "TLS security checks"], orchestrator=self.orch, session_uuid="s1"
        )
        self.assertIn("BLOCKED", blocked)
        self.assertIn("security", blocked)

        allowed = execute_operator_slash_action(
            "domains",
            ["propose", "embedded_rust", "Bare-metal microcontroller firmware drivers for ARM Cortex-M"],
            orchestrator=self.orch,
            session_uuid="s1",
        )
        self.assertIn("ALLOWED", allowed)

    def test_domains_audit_writes_valid_bejson_105a_report(self) -> None:
        (self.ws / "clean.py").write_text("# Domains: [global, python]\nx = 1\n", encoding="utf-8")
        (self.ws / "alias.py").write_text("# Domains: [global, data_bejson]\nx = 2\n", encoding="utf-8")
        (self.ws / "missing.py").write_text("x = 3\n", encoding="utf-8")

        out = execute_operator_slash_action("domains", ["audit"], orchestrator=self.orch, session_uuid="s1")
        self.assertIn("3 file(s) scanned", out)
        report_path = self.ws / "exports" / "domain_audit_report.105a.bejson"
        self.assertTrue(report_path.is_file())
        ok, msg = validate_bejson_file(report_path)
        self.assertTrue(ok, msg=msg)


if __name__ == "__main__":
    unittest.main()
