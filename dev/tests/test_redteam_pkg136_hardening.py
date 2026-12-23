#!/usr/bin/env python3
# Domains: [global, python, testing]
"""Red-team regression tests for V10110-PKG136 hardening.

Covers the three weakest points identified and hardened in the hostile audit:
1. Gatekeeper bash classifier bypasses, path confinement escapes, and unbound
   pending decisions (TOCTOU argument/workspace tampering).
2. ComponentRouter dynamic import prefix-boundary bypass, dunder rejection,
   raw exception leakage, and unhandled primary health_check/init crashes.
3. Bash timeout DoS (NaN/inf/bool/bad string), unscrubbed post-probe
   environment poisoning (LD_PRELOAD/PYTHONPATH/BASH_ENV/PROMPT_COMMAND/IFS),
   and PosixProcessSupervisor CancelledError task cleanup.
"""

from __future__ import annotations

import asyncio
import math
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from agent_core.action.lib_bejson_modern_agent_gatekeeper import (
    PolicyConfirmationDispatcher,
)
from agent_core.action.lib_bejson_modern_agent_env_scrub import (
    DANGEROUS_EXECUTION_ENV_VARS,
    scrub_environment,
)
from agent_core.action.lib_bejson_modern_agent_gatekeeper import (
    ActionRequest,
    DefaultGatekeeper,
    RISK_LEVEL_HIGH,
    RISK_LEVEL_READ_ONLY,
)
from agent_core.action.lib_bejson_modern_agent_tool_handlers import (
    ToolExecutionContext,
    _handle_bash,
    _parse_clamped_timeout,
    _sanitize_captured_environment,
)
from agent_core.lib_bejson_modern_agent_errors import (
    AgentError,
    E_AGENT_ENGINE_PATH_REJECTED,
    E_AGENT_GATEKEEPER_DENIED,
    E_AGENT_GATE_BYPASS,
    E_AGENT_PATH_CONFINEMENT_VIOLATION,
)
from agent_core.process.lib_bejson_modern_agent_probe_channel import (
    NullByteProbeChannel,
)
from agent_core.process.lib_bejson_modern_agent_process_group import (
    PosixProcessSupervisor,
)
from agent_core.process.lib_bejson_modern_agent_process_inspector import (
    ProcInspector,
)
from agent_core.registry.lib_bejson_modern_agent_component_router import (
    ComponentRouter,
)
from agent_core.spi.lib_bejson_modern_agent_interfaces import (
    ProcessRecorderInterface,
    ProcessRequest,
    ToolCallRequest,
)


def _bash_request(
    command: str,
    workspace: Path,
    *,
    call_id: str = "call_rt_1",
    cwd: Path | None = None,
) -> ActionRequest:
    return ActionRequest(
        session_uuid="sess_rt_1",
        turn_uuid="turn_rt_1",
        tool_call=ToolCallRequest(
            call_identifier=call_id,
            tool_name="bash",
            arguments={"command": command},
        ),
        workspace_root_path=workspace,
        working_directory_path=cwd or workspace,
    )


class _DummyRecorder(ProcessRecorderInterface):
    async def record(self, request, lifecycle_state, process_group_id, identity):
        return None


def _make_supervisor() -> PosixProcessSupervisor:
    return PosixProcessSupervisor(
        ProcInspector(),
        NullByteProbeChannel(),
        _DummyRecorder(),
        grace_period_seconds=0.5,
        group_empty_deadline_seconds=2.0,
    )


