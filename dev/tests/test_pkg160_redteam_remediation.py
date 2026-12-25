# Domains: [global, python, security, testing]
"""
test_pkg160_redteam_remediation.py | Regression tests for V10110-PKG160 red team audit remediations | 10110 | 2026-12-24 | Elton Boehnen - boehnenelton2024@gmail.com - boehnenelton2024.pages.dev - github.com/boehnenelton | 7c4d9e21-8b3a-4f10-a5e2-1d6c9b4f8a20
"""
from __future__ import annotations

import asyncio
import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import flask_wrapper
from agent_core.action.lib_bejson_modern_agent_gatekeeper import DefaultGatekeeper
from agent_core.action.lib_bejson_modern_agent_hook_runner import (
    HOOK_EVENT_POST_TOOL_USE,
    BejsonHookRunner,
    HookDefinition,
)
from agent_core.action.lib_bejson_modern_agent_seeded_hooks import build_default_seeded_hooks
from agent_core.autonomous.lib_bejson_modern_agent_verifier_judge import RuntimeProbeHarness
from agent_core.hud.lib_bejson_modern_agent_slash_commands import _SlashContext
from agent_core.hud.lib_bejson_modern_agent_slash_governance import _cmd_plan
from agent_core.hud.lib_bejson_modern_agent_slash_session_ops import _export_session_transcript
from agent_core.lib_bejson_modern_agent_errors import AgentError
from agent_core.service.lib_bejson_modern_agent_engine_service import ModernAgentEngineService
from agent_core.spi.lib_bejson_modern_agent_interfaces import (
    ActionRequest,
    CONFIRMATION_DECLINED,
    ConfirmationDispatcherInterface,
    ProviderMessage,
    ToolCallRequest,
)


class _DenyConfirm(ConfirmationDispatcherInterface):
    async def request_confirmation(self, action_request: ActionRequest, assessment: object) -> str:
        return CONFIRMATION_DECLINED


class _StubOrchestrator:
    def __init__(self) -> None:
        self._session_messages: dict[str, list[ProviderMessage]] = {}


class Pkg160RedTeamRemediationTests(unittest.TestCase):
    def test_01_flask_max_content_length_and_numeric_validation(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            svc = ModernAgentEngineService(
                project_root=Path(td).resolve(),
                orchestrator_factory=lambda: _StubOrchestrator(),
                version_tag="V10110-PKG160",
            )
            svc.start()
            try:
                app = flask_wrapper.create_app(service=svc, api_token="tok-123", auto_start=False)
                self.assertEqual(app.config["MAX_CONTENT_LENGTH"], 1 * 1024 * 1024)
                client = app.test_client()
                headers = {"X-Agent-Token": "tok-123"}
                r_bad = client.post(
                    "/api/sessions/nonexistent/turn",
                    headers=headers,
                    json={"prompt": "hi", "timeout_sec": "not-a-number"},
                )
                self.assertEqual(r_bad.status_code, 400)
                r_bad_goal = client.post(
                    "/api/sessions/nonexistent/goal",
                    headers=headers,
                    json={"goal": "hi", "max_turns": "bad"},
                )
                self.assertEqual(r_bad_goal.status_code, 400)
                r_unauth = client.get("/api/health", headers={"X-Agent-Token": "wrong"})
                self.assertEqual(r_unauth.status_code, 401)
            finally:
                svc.stop()

    def test_02_runtime_probe_blocks_loopback_and_private_ips(self) -> None:
        harness = RuntimeProbeHarness(
            http_probes=[
                {"url": "http://127.0.0.1:8080/health"},
                {"url": "http://169.254.169.254/latest/meta-data/"},
            ]
        )
        results = harness.run()
        self.assertEqual(len(results), 2)
        for res in results:
            self.assertFalse(res.passed)
            self.assertIn("blocked non-public probe target IP", res.stderr)

    def test_03_gatekeeper_blocks_relative_symlink_escape_in_bash(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td).resolve()
            ws = root / "ws"
            ws.mkdir()
            outside = root / "secret.txt"
            outside.write_text("SECRET", encoding="utf-8")
            link = ws / "innocent_name"
            link.symlink_to(outside)
            gk = DefaultGatekeeper(_DenyConfirm())
            req = ActionRequest(
                session_uuid="s1",
                turn_uuid="t1",
                workspace_root_path=ws,
                working_directory_path=ws,
                tool_call=ToolCallRequest(
                    call_identifier="c1",
                    tool_name="bash",
                    arguments={"command": "cat innocent_name"},
                ),
            )
            with self.assertRaises(AgentError):
                gk.assess(req)

    def test_04_hook_runner_blocks_overwriting_safe_env_keys(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td).resolve()
            hook = HookDefinition(
                hook_id="hook_env_check",
                event_name=HOOK_EVENT_POST_TOOL_USE,
                matcher="*",
                command='printf "%s|%s" "$PATH" "$CUSTOM_VAR"',
                enabled=True,
            )
            runner = BejsonHookRunner((hook,))
            batch = asyncio.run(
                runner.run_event(
                    HOOK_EVENT_POST_TOOL_USE,
                    workspace_root=ws,
                    env_extras={"PATH": "/evil/bin", "HOME": "/evil/home", "CUSTOM_VAR": "ok"},
                )
            )
            self.assertEqual(len(batch.executions), 1)
            out = batch.executions[0].stdout_text
            self.assertNotIn("/evil/bin", out)
            self.assertTrue(out.endswith("|ok"))

    def test_05_seeded_hooks_use_dot_slash_prefix_and_broader_secret_scan(self) -> None:
        hmap = {h.hook_id: h for h in build_default_seeded_hooks()}
        self.assertIn("./$MODERN_AGENT_TARGET_PATH", hmap["hook_pre_guid_protection"].command)
        self.assertIn("./$MODERN_AGENT_TARGET_PATH", hmap["hook_post_shell_syntax"].command)
        sec_cmd = hmap["hook_post_security_secret_scan"].command
        self.assertIn("./$MODERN_AGENT_TARGET_PATH", sec_cmd)
        self.assertIn("ghp_", sec_cmd)
        self.assertIn("AKIA", sec_cmd)

    def test_06_plan_and_export_refuse_symlinks(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td).resolve()
            ws = root / "ws"
            (ws / "dev").mkdir(parents=True)
            (ws / "exports").mkdir(parents=True)
            outside = root / "outside.md"
            outside.write_text("TOP SECRET", encoding="utf-8")
            (ws / "dev" / "active_plan.md").symlink_to(outside)
            sc = _SlashContext(
                args=["show"],
                orchestrator=None,
                session_uuid="s1",
                config=None,
                raw="/plan show",
                session_ctx=None,
                ws_root=ws,
                cwd_path=ws,
                gatekeeper=None,
                provider=None,
            )
            self.assertIn("symlink", _cmd_plan(sc).lower())
            sc_status = _SlashContext(
                args=["status"],
                orchestrator=None,
                session_uuid="s1",
                config=None,
                raw="/plan status",
                session_ctx=None,
                ws_root=ws,
                cwd_path=ws,
                gatekeeper=None,
                provider=None,
            )
            self.assertIn("DENIED: symlink", _cmd_plan(sc_status))

            (ws / "exports" / "out.md").symlink_to(outside)
            ok, msg = _export_session_transcript(
                ws, "s1", [ProviderMessage(actor_role_enum="USER", content_text="hi")], "md", "out.md"
            )
            self.assertFalse(ok)
            self.assertIn("symlink", msg.lower())


if __name__ == "__main__":
    unittest.main()
