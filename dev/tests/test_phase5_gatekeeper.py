# Domains: [global, python, testing]
"""
test_phase5_gatekeeper.py | Phase 5 Gatekeeper, containment, capability tokens, and confirmation tests (TC_SEC_01..05) | 10102 | 2026-11-17 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
"""
import asyncio
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT_PATH = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT_PATH))
sys.dont_write_bytecode = True

from agent_core import lib_bejson_modern_agent_errors as errors  # noqa: E402
from agent_core.action.lib_bejson_modern_agent_capability_tokens import HmacCapabilityTokenManager  # noqa: E402
from agent_core.action.lib_bejson_modern_agent_containment import DefaultContainment, scrub_environment  # noqa: E402
from agent_core.primitives.lib_bejson_modern_agent_config import ModularConfig  # noqa: E402
from agent_core.registry.lib_bejson_modern_agent_action_composer import compose_action_stack  # noqa: E402
from agent_core.registry.lib_bejson_modern_agent_component_router import ComponentRouter  # noqa: E402
from agent_core.registry.lib_bejson_modern_agent_process_composer import compose_process_stack  # noqa: E402
from agent_core.registry.lib_bejson_modern_agent_storage_composer import compose_storage_stack  # noqa: E402
from agent_core.spi.lib_bejson_modern_agent_interfaces import (  # noqa: E402
    ActionRequest, AuthorizationDecision, CONFIRMATION_APPROVED,
    CONFIRMATION_DECLINED, ProcessRequest, RISK_LEVEL_HIGH, RISK_LEVEL_LOW,
    RISK_LEVEL_MEDIUM, RISK_LEVEL_READ_ONLY, SIDE_EFFECT_READ_ONLY,
    SURFACE_BASH_SHELL, SURFACE_DELEGATED_WORKER, SURFACE_FILE_SYSTEM,
    ToolCallRequest,
)


