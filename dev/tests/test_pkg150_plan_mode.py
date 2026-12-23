# Domains: [global, python, testing]
"""
test_pkg150_plan_mode.py | Verification suite for PKG150 Plan Mode (/plan), explicit default-mutating is_read_only ToolDeclaration flag, and declarative BEJSON 105a lifecycle hook system | 10110 | 2026-12-21 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | 8c4e1b92-3d7a-4f10-a95e-2b6c4d8e1a33
"""
from __future__ import annotations

import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from typing import Any

from agent_core.action.lib_bejson_modern_agent_gatekeeper import (
    ACTIVE_PLAN_REL_PATH,
    READ_ONLY_FS_TOOLS,
    DefaultGatekeeper,
    PolicyConfirmationDispatcher,
)
from agent_core.action.lib_bejson_modern_agent_hook_runner import (
    DEFAULT_HOOKS_CONFIG_PATH,
    HOOK_EVENT_POST_TOOL_USE,
    HOOK_EVENT_PRE_TOOL_USE,
    HOOK_FAIL_MODE_BLOCK,
    HOOK_FAIL_MODE_FEEDBACK,
    BejsonHookRunner,
    HookDefinition,
    load_hooks_from_bejson,
    save_hooks_to_bejson,
)
from agent_core.action.lib_bejson_modern_agent_tool_schemas import BUILTIN_TOOL_DECLARATIONS
from agent_core.hud.lib_bejson_modern_agent_slash_commands import (
    execute_operator_slash_action,
    parse_operator_slash_command,
)
from agent_core.lib_bejson_modern_agent_errors import AgentError
from agent_core.spi.lib_bejson_modern_agent_interfaces import (
    ActionRequest,
    ToolCallRequest,
    ToolDeclaration,
)


def _req(ws: Path, tool_name: str, arguments: dict[str, Any]) -> ActionRequest:
    return ActionRequest(
        session_uuid="sess-plan-1",
        turn_uuid="turn-1",
        tool_call=ToolCallRequest(
            call_identifier="call-1",
            tool_name=tool_name,
            arguments=arguments,
        ),
        workspace_root_path=ws,
        working_directory_path=ws,
        capability_token="",
    )


class _FakeOrch:
    def __init__(self, ws: Path, gk: DefaultGatekeeper) -> None:
        self._ws = ws
        self.gatekeeper = gk
        self.provider_transport = None

    def workspace_for_session(self, session_uuid: str) -> Path:
        return self._ws


