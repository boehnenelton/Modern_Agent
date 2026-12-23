# Domains: [global, python, bejson105, libraries_105]
"""
test_pkg151_hooks_mfdb.py | Regression tests for BEJSON MFDB v1.40 lifecycle hooks database, event-specific BEJSON 105 entity tables, HookRun audit logging, and legacy 105a fallback | 10110 | 2026-12-21 | Elton Boehnen - boehnenelton2024@gmail.com - boehnenelton2024.pages.dev - github.com/boehnenelton | b8f2d6c1-44a1-49e2-9c71-3d5f0a2c8e14
"""
from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from agent_core.action.lib_bejson_modern_agent_hook_runner import (
    DEFAULT_HOOKS_CONFIG_PATH,
    DEFAULT_HOOKS_MFDB_MANIFEST,
    HOOK_EVENT_ENTITY_MAP,
    HOOK_EVENT_ON_STOP,
    HOOK_EVENT_POST_TOOL_USE,
    HOOK_EVENT_PRE_COMPACT,
    HOOK_EVENT_PRE_TOOL_USE,
    HOOK_EVENT_SESSION_END,
    HOOK_EVENT_SESSION_START,
    HOOK_FAIL_MODE_BLOCK,
    HOOK_FAIL_MODE_FEEDBACK,
    HOOK_FAIL_MODE_WARN,
    HOOK_RUNS_ENTITY_NAME,
    BejsonHookRunner,
    HookDefinition,
    count_hook_runs_in_mfdb,
    create_hooks_mfdb,
    load_hooks_from_mfdb,
)
from agent_core.hud.lib_bejson_modern_agent_slash_commands import (
    execute_operator_slash_action,
)
from agent_core.primitives.lib_bejson_modern_agent_core_bootstrap import (
    mfdb_core_load_entity,
    mfdb_core_load_manifest,
    validate_mfdb_database,
)


