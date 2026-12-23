# Domains: [global, python, security, testing]
"""
test_pkg156_redteam_audit.py | Adversarial red-team regression tests for path traversal, symlink escape, bounded reads, control-char injection, and hook command hardening (V10110-PKG156) | 10110 | 2026-12-22 | Elton Boehnen - boehnenelton2024@gmail.com - boehnenelton2024.pages.dev - github.com/boehnenelton | c72e4a10-9f51-4e28-8b3d-1940f2a7c812
"""
from __future__ import annotations

import asyncio
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from agent_core.action.lib_bejson_modern_agent_domain_registry import (
    DomainRegistry,
    audit_repo_domain_headers,
    parse_file_domain_header,
)
from agent_core.action.lib_bejson_modern_agent_hook_runner import (
    DEFAULT_HOOKS_MFDB_MANIFEST,
    DEFAULT_SEEDED_HOOKS,
    BejsonHookRunner,
    create_hooks_mfdb,
)
from agent_core.hud.lib_bejson_modern_agent_slash_commands import execute_operator_slash_action
from agent_core.lib_bejson_modern_agent_errors import AgentError


class TestPkg156RedTeamAudit(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        self.ws = self.tmp_dir / "ws"
        self.ws.mkdir(parents=True, exist_ok=True)
        self.outside = self.tmp_dir / "outside_secret.py"
        self.outside.write_text("# Domains: [global, security]\nSECRET='AIza" + "x" * 35 + "'\n", encoding="utf-8")

        self.mfdb_dir = self.tmp_dir / "hooks_mfdb"
        self.manifest = create_hooks_mfdb(self.mfdb_dir, DEFAULT_SEEDED_HOOKS)
        self.runner = BejsonHookRunner.from_mfdb(self.manifest)
        self.orch = SimpleNamespace(
            hook_runner=self.runner,
            workspace_for_session=lambda _sid: str(self.ws),
        )

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_domains_check_blocks_absolute_and_traversal_paths(self) -> None:
        out_abs = execute_operator_slash_action(
            "domains", ["check", str(self.outside)], orchestrator=self.orch, session_uuid="s1"
        )
        self.assertIn("denied", out_abs.lower())

        out_rel = execute_operator_slash_action(
            "domains", ["check", "../outside_secret.py"], orchestrator=self.orch, session_uuid="s1"
        )
        self.assertIn("denied", out_rel.lower())

    def test_hooks_test_blocks_path_traversal_and_absolute_escape(self) -> None:
        out_abs = execute_operator_slash_action(
            "hooks",
            ["test", "hook_post_security_secret_scan", str(self.outside)],
            orchestrator=self.orch,
            session_uuid="s1",
        )
        self.assertIn("denied", out_abs.lower())

        out_rel = execute_operator_slash_action(
            "hooks",
            ["test", "hook_post_security_secret_scan", "../outside_secret.py"],
            orchestrator=self.orch,
            session_uuid="s1",
        )
        self.assertIn("denied", out_rel.lower())

    def test_run_hook_by_id_rejects_control_characters_in_target_path(self) -> None:
        for bad in ("foo\x00.py", "foo\n.py", "foo\r.py"):
            with self.assertRaises(AgentError):
                asyncio.run(self.runner.run_hook_by_id("hook_post_python_syntax", workspace_root=self.ws, target_path=bad))

    def test_audit_and_header_parser_skip_symlinks_escaping_repo(self) -> None:
        link = self.ws / "escape.py"
        link.symlink_to(self.outside)
        self.assertEqual(parse_file_domain_header(link), ())
        rows = audit_repo_domain_headers(self.ws, DomainRegistry.default())
        self.assertEqual(rows, ())

    def test_seeded_hook_commands_are_hardened(self) -> None:
        runner = BejsonHookRunner.from_mfdb(DEFAULT_HOOKS_MFDB_MANIFEST)
        hmap = {h.hook_id: h for h in runner.hooks}
        self.assertIn("*/bejson_project.json", hmap["hook_pre_guid_protection"].command)
        self.assertIn("grep -En --", hmap["hook_post_security_secret_scan"].command)
        self.assertIn("grep -En --", hmap["hook_post_web_unsafe_sink_check"].command)
        self.assertIn("[[:space:]]", hmap["hook_post_web_unsafe_sink_check"].command)


if __name__ == "__main__":
    unittest.main()