class Pkg150PlanModeAndHooksTests(unittest.TestCase):
    def test_01_tool_declaration_default_mutating_and_read_only_parity(self) -> None:
        default_decl = ToolDeclaration(
            tool_name="custom_tool",
            description_text="Custom tool without explicit flag",
            parameters_schema={"type": "object"},
        )
        self.assertFalse(default_decl.is_read_only)

        flagged_read_only = {d.tool_name for d in BUILTIN_TOOL_DECLARATIONS if d.is_read_only}
        self.assertEqual(flagged_read_only, set(READ_ONLY_FS_TOOLS))
        self.assertEqual(len(flagged_read_only), 16)
        self.assertEqual(len(BUILTIN_TOOL_DECLARATIONS) - len(flagged_read_only), 18)

    def test_02_gatekeeper_plan_mode_enforces_read_only_plus_active_plan_only(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td).resolve()
            (ws / "src").mkdir()
            (ws / "src" / "app.py").write_text("print('hi')\n", encoding="utf-8")
            (ws / "dev").mkdir()

            gk = DefaultGatekeeper(PolicyConfirmationDispatcher(), plan_mode=True)

            # Read-only FS tool and read-only bash are allowed
            self.assertFalse(gk.assess(_req(ws, "read_file", {"path": "src/app.py"})).denied)
            self.assertFalse(gk.assess(_req(ws, "list_directory", {"path": "."})).denied)
            self.assertFalse(gk.assess(_req(ws, "bash", {"command": "ls -la"})).denied)

            # Writes exclusively to dev/active_plan.md (and make_dir on dev) are allowed
            self.assertFalse(
                gk.assess(_req(ws, "write_file", {"path": "dev/active_plan.md", "content": "# Plan"})).denied
            )
            self.assertFalse(
                gk.assess(_req(ws, "edit_file", {"path": "dev/active_plan.md", "old_text": "a", "new_text": "b"})).denied
            )
            self.assertFalse(
                gk.assess(_req(ws, "append_file", {"path": "dev/active_plan.md", "content": "\n- step 2"})).denied
            )
            self.assertFalse(gk.assess(_req(ws, "make_dir", {"path": "dev"})).denied)

            # All other mutations are denied fail-closed
            for tool_name, args in (
                ("write_file", {"path": "src/app.py", "content": "x = 1"}),
                ("write_file", {"path": "dev/other.md", "content": "nope"}),
                ("delete_file", {"path": "dev/active_plan.md"}),
                ("make_dir", {"path": "src/new_pkg"}),
                ("copy_file", {"source": "src/app.py", "destination": "dev/active_plan.md"}),
                ("move_file", {"source": "src/app.py", "destination": "src/app2.py"}),
                ("checkpoint", {"label": "cp1"}),
                ("bejson_create", {"path": "data/test.105a.bejson", "record_type": "Row", "fields": []}),
                ("bash", {"command": "touch hacked.txt"}),
            ):
                assessment = gk.assess(_req(ws, tool_name, args))
                self.assertTrue(assessment.denied, f"{tool_name}({args}) should be denied in PLAN_ONLY mode")
                self.assertIn("PLAN_ONLY", assessment.reason_text)

            # Disabling plan mode unlocks mutations
            self.assertFalse(gk.set_plan_mode(False))
            self.assertFalse(gk.assess(_req(ws, "write_file", {"path": "src/app.py", "content": "x = 2"})).denied)

    def test_03_slash_plan_lifecycle_on_status_show_approve_off(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td).resolve()
            gk = DefaultGatekeeper(PolicyConfirmationDispatcher(), plan_mode=False)
            orch = _FakeOrch(ws, gk)

            parsed = parse_operator_slash_command("/plan on")
            self.assertIsNotNone(parsed)
            self.assertEqual(parsed.command_type, "slash_action")
            self.assertEqual(parsed.payload, {"name": "plan", "args": ["on"]})

            out_on = execute_operator_slash_action("plan", ["on"], orchestrator=orch, session_uuid="sess-plan-1")
            self.assertTrue(gk.plan_mode)
            self.assertIn("PLAN_ONLY", out_on)

            status_out = execute_operator_slash_action("status", [], orchestrator=orch, session_uuid="sess-plan-1")
            self.assertIn("plan_mode=ON", status_out)

            plan_status = execute_operator_slash_action("plan", ["status"], orchestrator=orch, session_uuid="sess-plan-1")
            self.assertIn("ON (PLAN_ONLY)", plan_status)
            self.assertIn("not yet created", plan_status)

            # Write active plan and verify /plan show + /plan approve
            plan_file = ws / ACTIVE_PLAN_REL_PATH
            plan_file.parent.mkdir(parents=True, exist_ok=True)
            plan_file.write_text("# Implementation Plan\n1. Inspect\n2. Patch\n", encoding="utf-8")

            shown = execute_operator_slash_action("plan", ["show"], orchestrator=orch, session_uuid="sess-plan-1")
            self.assertIn("# Implementation Plan", shown)

            approved = execute_operator_slash_action("plan", ["approve"], orchestrator=orch, session_uuid="sess-plan-1")
            self.assertFalse(gk.plan_mode)
            self.assertIn("approved", approved)
            self.assertIn("plan_mode -> OFF", approved)

    def test_04_bejson_105a_hooks_config_validation_and_roundtrip(self) -> None:
        self.assertTrue(DEFAULT_HOOKS_CONFIG_PATH.is_file())
        raw = json.loads(DEFAULT_HOOKS_CONFIG_PATH.read_text(encoding="utf-8"))
        self.assertEqual(raw.get("Format"), "BEJSON")
        self.assertEqual(raw.get("Format_Version"), "105a")
        loaded = load_hooks_from_bejson(DEFAULT_HOOKS_CONFIG_PATH)
        self.assertGreaterEqual(len(loaded), 4)

        hooks_out = execute_operator_slash_action("hooks", [])
        self.assertIn("hook_post_python_syntax", hooks_out)
        self.assertIn("PostToolUse", hooks_out)

        # Reject non-105a legacy hook schema fail-closed
        with tempfile.TemporaryDirectory() as td:
            bad_path = Path(td) / "legacy.104a.bejson"
            bad_path.write_text(json.dumps({
                "Format": "BEJSON",
                "Format_Version": "104a",
                "Format_Creator": "Elton Boehnen",
                "Records_Type": ["LifecycleHook"],
                "Fields": [{"name": "hook_id", "type": "string"}],
                "Values": [["h1"]],
            }), encoding="utf-8")
            with self.assertRaises(AgentError):
                load_hooks_from_bejson(bad_path)

    def test_05_bejson_hook_runner_pre_block_post_feedback_and_timeout_reaping(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td).resolve()
            hooks_file = ws / "hooks.105a.bejson"
            save_hooks_to_bejson(
                hooks_file,
                [
                    HookDefinition(
                        hook_id="block_delete",
                        event_name=HOOK_EVENT_PRE_TOOL_USE,
                        matcher="delete_file",
                        command="echo 'policy blocked delete' >&2; exit 2",
                        timeout_seconds=5.0,
                        enabled=True,
                        fail_mode=HOOK_FAIL_MODE_BLOCK,
                    ),
                    HookDefinition(
                        hook_id="lint_feedback",
                        event_name=HOOK_EVENT_POST_TOOL_USE,
                        matcher="write_file,edit_file",
                        command='echo "checked $MODERN_AGENT_TARGET_PATH"',
                        timeout_seconds=5.0,
                        enabled=True,
                        fail_mode=HOOK_FAIL_MODE_FEEDBACK,
                    ),
                    HookDefinition(
                        hook_id="slow_timeout",
                        event_name=HOOK_EVENT_POST_TOOL_USE,
                        matcher="bash",
                        command="sleep 5",
                        timeout_seconds=0.25,
                        enabled=True,
                        fail_mode=HOOK_FAIL_MODE_FEEDBACK,
                    ),
                ],
            )
            runner = BejsonHookRunner.from_file(hooks_file)

            async def _run() -> None:
                pre_res = await runner.run_event(
                    HOOK_EVENT_PRE_TOOL_USE, workspace_root=ws, tool_name="delete_file"
                )
                self.assertTrue(pre_res.blocked)
                self.assertIn("policy blocked delete", pre_res.block_reason)

                post_res = await runner.run_event(
                    HOOK_EVENT_POST_TOOL_USE,
                    workspace_root=ws,
                    tool_name="write_file",
                    env_extras={"MODERN_AGENT_TARGET_PATH": "src/demo.py"},
                )
                self.assertFalse(post_res.blocked)
                self.assertTrue(any("checked src/demo.py" in line for line in post_res.feedback_lines))

                to_res = await runner.run_event(
                    HOOK_EVENT_POST_TOOL_USE, workspace_root=ws, tool_name="bash"
                )
                self.assertEqual(len(to_res.executions), 1)
                self.assertTrue(to_res.executions[0].timed_out)
                self.assertEqual(to_res.executions[0].exit_code, 124)

            asyncio.run(_run())


if __name__ == "__main__":
    unittest.main()