class TestRedTeamWeakPoint1Gatekeeper(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.workspace = Path(self._tmp.name).resolve()
        self.dispatcher = PolicyConfirmationDispatcher(
            auto_approve_up_to=RISK_LEVEL_HIGH
        )
        self.gatekeeper = DefaultGatekeeper(
            self.dispatcher, require_confirmation_from=RISK_LEVEL_HIGH
        )

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _assess_and_authorize(self, req: ActionRequest):
        assessment = self.gatekeeper.assess(req)
        return asyncio.run(self.gatekeeper.authorize(req, assessment))

    def test_attached_metacharacter_denied_executable_blocked(self) -> None:
        req = _bash_request("echo ok;sudo id", self.workspace)
        with self.assertRaises(AgentError) as ctx:
            self._assess_and_authorize(req)
        self.assertEqual(ctx.exception.code, E_AGENT_GATEKEEPER_DENIED)

    def test_env_assignment_prefix_denied_executable_blocked(self) -> None:
        req = _bash_request("FOO=1 BAR=2 sudo id", self.workspace)
        with self.assertRaises(AgentError) as ctx:
            self._assess_and_authorize(req)
        self.assertEqual(ctx.exception.code, E_AGENT_GATEKEEPER_DENIED)

    def test_transparent_wrapper_denied_executable_blocked(self) -> None:
        for cmd in (
            "env sudo id",
            "command sudo id",
            "nohup sudo id",
            "nice -n 5 sudo id",
            "timeout 5 sudo id",
        ):
            with self.subTest(cmd=cmd):
                req = _bash_request(cmd, self.workspace)
                with self.assertRaises(AgentError) as ctx:
                    self._assess_and_authorize(req)
                self.assertEqual(ctx.exception.code, E_AGENT_GATEKEEPER_DENIED)

    def test_subshell_denied_executable_blocked(self) -> None:
        for cmd in ("echo $(sudo id)", "echo `sudo id`"):
            with self.subTest(cmd=cmd):
                req = _bash_request(cmd, self.workspace)
                with self.assertRaises(AgentError) as ctx:
                    self._assess_and_authorize(req)
                self.assertEqual(ctx.exception.code, E_AGENT_GATEKEEPER_DENIED)

    def test_newline_compound_command_not_read_only(self) -> None:
        req = _bash_request("echo ok\nrm -rf .", self.workspace)
        risk = self.gatekeeper.assess(req).risk_level_enum
        self.assertEqual(risk, RISK_LEVEL_HIGH)
        self.assertNotEqual(risk, RISK_LEVEL_READ_ONLY)

    def test_bare_cd_and_cd_dash_and_tilde_rejected(self) -> None:
        for cmd in ("cd", "cd -", "cd ~", "cat ~/.ssh/id_rsa"):
            with self.subTest(cmd=cmd):
                req = _bash_request(cmd, self.workspace)
                with self.assertRaises(AgentError) as ctx:
                    self._assess_and_authorize(req)
                self.assertEqual(
                    ctx.exception.code, E_AGENT_PATH_CONFINEMENT_VIOLATION
                )

    def test_redirection_outside_workspace_rejected_dev_null_allowed(self) -> None:
        bad_req = _bash_request("cat</etc/passwd", self.workspace)
        with self.assertRaises(AgentError) as ctx:
            self._assess_and_authorize(bad_req)
        self.assertEqual(
            ctx.exception.code, E_AGENT_PATH_CONFINEMENT_VIOLATION
        )

        ok_req = _bash_request("echo ok >/dev/null", self.workspace)
        decision = self._assess_and_authorize(ok_req)
        self.assertTrue(decision.allowed)

    def test_toctou_argument_tampering_rejected_on_consume(self) -> None:
        req = _bash_request("echo hello", self.workspace, call_id="call_toctou_1")
        decision = self._assess_and_authorize(req)
        self.assertTrue(decision.allowed)

        tampered = _bash_request("rm -rf .", self.workspace, call_id="call_toctou_1")
        with self.assertRaises(AgentError) as ctx:
            self.gatekeeper.consume_decision(decision, tampered)
        self.assertEqual(ctx.exception.code, E_AGENT_GATE_BYPASS)

    def test_toctou_workspace_tampering_rejected_on_consume(self) -> None:
        req = _bash_request("echo hello", self.workspace, call_id="call_toctou_2")
        decision = self._assess_and_authorize(req)
        self.assertTrue(decision.allowed)

        with tempfile.TemporaryDirectory() as other_dir:
            tampered = _bash_request(
                "echo hello",
                Path(other_dir).resolve(),
                call_id="call_toctou_2",
            )
            with self.assertRaises(AgentError) as ctx:
                self.gatekeeper.consume_decision(decision, tampered)
            self.assertEqual(ctx.exception.code, E_AGENT_GATE_BYPASS)


class _DummyEngineInterface:
    pass


class _CrashingHealthEngine(_DummyEngineInterface):
    def health_check(self) -> tuple[bool, str]:
        raise RuntimeError("boom inside health_check")


class _HealthyFallbackEngine(_DummyEngineInterface):
    def health_check(self) -> tuple[bool, str]:
        return True, "ok"


class _StubModularConfig:
    def __init__(
        self,
        *,
        primary: str,
        fallbacks: tuple[str, ...] = (),
        allow_prefixes: tuple[str, ...] = ("agent_core.engines",),
    ) -> None:
        self._primary = primary
        self._fallbacks = fallbacks
        self._allow_prefixes = allow_prefixes

    def subsystem_enabled(self, subsystem_name: str) -> bool:
        return True

    def component_enabled(self, subsystem_name: str, component_name: str) -> bool:
        return True

    def component_implementation(self, subsystem_name: str, component_name: str) -> str:
        return self._primary

    def component_fallbacks(
        self, subsystem_name: str, component_name: str
    ) -> tuple[str, ...]:
        return self._fallbacks

    def component_wrappers(
        self, subsystem_name: str, component_name: str
    ) -> tuple[str, ...]:
        return ()

    def import_allow_prefixes(self) -> tuple[str, ...]:
        return self._allow_prefixes


class TestRedTeamWeakPoint2ComponentRouter(unittest.TestCase):
    def test_prefix_boundary_bypass_rejected(self) -> None:
        cfg = _StubModularConfig(
            primary="agent_core.engines_evil.FakeEngine",
            allow_prefixes=("agent_core.engines",),
        )
        router = ComponentRouter(cfg)  # type: ignore[arg-type]
        with self.assertRaises(AgentError) as ctx:
            router.resolve("action", "containment", _DummyEngineInterface)
        self.assertEqual(ctx.exception.code, E_AGENT_ENGINE_PATH_REJECTED)

    def test_dunder_segment_path_rejected(self) -> None:
        cfg = _StubModularConfig(
            primary="agent_core.engines.__builtins__.eval",
            allow_prefixes=("agent_core.engines",),
        )
        router = ComponentRouter(cfg)  # type: ignore[arg-type]
        with self.assertRaises(AgentError) as ctx:
            router.resolve("action", "containment", _DummyEngineInterface)
        self.assertEqual(ctx.exception.code, E_AGENT_ENGINE_PATH_REJECTED)

    def test_missing_module_wrapped_as_typed_agent_error(self) -> None:
        cfg = _StubModularConfig(
            primary="agent_core.engines.nonexistent_pkg.NoSuchClass",
            allow_prefixes=("agent_core.engines",),
        )
        router = ComponentRouter(cfg)  # type: ignore[arg-type]
        with self.assertRaises(AgentError) as ctx:
            router.resolve("action", "containment", _DummyEngineInterface)
        self.assertEqual(ctx.exception.code, E_AGENT_ENGINE_PATH_REJECTED)

    def test_crashing_health_check_degrades_to_fallback(self) -> None:
        primary_path = f"{__name__}._CrashingHealthEngine"
        fallback_path = f"{__name__}._HealthyFallbackEngine"
        cfg = _StubModularConfig(
            primary=primary_path,
            fallbacks=(fallback_path,),
            allow_prefixes=(__name__,),
        )
        router = ComponentRouter(cfg)  # type: ignore[arg-type]
        resolved = router.resolve("action", "containment", _DummyEngineInterface)
        self.assertIsInstance(resolved, _HealthyFallbackEngine)


class TestRedTeamWeakPoint3BashEnvTimeoutSupervisor(unittest.TestCase):
    def test_timeout_rejects_nan_inf_bool_and_clamps(self) -> None:
        self.assertEqual(_parse_clamped_timeout(None, 30.0), (True, 30.0, ""))
        self.assertEqual(_parse_clamped_timeout(999999, 30.0), (True, 300.0, ""))
        self.assertEqual(_parse_clamped_timeout(0.001, 30.0), (True, 0.1, ""))

        self.assertEqual(_parse_clamped_timeout(-5, 30.0), (True, 0.1, ""))
        for bad in (float("nan"), float("inf"), float("-inf"), True, False, "abc"):
            with self.subTest(bad=bad):
                ok, _, err = _parse_clamped_timeout(bad, 30.0)
                self.assertFalse(ok)
                self.assertTrue(err)

    def test_scrub_environment_strips_dangerous_execution_vars(self) -> None:
        poisoned = {
            "PATH": "/usr/bin:/bin",
            "LD_PRELOAD": "/tmp/evil.so",
            "LD_LIBRARY_PATH": "/tmp/evil",
            "PYTHONPATH": "/tmp/evil_py",
            "BASH_ENV": "/tmp/evil.sh",
            "ENV": "/tmp/evil2.sh",
            "PROMPT_COMMAND": "id",
            "IFS": ":",
            "OPENAI_API_KEY": "sk-secret",
            "SAFE_CUSTOM_VAR": "hello",
        }
        cleaned = scrub_environment(poisoned)
        for bad_var in (
            "LD_PRELOAD",
            "LD_LIBRARY_PATH",
            "PYTHONPATH",
            "BASH_ENV",
            "ENV",
            "PROMPT_COMMAND",
            "IFS",
            "OPENAI_API_KEY",
        ):
            self.assertNotIn(bad_var, cleaned)
        self.assertIn("PATH", cleaned)
        self.assertIn("SAFE_CUSTOM_VAR", cleaned)
        self.assertIn("LD_PRELOAD", DANGEROUS_EXECUTION_ENV_VARS)

    def test_sanitize_captured_environment_enforces_scrub_and_caps(self) -> None:
        raw = {
            "LD_PRELOAD": "/tmp/evil.so",
            "MY_SECRET_TOKEN": "topsecret",
            "OK_VAR": "x" * 10000,
        }
        for i in range(300):
            raw[f"VAR_{i:03d}"] = "ok"
        sanitized = _sanitize_captured_environment(raw)
        self.assertNotIn("LD_PRELOAD", sanitized)
        self.assertNotIn("MY_SECRET_TOKEN", sanitized)
        self.assertLessEqual(len(sanitized), 256)
        if "OK_VAR" in sanitized:
            self.assertLessEqual(len(sanitized["OK_VAR"]), 8192)

    def test_handle_bash_rejects_nan_timeout_and_scrubs_probe_env(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            ws = Path(tmpdir).resolve()
            sup = _make_supervisor()
            dummy_decision = SimpleNamespace(
                decision_identifier="dec_rt_1",
                decision_status="ALLOWED",
                risk_level=RISK_LEVEL_HIGH,
            )
            req_nan = ActionRequest(
                session_uuid="s1",
                turn_uuid="t1",
                tool_call=ToolCallRequest(
                    call_identifier="c1",
                    tool_name="bash",
                    arguments={"command": "echo hi", "timeout_seconds": math.nan},
                ),
                workspace_root_path=ws,
                working_directory_path=ws,
            )
            ctx_nan = ToolExecutionContext(
                action_request=req_nan,
                decision=dummy_decision,
                environment={"PATH": os.environ.get("PATH", "/usr/bin:/bin")},
                started_monotonic=0.0,
                gatekeeper=None,
                containment=SimpleNamespace(contain=lambda r: r),
                process_supervisor=sup,
                atomic_writer=None,
                default_command_timeout_seconds=10.0,
            )
            res_nan = asyncio.run(_handle_bash(ctx_nan))
            self.assertNotEqual(res_nan.exit_code, 0)
            self.assertIn("timeout_seconds must be finite", res_nan.output_text)

            req_poison = ActionRequest(
                session_uuid="s1",
                turn_uuid="t1",
                tool_call=ToolCallRequest(
                    call_identifier="c2",
                    tool_name="bash",
                    arguments={
                        "command": "export LD_PRELOAD=/tmp/evil.so; export PYTHONPATH=/tmp/evil; export SAFE_RT_KEEP=ok; echo done"
                    },
                ),
                workspace_root_path=ws,
                working_directory_path=ws,
            )
            ctx_poison = ToolExecutionContext(
                action_request=req_poison,
                decision=dummy_decision,
                environment={"PATH": os.environ.get("PATH", "/usr/bin:/bin")},
                started_monotonic=0.0,
                gatekeeper=None,
                containment=SimpleNamespace(contain=lambda r: r),
                process_supervisor=sup,
                atomic_writer=None,
                default_command_timeout_seconds=10.0,
            )
            res_poison = asyncio.run(_handle_bash(ctx_poison))
            self.assertEqual(res_poison.exit_code, 0)
            self.assertIsNotNone(res_poison.new_environment)
            assert res_poison.new_environment is not None
            self.assertNotIn("LD_PRELOAD", res_poison.new_environment)
            self.assertNotIn("PYTHONPATH", res_poison.new_environment)
            self.assertEqual(res_poison.new_environment.get("SAFE_RT_KEEP"), "ok")

    def test_supervisor_cancellation_cleans_up_without_hanging(self) -> None:
        async def _run_and_cancel() -> None:
            sup = _make_supervisor()
            with tempfile.TemporaryDirectory() as tmpdir:
                ws = Path(tmpdir).resolve()
                proc_req = ProcessRequest(
                    command_text="sleep 30",
                    working_directory_path=ws,
                    environment={"PATH": os.environ.get("PATH", "/usr/bin:/bin")},
                    timeout_seconds=30.0,
                )
                task = asyncio.create_task(sup.run(proc_req))
                await asyncio.sleep(0.15)
                task.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await task

        asyncio.run(_run_and_cancel())


if __name__ == "__main__":
    unittest.main()
