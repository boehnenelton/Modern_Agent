# Domains: [global, python, security, testing]
"""
test_pkg157_hostile_redteam.py | Hostile second-pass red-team regression suite for hook env scrubbing, API-boundary path confinement, symlink write blocking, non-regular file guards, and leading-dash target safety (V10110-PKG157) | 10110 | 2026-12-22 | Elton Boehnen - boehnenelton2024@gmail.com - boehnenelton2024.pages.dev - github.com/boehnenelton | e48d2b1a-7c90-4a31-9f25-88c1e7b03d94
"""
from __future__ import annotations

import asyncio
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from agent_core.action.lib_bejson_modern_agent_domain_registry import (
    DomainAuditRow,
    write_domain_audit_bejson,
)
from agent_core.action.lib_bejson_modern_agent_hook_runner import (
    DEFAULT_SEEDED_HOOKS,
    HOOK_EVENT_POST_TOOL_USE,
    HOOK_FAIL_MODE_FEEDBACK,
    BejsonHookRunner,
    HookDefinition,
    create_hooks_mfdb,
)
from agent_core.hud.lib_bejson_modern_agent_slash_commands import execute_operator_slash_action
from agent_core.lib_bejson_modern_agent_errors import AgentError


class TestPkg157HostileRedTeam(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        self.ws = self.tmp_dir / "ws"
        self.ws.mkdir(parents=True, exist_ok=True)
        self.outside = self.tmp_dir / "outside.py"
        self.outside.write_text("x = 1\n", encoding="utf-8")

        self.mfdb_dir = self.tmp_dir / "hooks_mfdb"
        self.manifest = create_hooks_mfdb(self.mfdb_dir, DEFAULT_SEEDED_HOOKS)
        self.runner = BejsonHookRunner.from_mfdb(self.manifest)
        self.orch = SimpleNamespace(
            hook_runner=self.runner,
            workspace_for_session=lambda _sid: str(self.ws),
        )

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_hook_subprocess_scrubs_secrets_and_blocks_hijack_env_extras(self) -> None:
        probe = HookDefinition(
            hook_id="env_probe",
            event_name=HOOK_EVENT_POST_TOOL_USE,
            matcher="*",
            command='echo "G=$GEMINI_API_KEY|T=$MY_SECRET_TOKEN|P=$LD_PRELOAD|E=$EXTRA_API_KEY|W=$MODERN_AGENT_WORKSPACE"',
            timeout_seconds=5.0,
            enabled=True,
            fail_mode=HOOK_FAIL_MODE_FEEDBACK,
            domain_scope="global",
            inject_stdout_to_model=True,
        )
        r = BejsonHookRunner([probe])
        with patch.dict(
            os.environ,
            {
                "GEMINI_API_KEY": "TOP_SECRET_GEMINI",
                "MY_SECRET_TOKEN": "TOP_SECRET_TOKEN",
            },
            clear=False,
        ):
            batch = asyncio.run(
                r.run_event(
                    HOOK_EVENT_POST_TOOL_USE,
                    workspace_root=self.ws,
                    tool_name="write_file",
                    env_extras={"LD_PRELOAD": "/tmp/evil.so", "EXTRA_API_KEY": "SECRET2"},
                )
            )
        out = batch.executions[0].stdout_text.strip()
        self.assertNotIn("TOP_SECRET_GEMINI", out)
        self.assertNotIn("TOP_SECRET_TOKEN", out)
        self.assertNotIn("/tmp/evil.so", out)
        self.assertNotIn("SECRET2", out)
        self.assertIn(str(self.ws), out)

    def test_run_hook_by_id_enforces_workspace_confinement_directly(self) -> None:
        with self.assertRaises(AgentError):
            asyncio.run(
                self.runner.run_hook_by_id(
                    "hook_post_python_syntax",
                    workspace_root=self.ws,
                    target_path=str(self.outside),
                )
            )
        with self.assertRaises(AgentError):
            asyncio.run(
                self.runner.run_hook_by_id(
                    "hook_post_python_syntax",
                    workspace_root=self.ws,
                    target_path="../outside.py",
                )
            )

    def test_leading_dash_filename_safe_with_seeded_hooks(self) -> None:
        dash_py = self.ws / "-dash.py"
        dash_py.write_text("x = 42\n", encoding="utf-8")
        res_py = asyncio.run(
            self.runner.run_hook_by_id(
                "hook_post_python_syntax",
                workspace_root=self.ws,
                target_path="-dash.py",
            )
        )
        self.assertEqual(res_py.exit_code, 0, msg=res_py.stderr_text)

        dash_sh = self.ws / "-dash.sh"
        dash_sh.write_text("echo ok\n", encoding="utf-8")
        res_sh = asyncio.run(
            self.runner.run_hook_by_id(
                "hook_post_shell_syntax",
                workspace_root=self.ws,
                target_path="-dash.sh",
            )
        )
        self.assertEqual(res_sh.exit_code, 0, msg=res_sh.stderr_text)

    def test_write_domain_audit_and_slash_audit_refuse_symlink_destination(self) -> None:
        exports = self.ws / "exports"
        exports.mkdir(parents=True, exist_ok=True)
        link = exports / "domain_audit_report.105a.bejson"
        link.symlink_to(self.outside)

        with self.assertRaises(AgentError):
            write_domain_audit_bejson(link, (DomainAuditRow("a.py", "ok", "global", "global", ""),))

        out = execute_operator_slash_action("domains", ["audit"], orchestrator=self.orch, session_uuid="s1")
        self.assertIn("denied", out.lower())
        self.assertEqual(self.outside.read_text(encoding="utf-8"), "x = 1\n")


if __name__ == "__main__":
    unittest.main()