class TestPkg151HooksMfdb(unittest.TestCase):
    def test_01_default_hooks_mfdb_exists_and_validates(self) -> None:
        self.assertTrue(DEFAULT_HOOKS_MFDB_MANIFEST.is_file())
        result = validate_mfdb_database(str(DEFAULT_HOOKS_MFDB_MANIFEST), strict_fk=True)
        self.assertTrue(result.valid, f"MFDB validation errors: {result.errors}")

        manifest_raw = json.loads(DEFAULT_HOOKS_MFDB_MANIFEST.read_text(encoding="utf-8"))
        self.assertEqual(manifest_raw.get("Format"), "BEJSON")
        self.assertEqual(manifest_raw.get("Format_Version"), "105a")
        self.assertEqual(manifest_raw.get("MFDB_Version"), "1.40")
        self.assertEqual(manifest_raw.get("Ref_Integrity"), "true")

        entries = mfdb_core_load_manifest(str(DEFAULT_HOOKS_MFDB_MANIFEST))
        entity_names = {str(e["entity_name"]) for e in entries}
        expected = {entity_name for entity_name, _ in HOOK_EVENT_ENTITY_MAP.values()} | {HOOK_RUNS_ENTITY_NAME}
        self.assertTrue(expected.issubset(entity_names))

        for entry in entries:
            ent_file = DEFAULT_HOOKS_MFDB_MANIFEST.parent / entry["file_path"]
            self.assertTrue(ent_file.is_file(), f"Missing entity file: {ent_file}")
            ent_raw = json.loads(ent_file.read_text(encoding="utf-8"))
            self.assertEqual(ent_raw.get("Format_Version"), "105")
            self.assertEqual(ent_raw.get("Parent_Hierarchy"), "../105a.mfdb.bejson")

    def test_02_mfdb_roundtrip_preserves_event_specific_fields(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            mfdb_dir = Path(td) / "hooks_mfdb"
            sample_hooks = [
                HookDefinition(
                    hook_id="h_pre",
                    event_name=HOOK_EVENT_PRE_TOOL_USE,
                    matcher="write_file",
                    command="true",
                    enabled=True,
                    fail_mode=HOOK_FAIL_MODE_BLOCK,
                    block_on_timeout=True,
                ),
                HookDefinition(
                    hook_id="h_post",
                    event_name=HOOK_EVENT_POST_TOOL_USE,
                    matcher="edit_file",
                    command="echo ok",
                    enabled=True,
                    fail_mode=HOOK_FAIL_MODE_FEEDBACK,
                    inject_stdout_to_model=False,
                ),
                HookDefinition(
                    hook_id="h_compact",
                    event_name=HOOK_EVENT_PRE_COMPACT,
                    matcher="*",
                    command="true",
                    enabled=True,
                    fail_mode=HOOK_FAIL_MODE_WARN,
                    min_token_pct=72.5,
                    trigger_stage="microcompact",
                ),
                HookDefinition(
                    hook_id="h_start",
                    event_name=HOOK_EVENT_SESSION_START,
                    matcher="*",
                    command="true",
                    enabled=True,
                    fail_mode=HOOK_FAIL_MODE_WARN,
                    inject_env_json='{"MODE":"strict"}',
                ),
                HookDefinition(
                    hook_id="h_end",
                    event_name=HOOK_EVENT_SESSION_END,
                    matcher="*",
                    command="true",
                    enabled=True,
                    fail_mode=HOOK_FAIL_MODE_WARN,
                    run_on_cancel=True,
                ),
                HookDefinition(
                    hook_id="h_stop",
                    event_name=HOOK_EVENT_ON_STOP,
                    matcher="*",
                    command="true",
                    enabled=True,
                    fail_mode=HOOK_FAIL_MODE_WARN,
                    max_retry_loops=3,
                    require_zero_exit=True,
                ),
            ]
            manifest = create_hooks_mfdb(mfdb_dir, sample_hooks)
            by_id = {h.hook_id: h for h in load_hooks_from_mfdb(manifest)}
            self.assertEqual(set(by_id.keys()), {"h_pre", "h_post", "h_compact", "h_start", "h_end", "h_stop"})
            self.assertTrue(by_id["h_pre"].block_on_timeout)
            self.assertFalse(by_id["h_post"].inject_stdout_to_model)
            self.assertEqual(by_id["h_compact"].min_token_pct, 72.5)
            self.assertEqual(by_id["h_compact"].trigger_stage, "microcompact")
            self.assertEqual(by_id["h_start"].inject_env_json, '{"MODE":"strict"}')
            self.assertTrue(by_id["h_end"].run_on_cancel)
            self.assertEqual(by_id["h_stop"].max_retry_loops, 3)
            self.assertTrue(by_id["h_stop"].require_zero_exit)

    def test_03_runner_records_hook_runs_and_enforces_event_flags(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td).resolve()
            mfdb_dir = ws / "hooks_mfdb"
            manifest = create_hooks_mfdb(
                mfdb_dir,
                [
                    HookDefinition(
                        hook_id="pre_to_block",
                        event_name=HOOK_EVENT_PRE_TOOL_USE,
                        matcher="bash",
                        command="sleep 5",
                        timeout_seconds=0.25,
                        enabled=True,
                        fail_mode=HOOK_FAIL_MODE_WARN,
                        block_on_timeout=True,
                    ),
                    HookDefinition(
                        hook_id="post_silent",
                        event_name=HOOK_EVENT_POST_TOOL_USE,
                        matcher="write_file",
                        command="echo should_not_inject",
                        timeout_seconds=5.0,
                        enabled=True,
                        fail_mode=HOOK_FAIL_MODE_FEEDBACK,
                        inject_stdout_to_model=False,
                    ),
                    HookDefinition(
                        hook_id="stop_gate",
                        event_name=HOOK_EVENT_ON_STOP,
                        matcher="*",
                        command="echo tests failed >&2; exit 1",
                        timeout_seconds=5.0,
                        enabled=True,
                        fail_mode=HOOK_FAIL_MODE_WARN,
                        require_zero_exit=True,
                    ),
                ],
            )
            runner = BejsonHookRunner.from_mfdb(manifest, record_runs=True)

            async def _run() -> None:
                r1 = await runner.run_event(HOOK_EVENT_PRE_TOOL_USE, workspace_root=ws, tool_name="bash")
                self.assertTrue(r1.blocked)
                self.assertTrue(r1.executions[0].timed_out)

                r2 = await runner.run_event(HOOK_EVENT_POST_TOOL_USE, workspace_root=ws, tool_name="write_file")
                self.assertFalse(r2.blocked)
                self.assertEqual(r2.feedback_lines, ())

                r3 = await runner.run_event(HOOK_EVENT_ON_STOP, workspace_root=ws, tool_name="*")
                self.assertTrue(r3.blocked)
                self.assertIn("tests failed", r3.block_reason)

            asyncio.run(_run())
            self.assertEqual(count_hook_runs_in_mfdb(manifest), 3)
            run_rows = mfdb_core_load_entity(str(manifest), HOOK_RUNS_ENTITY_NAME)
            self.assertEqual(len(run_rows), 3)
            self.assertTrue(validate_mfdb_database(str(manifest), strict_fk=True).valid)

    def test_04_slash_hooks_and_legacy_fallback(self) -> None:
        out = execute_operator_slash_action("hooks", [])
        self.assertIn("MFDB v1.40", out)
        self.assertIn("HookRun audit records=0", out)
        self.assertIn("hook_post_python_syntax", out)

        fallback_runner = BejsonHookRunner.from_default(
            mfdb_manifest=Path("/nonexistent/105a.mfdb.bejson"),
            legacy_path=DEFAULT_HOOKS_CONFIG_PATH,
        )
        self.assertIn("BEJSON 105a", fallback_runner.source_label)
        self.assertGreaterEqual(len(fallback_runner.hooks), 4)


if __name__ == "__main__":
    unittest.main()