class Phase5GatekeeperTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp_dir = Path(tempfile.mkdtemp()).resolve()
        self.db_dir = self.temp_dir / "db"
        self.workspace = self.temp_dir / "workspace"
        self.workspace.mkdir(parents=True, exist_ok=True)
        self.config = ModularConfig.from_file()
        self.router = ComponentRouter(self.config)
        self.storage_stack = compose_storage_stack(self.router, self.db_dir)
        self.process_stack = compose_process_stack(self.router, self.storage_stack)
        self.action_stack = compose_action_stack(self.router, self.storage_stack, self.process_stack)
        self.gatekeeper = self.action_stack.gatekeeper
        self.executor = self.action_stack.tool_executor

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _action(self, tool_name: str, arguments: dict, token: str = "") -> ActionRequest:
        return ActionRequest(
            session_uuid="sess-1",
            turn_uuid="turn-1",
            tool_call=ToolCallRequest(call_identifier="call-1", tool_name=tool_name, arguments=arguments),
            workspace_root_path=self.workspace,
            working_directory_path=self.workspace,
            capability_token=token,
        )

    async def test_tc_sec_01_bypass_detected_without_fresh_authorization(self):
        """Executing without authorize() or reusing a consumed decision raises E_AGENT_GATE_BYPASS (563)."""
        req = self._action("bash", {"command": "echo hello"})
        assessment = self.gatekeeper.assess(req)
        forged_decision = AuthorizationDecision(
            decision_identifier="dec_forged",
            allowed=True,
            assessment=assessment,
            confirmation_status_enum="NOT_REQUIRED",
            sanitized_arguments_json="{}",
        )
        with self.assertRaises(errors.AgentError) as caught_forged:
            await self.executor.execute(req, forged_decision, {"PATH": os.environ.get("PATH", "")})
        self.assertEqual(caught_forged.exception.code, errors.E_AGENT_GATE_BYPASS)

        # Real decision works once, then fails on replay
        real_decision = await self.gatekeeper.authorize(req, assessment)
        res = await self.executor.execute(req, real_decision, {"PATH": os.environ.get("PATH", "")})
        self.assertEqual(res.exit_code, 0)
        self.assertEqual(res.output_text.strip(), "hello")

        with self.assertRaises(errors.AgentError) as caught_replay:
            await self.executor.execute(req, real_decision, {"PATH": os.environ.get("PATH", "")})
        self.assertEqual(caught_replay.exception.code, errors.E_AGENT_GATE_BYPASS)

    async def test_tc_sec_02_symlink_and_traversal_confinement(self):
        """Paths or symlinks escaping workspace_root_path raise E_AGENT_PATH_CONFINEMENT_VIOLATION (567)."""
        outside_file = self.temp_dir / "outside_secret.txt"
        outside_file.write_text("top-secret", encoding="utf-8")
        escape_link = self.workspace / "escape_link.txt"
        escape_link.symlink_to(outside_file)

        # Direct traversal
        with self.assertRaises(errors.AgentError) as c_trav:
            self.gatekeeper.assess(self._action("read_file", {"path": "../outside_secret.txt"}))
        self.assertEqual(c_trav.exception.code, errors.E_AGENT_PATH_CONFINEMENT_VIOLATION)

        # Symlink escape
        with self.assertRaises(errors.AgentError) as c_sym:
            self.gatekeeper.assess(self._action("read_file", {"path": "escape_link.txt"}))
        self.assertEqual(c_sym.exception.code, errors.E_AGENT_PATH_CONFINEMENT_VIOLATION)

        # Bash command referencing absolute path outside workspace
        with self.assertRaises(errors.AgentError) as c_bash:
            self.gatekeeper.assess(self._action("bash", {"command": f"cat {outside_file}"}))
        self.assertEqual(c_bash.exception.code, errors.E_AGENT_PATH_CONFINEMENT_VIOLATION)

    async def test_tc_sec_03_denylist_and_risk_classification(self):
        """Denied executables/patterns are rejected with E_AGENT_GATEKEEPER_DENIED (561)."""
        ro_req = self._action("bash", {"command": "ls -la"})
        ro_assess = self.gatekeeper.assess(ro_req)
        self.assertEqual(ro_assess.risk_level_enum, RISK_LEVEL_READ_ONLY)
        self.assertEqual(ro_assess.side_effect_class_enum, SIDE_EFFECT_READ_ONLY)

        sudo_req = self._action("bash", {"command": "sudo id"})
        sudo_assess = self.gatekeeper.assess(sudo_req)
        self.assertTrue(sudo_assess.denied)
        with self.assertRaises(errors.AgentError) as c_sudo:
            await self.gatekeeper.authorize(sudo_req, sudo_assess)
        self.assertEqual(c_sudo.exception.code, errors.E_AGENT_GATEKEEPER_DENIED)

    async def test_tc_sec_04_confirmation_approve_decline_and_timeout(self):
        """High-risk actions invoke ConfirmationDispatcher when above auto-approve threshold."""
        cfg = self.config.with_overrides(
            gatekeeper_auto_approve_up_to=RISK_LEVEL_MEDIUM,
            gatekeeper_require_confirmation_from=RISK_LEVEL_HIGH,
            gatekeeper_confirmation_timeout_seconds=0.1,
        )

        async def decline_cb(_req, _assess):
            return CONFIRMATION_DECLINED

        stack_decline = compose_action_stack(
            ComponentRouter(cfg), self.storage_stack, self.process_stack, decision_callback=decline_cb
        )
        mut_req = self._action("bash", {"command": "mkdir subdir"})
        assess = stack_decline.gatekeeper.assess(mut_req)
        self.assertEqual(assess.risk_level_enum, RISK_LEVEL_HIGH)
        with self.assertRaises(errors.AgentError) as c_dec:
            await stack_decline.gatekeeper.authorize(mut_req, assess)
        self.assertEqual(c_dec.exception.code, errors.E_AGENT_CONFIRMATION_DECLINED)

        async def slow_cb(_req, _assess):
            await asyncio.sleep(0.5)
            return CONFIRMATION_APPROVED

        stack_timeout = compose_action_stack(
            ComponentRouter(cfg), self.storage_stack, self.process_stack, decision_callback=slow_cb
        )
        with self.assertRaises(errors.AgentError) as c_time:
            await stack_timeout.gatekeeper.authorize(mut_req, assess)
        self.assertEqual(c_time.exception.code, errors.E_AGENT_CONFIRMATION_DECLINED)

    async def test_tc_sec_05_capability_tokens_and_attenuation(self):
        """Capability tokens verify HMAC, enforce attenuation, and block privilege escalation."""
        mgr = HmacCapabilityTokenManager(b"fixed-test-secret-32-bytes-long!")
        parent_tok = mgr.mint(
            session_uuid="sess-1",
            allowed_tools=["read_file", "list_directory"],
            allowed_surfaces=[SURFACE_FILE_SYSTEM],
            maximum_risk_level=RISK_LEVEL_LOW,
            lifetime_seconds=60,
        )
        child_tok = mgr.mint(
            session_uuid="sess-1",
            allowed_tools=["read_file"],
            allowed_surfaces=[SURFACE_FILE_SYSTEM],
            maximum_risk_level=RISK_LEVEL_READ_ONLY,
            lifetime_seconds=30,
            parent_token=parent_tok,
        )
        claims = mgr.verify(child_tok)
        self.assertEqual(claims["allowed_tools"], ["read_file"])

        # Attempting to widen tools or risk beyond parent raises E_AGENT_DELEGATION_ESCALATION (562)
        with self.assertRaises(errors.AgentError) as c_widen:
            mgr.mint("sess-1", ["bash"], [SURFACE_BASH_SHELL], RISK_LEVEL_HIGH, 30, parent_token=parent_tok)
        self.assertEqual(c_widen.exception.code, errors.E_AGENT_DELEGATION_ESCALATION)

        # Non-delegable surface rejected
        with self.assertRaises(errors.AgentError) as c_nondeleg:
            mgr.mint("sess-1", ["bash"], [SURFACE_DELEGATED_WORKER], RISK_LEVEL_LOW, 30)
        self.assertEqual(c_nondeleg.exception.code, errors.E_AGENT_DELEGATION_ESCALATION)

        # Tampered signature raises E_AGENT_CAPABILITY_TOKEN_INVALID (564)
        with self.assertRaises(errors.AgentError) as c_tamper:
            mgr.verify(child_tok[:-4] + "0000")
        self.assertEqual(c_tamper.exception.code, errors.E_AGENT_CAPABILITY_TOKEN_INVALID)

        # Gatekeeper rejects action exceeding token scope
        stack = compose_action_stack(
            ComponentRouter(self.config), self.storage_stack, self.process_stack,
            signing_secret=b"fixed-test-secret-32-bytes-long!",
        )
        disallowed_req = self._action("write_file", {"path": "a.txt", "content": "hi"}, token=child_tok)
        disallowed_assess = stack.gatekeeper.assess(disallowed_req)
        with self.assertRaises(errors.AgentError) as c_gate_esc:
            await stack.gatekeeper.authorize(disallowed_req, disallowed_assess)
        self.assertEqual(c_gate_esc.exception.code, errors.E_AGENT_DELEGATION_ESCALATION)

    def test_containment_scrubs_secrets_and_checks_sandbox(self):
        dirty_env = {
            "PATH": "/usr/bin",
            "HOME": "/tmp",
            "GEMINI_KEY_1": "super-secret",
            "MY_SECRET_TOKEN": "hidden",
            "SECUREENV_FILE": "/path/to/vault",
            "NORMAL_VAR": "kept",
        }
        cleaned = scrub_environment(dirty_env)
        self.assertEqual(cleaned, {"PATH": "/usr/bin", "HOME": "/tmp", "NORMAL_VAR": "kept"})

        strict_containment = DefaultContainment(require_namespace_sandbox=True, sandbox_binary="nonexistent_sandbox_bin_xyz")
        with self.assertRaises(errors.AgentError) as c_sbx:
            strict_containment.contain(ProcessRequest("true", self.workspace, dirty_env))
        self.assertEqual(c_sbx.exception.code, errors.E_AGENT_CONTAINMENT_UNAVAILABLE)


if __name__ == "__main__":
    unittest.main()
