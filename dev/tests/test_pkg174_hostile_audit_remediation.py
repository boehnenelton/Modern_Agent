#!/usr/bin/env python3
"""PKG174 Hostile Deep-Inspection Audit Remediation Regression Suite."""
import asyncio
import inspect
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from agent_core.action.lib_bejson_modern_agent_bejson_tools import (
    append_bejson_row,
    create_bejson_file,
    set_bejson_cell_value,
)
from agent_core.action.lib_bejson_modern_agent_capability_tokens import HmacCapabilityTokenManager
from agent_core.action.lib_bejson_modern_agent_confinement_helpers import inspect_shell_command_fragment
from agent_core.action.lib_bejson_modern_agent_containment import DefaultContainment
from agent_core.action.lib_bejson_modern_agent_env_scrub import SENSITIVE_ENV_SUBSTRINGS as ENV_SCRUB_SUBSTRINGS
from agent_core.action.lib_bejson_modern_agent_gatekeeper import DefaultGatekeeper
from agent_core.action.lib_bejson_modern_agent_hook_runner import BejsonHookRunner
from agent_core.action.lib_bejson_modern_agent_tool_handlers import ToolExecutionContext, _handle_edit_file
from agent_core.autonomous.lib_bejson_modern_agent_autonomous_schemas import GoalContract
from agent_core.autonomous.lib_bejson_modern_agent_verifier_judge import (
    GoalEvaluatorJudge,
    StaticVerificationGate,
)
from agent_core.autonomous.lib_bejson_modern_agent_vfs_checkpoints import VfsCheckpointManager
from agent_core.engines.hud.lib_bejson_modern_agent_engine_hud_desktop_textual import DesktopTextualHudEngine
from agent_core.hud.lib_bejson_modern_agent_slash_commands import _SlashContext, _cmd_model
from agent_core.lib_bejson_modern_agent_constants import SENSITIVE_ENV_SUBSTRINGS as CONST_SUBSTRINGS
from agent_core.primitives.lib_bejson_modern_agent_config import ModularConfig
from agent_core.registry.lib_bejson_modern_agent_component_router import ComponentRouter
from agent_core.service.lib_bejson_modern_agent_engine_service import ServiceConfirmationBridge
from agent_core.spi.lib_bejson_modern_agent_interfaces import (
    ActionRequest,
    ProcessRequest,
    ProviderRequest,
    SessionStateContext,
    ToolCallRequest,
)


class TestPkg174HostileAuditRemediation(unittest.TestCase):
    def test_sec01_default_auto_approve_is_medium_and_confirmation_bridge_works(self) -> None:
        cfg = ModularConfig.from_file(PROJECT_ROOT / "config" / "config.json")
        self.assertEqual(str(cfg.get("gatekeeper_auto_approve_up_to", "")).upper(), "MEDIUM")

        fake_svc = SimpleNamespace(publish_event=lambda *a, **kw: None)
        bridge = ServiceConfirmationBridge(fake_svc, timeout_seconds=5.0)
        req = ActionRequest(
            session_uuid="sess-1",
            turn_uuid="turn-1",
            tool_call=ToolCallRequest(call_identifier="c1", tool_name="bash", arguments={"command": "echo hi"}),
            workspace_root_path=PROJECT_ROOT,
            working_directory_path=PROJECT_ROOT,
            capability_token="tok",
        )
        assessment = SimpleNamespace(risk_level_enum="HIGH", reason_text="high risk")

        async def _run() -> str:
            task = asyncio.create_task(bridge.decision_callback(req, assessment))
            await asyncio.sleep(0.05)
            pending = bridge.list_pending()
            self.assertEqual(len(pending), 1)
            req_id = pending[0]["request_id"]
            ok = bridge.resolve(req_id, True)
            self.assertTrue(ok)
            return await task

        self.assertEqual(asyncio.run(_run()), "APPROVED")

    def test_sec02_flask_refuses_unauthenticated_by_default(self) -> None:
        import flask_wrapper

        with self.assertRaises(ValueError):
            flask_wrapper.create_app(api_token="", allow_unauthenticated=False)

    def test_sec03_sec04_sec09_nested_shell_and_backup_protection(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / ".modern_agent_backups").mkdir()
            bad_cmds = [
                "bash -c 'sudo cat /etc/shadow'",
                "sh -c 'dd if=/dev/zero of=x'",
                "python3 -c 'import os; os.system(\"id\")'",
                "xargs bash -c 'sudo id'",
                "rm -rf .modern_agent_backups",
            ]
            for cmd in bad_cmds:
                deny_reason, _, _ = inspect_shell_command_fragment(cmd, ws, ws)
                self.assertIsNotNone(deny_reason, f"Expected denied for: {cmd}")

            gate = StaticVerificationGate(ws)
            self.assertIsNotNone(gate._validate_command("bash -c 'sudo id'"))
            self.assertIsNotNone(gate._validate_command("python3 -c 'import os; os.system(\"id\")'"))

    def test_sec05_fun23_vfs_checkpoint_skips_protected_dirs_and_writes_journal(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            cp_dir = ws / ".modern_agent_backups" / "vfs_checkpoints"
            (ws / "config").mkdir()
            (ws / "config" / "config.json").write_text("{}", encoding="utf-8")
            (ws / "app.py").write_text("x = 1\n", encoding="utf-8")

            mgr = VfsCheckpointManager(ws, cp_dir)
            cp = mgr.checkpoint("base")
            (ws / "app.py").write_text("x = 2\n", encoding="utf-8")
            (ws / "extra.txt").write_text("temp\n", encoding="utf-8")
            mgr.rollback(cp["checkpoint_id"])
            self.assertEqual((ws / "app.py").read_text(encoding="utf-8"), "x = 1\n")
            self.assertFalse((ws / "extra.txt").exists())
            self.assertTrue((ws / "config" / "config.json").exists())
            self.assertFalse((cp_dir / "rollback_journal.json").exists())

    def test_sec06_containment_bwrap_wrapping(self) -> None:
        c = DefaultContainment(require_namespace_sandbox=True)
        req = ProcessRequest(
            command_text="echo hello",
            working_directory_path=PROJECT_ROOT,
            environment={},
            timeout_seconds=10.0,
            session_uuid="s1",
        )
        with mock.patch("shutil.which", return_value="/usr/bin/bwrap"):
            contained = c.contain(req)
        self.assertIn("/usr/bin/bwrap", contained.command_text)
        self.assertIn("--unshare-pid", contained.command_text)

    def test_sec07_no_placebo_gates_in_config(self) -> None:
        cfg_doc = json.loads((PROJECT_ROOT / "config" / "config.json").read_text(encoding="utf-8"))
        gate_keys = [
            str(row[1])
            for row in cfg_doc.get("Values", [])
            if len(row) > 1 and str(row[1]).startswith("gate.")
        ]
        self.assertGreater(len(gate_keys), 15)
        corpus = "\n".join(
            p.read_text(encoding="utf-8", errors="replace")
            for p in (PROJECT_ROOT / "agent_core").rglob("*.py")
        )
        missing = [k for k in gate_keys if k not in corpus]
        self.assertEqual(missing, [], f"Placebo gates with zero code readers: {missing}")

    def test_sec08_token_revocation_fifo_eviction_no_clear(self) -> None:
        mgr = HmacCapabilityTokenManager(signing_secret=b"k" * 32, max_revoked_nonces=3)
        mgr.revoke_nonce("n1")
        mgr.revoke_nonce("n2")
        mgr.revoke_nonce("n3")
        mgr.revoke_nonce("n4")
        self.assertNotIn("n1", mgr._revoked_nonces)
        self.assertIn("n2", mgr._revoked_nonces)
        self.assertIn("n3", mgr._revoked_nonces)
        self.assertIn("n4", mgr._revoked_nonces)

    def test_sec10_gatekeeper_redacts_audit_arguments(self) -> None:
        from agent_core.action.lib_bejson_modern_agent_gatekeeper import PolicyConfirmationDispatcher
        tm = HmacCapabilityTokenManager(signing_secret=b"s" * 32)
        gk = DefaultGatekeeper(
            confirmation_dispatcher=PolicyConfirmationDispatcher(auto_approve_up_to="MEDIUM"),
            capability_tokens=tm,
        )
        tok = tm.mint("s1", ("read_file",), ("FILE_SYSTEM", "SHELL"), "HIGH")
        req = ActionRequest(
            session_uuid="s1",
            turn_uuid="t1",
            tool_call=ToolCallRequest(
                call_identifier="c1",
                tool_name="read_file",
                arguments={"path": "a.txt", "api_key": "AIzaSySecretValue1234567890"},
            ),
            workspace_root_path=PROJECT_ROOT,
            working_directory_path=PROJECT_ROOT,
            capability_token=tok,
        )
        assessment = gk.assess(req)
        decision = asyncio.run(gk.authorize(req, assessment))
        self.assertNotIn("AIzaSySecretValue1234567890", decision.sanitized_arguments_json)

    def test_sec11_bejson_tools_digest_protection_and_int_coercion(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            target = Path(td) / "items.105a.bejson"
            ok_bad, _ = create_bejson_file(
                target,
                "TestItem",
                [{"name": "item_row_sha256_digest", "type": "string"}],
            )
            self.assertFalse(ok_bad)

            ok, msg = create_bejson_file(
                target,
                "TestItem",
                [{"name": "qty", "type": "integer"}],
            )
            self.assertTrue(ok, msg)
            ok_a, msg_a = append_bejson_row(target, {"qty": 5})
            self.assertTrue(ok_a, msg_a)
            ok3, _ = set_bejson_cell_value(target, 0, "qty", 3.7)
            self.assertFalse(ok3)

    def test_sec13_sec14_strict_hooks_and_judge_requires_objective_checks(self) -> None:
        sig = inspect.signature(BejsonHookRunner.from_default)
        self.assertIs(sig.parameters["strict_mfdb"].default, True)

        judge = GoalEvaluatorJudge()
        contract = GoalContract(
            goal_id="g1",
            objective_summary="Finish task",
            acceptance_criteria=["tests pass"],
        )
        res = judge.evaluate(
            contract,
            static_results=[],
            probe_results=[],
            agent_reply="Done!",
            agent_claimed_complete=True,
        )
        self.assertNotEqual(res.status, "PASS")

    def test_art04_art05_art08_clean_runtime_state_and_synced_catalog(self) -> None:
        sr = json.loads((PROJECT_ROOT / "db" / "entities" / "session_registry.105.bejson").read_text(encoding="utf-8"))
        si = json.loads((PROJECT_ROOT / "db" / "entities" / "shard_index.105.bejson").read_text(encoding="utf-8"))
        self.assertEqual(len(sr.get("Values", [])), 0)
        self.assertEqual(len(si.get("Values", [])), 0)

        cfg = ModularConfig.from_file(PROJECT_ROOT / "config" / "config.json")
        self.assertTrue(len(cfg.component_fallbacks("provider", "provider_transport")) >= 1)

        cat = json.loads((PROJECT_ROOT / "config" / "engine_catalog.105a.bejson").read_text(encoding="utf-8"))
        for row in cat.get("Values", []):
            if len(row) > 4 and row[3] in ("slot_context_bubble", "slot_job_runner", "slot_mfdb_logs"):
                self.assertNotIn("PlaceholderSlotEngine", str(row[4]))

    def test_fun01_fun02_fun03_fun04_fun05_fun15_fun18_bnd02(self) -> None:
        cfg = ModularConfig.from_file(PROJECT_ROOT / "config" / "config.json")
        self.assertIn("provider", cfg.subsystems)
        self.assertIn("provider_transport", cfg.subsystems["provider"].components)

        router = ComponentRouter(cfg)
        self.assertIsInstance(router.cached_instances, dict)

        ctx = SessionStateContext(
            session_uuid="s1",
            working_directory_path=PROJECT_ROOT,
            environment_variable_map={"A": "1"},
            active_turn_uuid="",
            context_version=7,
            state_enum="IDLE",
            owner_pid=1,
            owner_start_ticks=1,
        )
        self.assertEqual(ctx.expected_version, 7)
        self.assertEqual(ctx.environment, {"A": "1"})

        req = ProviderRequest(session_uuid="s1", messages=(), bubble_rebuilt=True)
        self.assertTrue(req.bubble_rebuilt)

        fake_provider = SimpleNamespace(model_name="old", model_id="old")
        sc = _SlashContext(
            args=["gemini-2.5-flash"],
            orchestrator=None,
            session_uuid="s1",
            config=cfg,
            raw="/model gemini-2.5-flash",
            session_ctx=ctx,
            ws_root=PROJECT_ROOT,
            cwd_path=PROJECT_ROOT,
            gatekeeper=None,
            provider=fake_provider,
        )
        out = _cmd_model(sc)
        self.assertIn("gemini-2.5-flash", out)
        self.assertEqual(fake_provider.model_name, "gemini-2.5-flash")
        self.assertEqual(fake_provider.model_id, "gemini-2.5-flash")

        hud = DesktopTextualHudEngine()
        cmd = hud._parse_input_to_command("hello world")
        self.assertIsNotNone(cmd)
        self.assertEqual(cmd.command_type, "prompt")

        import heartbeat_runner
        self.assertEqual(heartbeat_runner.main(["--autonomous"]), 2)

        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            bin_file = ws / "raw.bin"
            bin_file.write_bytes(b"\xff\xfe\x00\x80abc")
            tctx = ToolExecutionContext(
                action_request=ActionRequest(
                    session_uuid="s1",
                    turn_uuid="t1",
                    tool_call=ToolCallRequest(
                        call_identifier="c1",
                        tool_name="edit_file",
                        arguments={"path": "raw.bin", "old_text": "abc", "new_text": "xyz"},
                    ),
                    workspace_root_path=ws,
                    working_directory_path=ws,
                    capability_token="tok",
                ),
                decision=SimpleNamespace(),
                environment={},
                started_monotonic=0.0,
                gatekeeper=SimpleNamespace(dry_run_mode=False),
                containment=SimpleNamespace(),
                process_supervisor=SimpleNamespace(),
                atomic_writer=SimpleNamespace(),
                default_command_timeout_seconds=10.0,
            )
            res = _handle_edit_file(tctx)
            self.assertEqual(res.exit_code, 1)
            self.assertIn("binary", res.output_text.lower())

        self.assertIs(ENV_SCRUB_SUBSTRINGS, CONST_SUBSTRINGS)


if __name__ == "__main__":
    unittest.main()
