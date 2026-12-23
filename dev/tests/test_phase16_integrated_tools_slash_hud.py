# Domains: [global, python, testing]
"""
test_phase16_integrated_tools_slash_hud.py | End-to-end tests for PKG127 integrated workspace tools, pre-write backups/checkpoints/rollback, BEJSON 105 tools, session checklist, AI_Extensions pipeline, /slash commands, and promoted HUD slots | 10109 | 2026-12-17 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | 7a1e4c92-5d3b-4f80-9e61-2c8a4b7d0f53
"""
import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from agent_core.action.lib_bejson_modern_agent_gatekeeper import (  # noqa: E402
    DefaultGatekeeper,
    PolicyConfirmationDispatcher,
)
from agent_core.action.lib_bejson_modern_agent_session_checklist import (  # noqa: E402
    render_checklist_context,
)
from agent_core.action.lib_bejson_modern_agent_tool_executor import (  # noqa: E402
    DefaultToolExecutor,
)
from agent_core.hud.lib_bejson_modern_agent_hud_slot_registry import HudSlotRegistry  # noqa: E402
from agent_core.hud.lib_bejson_modern_agent_slash_commands import (  # noqa: E402
    execute_operator_slash_action,
    parse_operator_slash_command,
)
from agent_core.lib_bejson_modern_agent_constants import PROJECT_VERSION  # noqa: E402
from agent_core.lib_bejson_modern_agent_errors import (  # noqa: E402
    E_AGENT_PATH_CONFINEMENT_VIOLATION,
    AgentError,
)
from agent_core.primitives.lib_bejson_modern_agent_atomic_writer import (  # noqa: E402
    atomic_replace_file_content,
)
from agent_core.primitives.lib_bejson_modern_agent_config import ModularConfig  # noqa: E402
from agent_core.primitives.lib_bejson_modern_agent_core_bootstrap import (  # noqa: E402
    core_add_record_105,
    core_atomic_write,
    core_create_105a,
    core_define_field,
    core_load_file,
)
from agent_core.provider.lib_bejson_modern_agent_extensions_pipeline import (  # noqa: E402
    VendoredExtensionsPipeline,
)
from agent_core.registry.lib_bejson_modern_agent_component_router import ComponentRouter  # noqa: E402
from agent_core.spi.lib_bejson_modern_agent_hud_interfaces import (  # noqa: E402
    HudSnapshot,
    TerminalCapabilities,
)
from agent_core.spi.lib_bejson_modern_agent_interfaces import (  # noqa: E402
    ActionRequest,
    AtomicWriterInterface,
    RISK_LEVEL_HIGH,
    RISK_LEVEL_MEDIUM,
    RISK_LEVEL_READ_ONLY,
    ToolCallRequest,
)


class _TestAtomicWriter(AtomicWriterInterface):
    def replace_content(self, destination_file_path: Path, payload_bytes: bytes) -> None:
        atomic_replace_file_content(destination_file_path, payload_bytes)

    def write_document(self, destination_file_path: Path, document: dict) -> None:
        import json
        atomic_replace_file_content(destination_file_path, json.dumps(document, indent=2).encode("utf-8"))


class _DummyContainment:
    def contain(self, req):
        return req


class _DummySupervisor:
    async def run(self, req):
        raise AssertionError("bash not expected in this test")


class TestPhase16IntegratedToolsSlashHud(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        self.ws = Path(self._td.name).resolve()
        self.dispatcher = PolicyConfirmationDispatcher(auto_approve_up_to=RISK_LEVEL_HIGH)
        self.gatekeeper = DefaultGatekeeper(self.dispatcher, require_confirmation_from=RISK_LEVEL_HIGH)
        self.executor = DefaultToolExecutor(
            self.gatekeeper,
            _DummyContainment(),
            _DummySupervisor(),
            _TestAtomicWriter(),
        )

    def tearDown(self) -> None:
        self._td.cleanup()

    async def _run_tool(self, name: str, args: dict):
        req = ActionRequest(
            session_uuid="s-phase16",
            turn_uuid="t-1",
            tool_call=ToolCallRequest(f"call-{name}", name, args),
            workspace_root_path=self.ws,
            working_directory_path=self.ws,
        )
        assessment = self.gatekeeper.assess(req)
        decision = await self.gatekeeper.authorize(req, assessment)
        return await self.executor.execute(req, decision, {})

    async def test_read_range_edit_search_find_tree_backup_diff_rollback(self) -> None:
        res_dir = await self._run_tool("make_dir", {"path": "src"})
        self.assertEqual(res_dir.exit_code, 0)

        res_w = await self._run_tool("write_file", {"path": "src/app.py", "content": "line1\nalpha = 1\nline3\n"})
        self.assertEqual(res_w.exit_code, 0)

        res_r = await self._run_tool("read_file", {"path": "src/app.py", "start_line": 2, "end_line": 2})
        self.assertEqual(res_r.exit_code, 0)
        self.assertEqual(res_r.output_text.strip(), "2: alpha = 1")

        res_e = await self._run_tool("edit_file", {"path": "src/app.py", "old_text": "alpha = 1", "new_text": "alpha = 42"})
        self.assertEqual(res_e.exit_code, 0)
        self.assertIn("backup=", res_e.output_text)

        res_diff = await self._run_tool("diff_file", {"path": "src/app.py"})
        self.assertEqual(res_diff.exit_code, 0)
        self.assertIn("-alpha = 1", res_diff.output_text)
        self.assertIn("+alpha = 42", res_diff.output_text)

        res_search = await self._run_tool("search_text", {"pattern": r"alpha = \d+"})
        self.assertEqual(res_search.exit_code, 0)
        self.assertIn("src/app.py:2:", res_search.output_text)

        res_find = await self._run_tool("find_files", {"pattern": "*.py"})
        self.assertEqual(res_find.exit_code, 0)
        self.assertIn("src/app.py", res_find.output_text)

        res_tree = await self._run_tool("tree_view", {"depth": 2})
        self.assertEqual(res_tree.exit_code, 0)
        self.assertIn("app.py", res_tree.output_text)

        res_cp = await self._run_tool("checkpoint", {"label": "before-delete"})
        self.assertEqual(res_cp.exit_code, 0)

        res_del = await self._run_tool("delete_file", {"path": "src/app.py"})
        self.assertEqual(res_del.exit_code, 0)
        self.assertFalse((self.ws / "src/app.py").exists())

        res_rest = await self._run_tool("restore_file", {"target": "before-delete"})
        self.assertEqual(res_rest.exit_code, 0)
        self.assertTrue((self.ws / "src/app.py").is_file())
        self.assertIn("alpha = 1", (self.ws / "src/app.py").read_text(encoding="utf-8"))

    async def test_dry_run_mode_blocks_disk_mutations(self) -> None:
        self.gatekeeper.set_dry_run(True)
        res = await self._run_tool("write_file", {"path": "dry.txt", "content": "nope"})
        self.assertEqual(res.exit_code, 0)
        self.assertIn("[DRY-RUN]", res.output_text)
        self.assertFalse((self.ws / "dry.txt").exists())

    async def test_confinement_blocks_traversal_on_new_tools(self) -> None:
        req = ActionRequest(
            session_uuid="s-phase16",
            turn_uuid="t-2",
            tool_call=ToolCallRequest("c-esc", "search_text", {"pattern": "x", "path": "../../etc"}),
            workspace_root_path=self.ws,
            working_directory_path=self.ws,
        )
        with self.assertRaises(AgentError) as ctx:
            self.gatekeeper.assess(req)
        self.assertEqual(ctx.exception.code, E_AGENT_PATH_CONFINEMENT_VIOLATION)

    async def test_native_bejson_105_tools(self) -> None:
        doc = core_create_105a("Item", [])
        core_define_field(doc, "name", "string")
        core_define_field(doc, "count", "integer")
        core_add_record_105(doc, ["widget", 5])
        target = self.ws / "items.105a.bejson"
        core_atomic_write(str(target), doc)

        r_fields = await self._run_tool("bejson_fields", {"path": "items.105a.bejson"})
        self.assertEqual(r_fields.exit_code, 0)
        self.assertIn("Format_Version: 105a", r_fields.output_text)
        self.assertIn("count (integer)", r_fields.output_text)

        r_set = await self._run_tool("bejson_set_value", {"path": "items.105a.bejson", "row_index": 0, "field_name": "count", "value": "99"})
        self.assertEqual(r_set.exit_code, 0)

        r_cols = await self._run_tool("bejson_columns", {"path": "items.105a.bejson", "columns": "name,count"})
        self.assertEqual(r_cols.exit_code, 0)
        self.assertIn('"count": 99', r_cols.output_text)

    async def test_session_checklist_tools_and_context_rendering(self) -> None:
        r1 = await self._run_tool("checklist_create", {"title": "Deploy", "tasks": "Build; Test"})
        self.assertEqual(r1.exit_code, 0)
        r2 = await self._run_tool("checklist_add", {"task": "Verify"})
        self.assertEqual(r2.exit_code, 0)
        r3 = await self._run_tool("checklist_check", {"task_id": 1, "done": True})
        self.assertEqual(r3.exit_code, 0)
        r4 = await self._run_tool("checklist_view", {})
        self.assertIn("(1/3 done)", r4.output_text)
        ctx_snip = render_checklist_context(self.ws)
        self.assertIn("Deploy", ctx_snip)

    def test_vendored_ai_extensions_pipeline(self) -> None:
        pipe = VendoredExtensionsPipeline(enabled=True)
        self.assertIn("post_think_stripper", pipe.loaded_plugin_ids)
        self.assertIn("pre_whitespace_normalizer", pipe.loaded_plugin_ids)
        cleaned = pipe.run_post("<think>internal reasoning</think>Final answer.")
        self.assertEqual(cleaned.strip(), "Final answer.")

    def test_operator_slash_commands_parse_and_execute(self) -> None:
        cmd_help = parse_operator_slash_command("/help")
        self.assertIsNotNone(cmd_help)
        self.assertEqual(cmd_help.command_type, "slash_action")
        self.assertEqual(cmd_help.payload["name"], "help")

        out_help = execute_operator_slash_action("help", [])
        self.assertIn("/rollback", out_help)
        self.assertIn("/dryrun", out_help)

        class _FakeOrch:
            gatekeeper = self.gatekeeper
            session_manager = None
            provider_transport = None

        out_dry = execute_operator_slash_action("dryrun", ["on"], orchestrator=_FakeOrch())
        self.assertIn("ON", out_dry)
        self.assertTrue(self.gatekeeper.dry_run_mode)

        out_gate = execute_operator_slash_action("gate", ["medium"], orchestrator=_FakeOrch())
        self.assertIn("MEDIUM", out_gate)
        self.assertEqual(self.gatekeeper.require_confirmation_from, RISK_LEVEL_MEDIUM)

    def test_promoted_hud_slots_active_and_render(self) -> None:
        cfg = ModularConfig.from_file()
        router = ComponentRouter(cfg)
        reg = HudSlotRegistry(router)
        caps = TerminalCapabilities(True, 100, 30, 16, True, True, True, False, False)
        snap = HudSnapshot(PROJECT_VERSION, "desktop", caps, "s1", ("s1",))
        for sid in ("slot.context_bubble", "slot.mfdb_logs", "slot.job_runner"):
            eng = reg.engine_for(sid)
            self.assertIsNotNone(eng)
            self.assertIn("active", eng.capabilities())
            lines = eng.render_desktop_pane_lines(snap, 80, 10)
            self.assertTrue(len(lines) >= 2)



    async def test_redteam_backup_dir_protection_and_ledger_poisoning_blocked(self):
        """Finding 1: Gatekeeper denies direct mutation of .modern_agent_backups and backup loader blocks traversal/tampering."""
        from agent_core.action.lib_bejson_modern_agent_workspace_backup import (
            BACKUP_DIR_NAME,
            LEDGER_FILENAME,
            compute_diff_against_latest_backup,
            restore_backup_or_checkpoint,
        )
        from agent_core.lib_bejson_modern_agent_errors import E_AGENT_GATEKEEPER_DENIED

        # Direct mutation of .modern_agent_backups must be denied by Gatekeeper
        with self.assertRaises(AgentError) as ctx:
            await self._run_tool("write_file", {"path": f"{BACKUP_DIR_NAME}/{LEDGER_FILENAME}", "content": "{}"})
        self.assertEqual(ctx.exception.code, E_AGENT_GATEKEEPER_DENIED)

        # Create a real file + backup, then poison backup_file in ledger to escape workspace
        target = self.ws / "notes.txt"
        target.write_text("original\n", encoding="utf-8")
        await self._run_tool("edit_file", {"path": "notes.txt", "old_text": "original", "new_text": "changed"})

        ledger_path = self.ws / BACKUP_DIR_NAME / LEDGER_FILENAME
        ledger_doc = core_load_file(str(ledger_path))
        self.assertIsNotNone(ledger_doc)
        from agent_core.primitives.lib_bejson_modern_agent_core_bootstrap import core_get_field_map, core_atomic_write
        fmap = core_get_field_map(ledger_doc)
        # Tamper .bak payload -> SHA-256 mismatch must block diff and restore
        bak_name = ledger_doc["Values"][-1][fmap["backup_file"]]
        (self.ws / BACKUP_DIR_NAME / bak_name).write_bytes(b"TAMPERED")
        ok_diff, msg_diff = compute_diff_against_latest_backup(self.ws, target)
        self.assertFalse(ok_diff)
        self.assertIn("integrity mismatch", msg_diff)
        ok_rest, msg_rest = restore_backup_or_checkpoint(self.ws, "", _TestAtomicWriter())
        self.assertFalse(ok_rest)
        self.assertIn("sha256 mismatch", msg_rest)

        # Poison backup_file with path traversal -> must be rejected
        ledger_doc["Values"][-1][fmap["backup_file"]] = "../../../etc/passwd"
        core_atomic_write(str(ledger_path), ledger_doc)
        ok_diff2, msg_diff2 = compute_diff_against_latest_backup(self.ws, target)
        self.assertFalse(ok_diff2)
        self.assertIn("confined", msg_diff2)
        ok_rest2, msg_rest2 = restore_backup_or_checkpoint(self.ws, "", _TestAtomicWriter())
        self.assertFalse(ok_rest2)
        self.assertIn("confined", msg_rest2)

    async def test_redteam_high_risk_delete_and_restore_plus_symlink_guard(self):
        """Finding 2: delete_file and restore_file are RISK_LEVEL_HIGH and delete_file refuses symlinks."""
        req_del = ActionRequest(
            session_uuid="s-rt",
            turn_uuid="t-rt",
            workspace_root_path=self.ws,
            working_directory_path=self.ws,
            tool_call=ToolCallRequest(call_identifier="c-del", tool_name="delete_file", arguments={"path": "a.txt"}),
        )
        req_res = ActionRequest(
            session_uuid="s-rt",
            turn_uuid="t-rt",
            workspace_root_path=self.ws,
            working_directory_path=self.ws,
            tool_call=ToolCallRequest(call_identifier="c-res", tool_name="restore_file", arguments={"target": ""}),
        )
        self.assertEqual(self.gatekeeper.assess(req_del).risk_level_enum, RISK_LEVEL_HIGH)
        self.assertEqual(self.gatekeeper.assess(req_res).risk_level_enum, RISK_LEVEL_HIGH)

        real_file = self.ws / "real.txt"
        real_file.write_text("keep me", encoding="utf-8")
        link_file = self.ws / "link.txt"
        link_file.symlink_to(real_file)
        res = await self._run_tool("delete_file", {"path": "link.txt"})
        self.assertEqual(res.exit_code, 1)
        self.assertIn("symlink", res.output_text)
        self.assertTrue(real_file.is_file())

    async def test_redteam_size_caps_and_regex_length_guard(self):
        """Finding 3: search_text rejects oversized regexes and read_file enforces size cap."""
        res_rx = await self._run_tool("search_text", {"pattern": "a" * 300, "path": "."})
        self.assertEqual(res_rx.exit_code, 1)
        self.assertIn("exceeds", res_rx.output_text)

        big_file = self.ws / "big.txt"
        big_file.write_bytes(b"x\n" * (1_100_000))  # ~2.2 MB
        res_full = await self._run_tool("read_file", {"path": "big.txt"})
        self.assertEqual(res_full.exit_code, 1)
        self.assertIn("exceeds", res_full.output_text)
        # Line-range read still works cleanly via streaming!
        res_slice = await self._run_tool("read_file", {"path": "big.txt", "start_line": 1, "end_line": 2})
        self.assertEqual(res_slice.exit_code, 0)
        self.assertIn("1: x", res_slice.output_text)

    async def test_redteam_bejson_immutable_columns_nan_and_non_object_json(self):
        """Findings 4 & 6: immutable record_uuid blocked, NaN rejected, zero orphan backup on fail, non-object JSON handled."""
        from agent_core.action.lib_bejson_modern_agent_workspace_backup import list_backups

        doc = core_create_105a("Metric", [])
        core_define_field(doc, "score", "number")
        core_add_record_105(doc, [1.5])
        bpath = self.ws / "metrics.105a.bejson"
        bpath.write_text(json.dumps(doc, indent=2), encoding="utf-8")

        before_backups = len(list_backups(self.ws))
        res_uuid = await self._run_tool(
            "bejson_set_value",
            {"path": "metrics.105a.bejson", "row_index": 0, "field_name": "record_uuid", "value": "forged"},
        )
        self.assertEqual(res_uuid.exit_code, 1)
        self.assertIn("immutable", res_uuid.output_text)
        self.assertEqual(len(list_backups(self.ws)), before_backups)

        res_nan = await self._run_tool(
            "bejson_set_value",
            {"path": "metrics.105a.bejson", "row_index": 0, "field_name": "score", "value": "nan"},
        )
        self.assertEqual(res_nan.exit_code, 1)
        self.assertIn("non-finite", res_nan.output_text)
        self.assertEqual(len(list_backups(self.ws)), before_backups)

        arr_file = self.ws / "array.json"
        arr_file.write_text("[1, 2, 3]", encoding="utf-8")
        res_f = await self._run_tool("bejson_fields", {"path": "array.json"})
        self.assertEqual(res_f.exit_code, 1)
        self.assertIn("not a BEJSON object", res_f.output_text)

    async def test_redteam_string_bool_and_invalid_int_coercion(self):
        """Finding 5: string 'false' parses as False and invalid integers fail cleanly with exit_code=1."""
        await self._run_tool("checklist_create", {"title": "RT", "tasks": "Step 1"})
        await self._run_tool("checklist_check", {"task_id": 1, "done": True})
        res_reopen = await self._run_tool("checklist_check", {"task_id": 1, "done": "false"})
        self.assertEqual(res_reopen.exit_code, 0)
        self.assertIn("reopened", res_reopen.output_text)

        sample = self.ws / "lit.txt"
        sample.write_text("match a[b literal\n", encoding="utf-8")
        res_lit = await self._run_tool("search_text", {"pattern": "a[b", "path": "lit.txt", "regex": "false"})
        self.assertEqual(res_lit.exit_code, 0)
        self.assertIn("match a[b literal", res_lit.output_text)

        res_bad_int = await self._run_tool("read_file", {"path": "lit.txt", "start_line": "not_an_int"})
        self.assertEqual(res_bad_int.exit_code, 1)
        self.assertIn("invalid integer", res_bad_int.output_text)


    async def test_pkg129_all_10_new_commands_and_slash_shortcuts(self):
        """PKG129: Verify all 10 new tools (30 total) and /backups, /validate slash commands."""
        from agent_core.action.lib_bejson_modern_agent_tool_executor import BUILTIN_TOOL_DECLARATIONS
        from agent_core.action.lib_bejson_modern_agent_workspace_backup import BACKUP_DIR_NAME, list_backups
        from agent_core.lib_bejson_modern_agent_errors import E_AGENT_GATEKEEPER_DENIED

        names = {td.tool_name for td in BUILTIN_TOOL_DECLARATIONS}
        self.assertEqual(len(BUILTIN_TOOL_DECLARATIONS), 34)
        for expected in (
            "append_file", "copy_file", "move_file", "file_info", "count_matches",
            "read_tail", "bejson_validate", "bejson_add_row", "list_backups", "verify_python_syntax",
        ):
            self.assertIn(expected, names)

        # 1. append_file (create + append + backup)
        r_app1 = await self._run_tool("append_file", {"path": "log.txt", "content": "line1\nline2\n"})
        self.assertEqual(r_app1.exit_code, 0)
        r_app2 = await self._run_tool("append_file", {"path": "log.txt", "content": "line3\nline4\n"})
        self.assertEqual(r_app2.exit_code, 0)
        self.assertIn("backup=", r_app2.output_text)
        self.assertEqual((self.ws / "log.txt").read_text(encoding="utf-8"), "line1\nline2\nline3\nline4\n")

        # 2. read_tail
        r_tail = await self._run_tool("read_tail", {"path": "log.txt", "lines": 2})
        self.assertEqual(r_tail.exit_code, 0)
        self.assertEqual(r_tail.output_text, "3: line3\n4: line4")

        # 3. file_info
        r_info = await self._run_tool("file_info", {"path": "log.txt"})
        self.assertEqual(r_info.exit_code, 0)
        self.assertIn("Kind: file", r_info.output_text)
        self.assertIn("Lines: 4", r_info.output_text)
        self.assertIn("SHA256:", r_info.output_text)

        # 4. copy_file (fresh + overwrite guard + overwrite=true)
        r_cp = await self._run_tool("copy_file", {"source": "log.txt", "destination": "sub/log_copy.txt"})
        self.assertEqual(r_cp.exit_code, 0)
        self.assertTrue((self.ws / "sub/log_copy.txt").is_file())
        r_cp_dup = await self._run_tool("copy_file", {"source": "log.txt", "destination": "sub/log_copy.txt"})
        self.assertEqual(r_cp_dup.exit_code, 1)
        self.assertIn("already exists", r_cp_dup.output_text)
        r_cp_ow = await self._run_tool("copy_file", {"source": "log.txt", "destination": "sub/log_copy.txt", "overwrite": "true"})
        self.assertEqual(r_cp_ow.exit_code, 0)
        self.assertIn("backup=", r_cp_ow.output_text)

        # 5. move_file (HIGH risk + rename + backup)
        req_mv = ActionRequest(
            session_uuid="s-129", turn_uuid="t-129", workspace_root_path=self.ws, working_directory_path=self.ws,
            tool_call=ToolCallRequest("c-mv", "move_file", {"source": "sub/log_copy.txt", "destination": "sub/log_moved.txt"}),
        )
        self.assertEqual(self.gatekeeper.assess(req_mv).risk_level_enum, RISK_LEVEL_HIGH)
        r_mv = await self._run_tool("move_file", {"source": "sub/log_copy.txt", "destination": "sub/log_moved.txt"})
        self.assertEqual(r_mv.exit_code, 0)
        self.assertFalse((self.ws / "sub/log_copy.txt").exists())
        self.assertTrue((self.ws / "sub/log_moved.txt").is_file())

        # Dual-path confinement & .modern_agent_backups protection
        with self.assertRaises(AgentError) as ctx_esc:
            await self._run_tool("copy_file", {"source": "log.txt", "destination": "../../escape.txt"})
        self.assertEqual(ctx_esc.exception.code, E_AGENT_PATH_CONFINEMENT_VIOLATION)
        with self.assertRaises(AgentError) as ctx_bak:
            await self._run_tool("move_file", {"source": "log.txt", "destination": f"{BACKUP_DIR_NAME}/evil.bak"})
        self.assertEqual(ctx_bak.exception.code, E_AGENT_GATEKEEPER_DENIED)

        # 6. count_matches
        r_cnt = await self._run_tool("count_matches", {"pattern": r"line\d", "path": "."})
        self.assertEqual(r_cnt.exit_code, 0)
        self.assertIn("Total: 8 match(es) across 2 file(s)", r_cnt.output_text)

        # 7. list_backups
        r_lb = await self._run_tool("list_backups", {"limit": 5})
        self.assertEqual(r_lb.exit_code, 0)
        self.assertIn("bak_", r_lb.output_text)
        self.assertIn("sha256=", r_lb.output_text)

        # 8 & 9. bejson_validate + bejson_add_row (object + array + rejected invalid with 0 orphan backup)
        doc = core_create_105a("Task", [])
        core_define_field(doc, "title", "string")
        core_define_field(doc, "priority", "integer")
        core_add_record_105(doc, ["Init", 1])
        bpath = self.ws / "tasks.105a.bejson"
        core_atomic_write(str(bpath), doc)

        r_val = await self._run_tool("bejson_validate", {"path": "tasks.105a.bejson"})
        self.assertEqual(r_val.exit_code, 0)
        self.assertIn("VALID", r_val.output_text)

        r_add_obj = await self._run_tool("bejson_add_row", {"path": "tasks.105a.bejson", "row_json": '{"title": "Ship", "priority": 2}'})
        self.assertEqual(r_add_obj.exit_code, 0)
        self.assertIn("total rows=2", r_add_obj.output_text)

        r_add_arr = await self._run_tool("bejson_add_row", {"path": "tasks.105a.bejson", "row_json": '["Audit", 3]'})
        self.assertEqual(r_add_arr.exit_code, 0)
        self.assertIn("total rows=3", r_add_arr.output_text)

        before_baks = len(list_backups(self.ws))
        r_add_bad = await self._run_tool("bejson_add_row", {"path": "tasks.105a.bejson", "row_json": '{"record_uuid": "forged", "title": "Bad"}'})
        self.assertEqual(r_add_bad.exit_code, 1)
        self.assertIn("immutable", r_add_bad.output_text)
        self.assertEqual(len(list_backups(self.ws)), before_baks)

        # 10. verify_python_syntax
        (self.ws / "good.py").write_text("x = 1 + 2\n", encoding="utf-8")
        r_py_ok = await self._run_tool("verify_python_syntax", {"path": "good.py"})
        self.assertEqual(r_py_ok.exit_code, 0)
        self.assertIn("OK: 1 Python file(s)", r_py_ok.output_text)

        (self.ws / "bad.py").write_text("def broken(:\n    pass\n", encoding="utf-8")
        r_py_bad = await self._run_tool("verify_python_syntax", {"path": "."})
        self.assertEqual(r_py_bad.exit_code, 1)
        self.assertIn("bad.py:1:", r_py_bad.output_text)

        # Operator /backups and /validate slash commands
        cmd_b = parse_operator_slash_command("/backups 5")
        self.assertIsNotNone(cmd_b)
        self.assertEqual(cmd_b.payload["name"], "backups")
        cmd_v = parse_operator_slash_command("/validate tasks.105a.bejson")
        self.assertIsNotNone(cmd_v)
        self.assertEqual(cmd_v.payload["name"], "validate")

        class _FakeSession:
            workspace_root_path = self.ws
            working_directory_path = self.ws
        class _FakeSM:
            def get_session(self, sid):
                return _FakeSession()
        class _FakeOrch2:
            gatekeeper = self.gatekeeper
            session_manager = _FakeSM()
            provider_transport = None

        out_b = execute_operator_slash_action("backups", ["5"], orchestrator=_FakeOrch2(), session_uuid="s1")
        self.assertIn("bak_", out_b)
        out_v = execute_operator_slash_action("validate", ["tasks.105a.bejson"], orchestrator=_FakeOrch2(), session_uuid="s1")
        self.assertIn("VALID", out_v)

    async def test_redteam_pkg130_remediations(self):
        """PKG130 Red-Team Regressions: symlink guards, payload/output caps, strict JSON NaN, 105SF handling, AST ValueError/oversized check."""
        # Finding 1: Symlink target guard on write_file, edit_file, bejson_set_value, bejson_add_row + append payload cap
        real_f = self.ws / "real.txt"
        real_f.write_text("orig", encoding="utf-8")
        sym_f = self.ws / "sym.txt"
        sym_f.symlink_to(real_f)
        for tname, targs in (
            ("write_file", {"path": "sym.txt", "content": "pwn"}),
            ("edit_file", {"path": "sym.txt", "old_text": "orig", "new_text": "pwn"}),
            ("append_file", {"path": "sym.txt", "content": "pwn"}),
        ):
            r_sym = await self._run_tool(tname, targs)
            self.assertEqual(r_sym.exit_code, 1)
            self.assertIn("symlink", r_sym.output_text)
        self.assertEqual(real_f.read_text(encoding="utf-8"), "orig")

        r_big_app = await self._run_tool("append_file", {"path": "real.txt", "content": "A" * (2 * 1024 * 1024 + 10)})
        self.assertEqual(r_big_app.exit_code, 1)
        self.assertIn("exceeds", r_big_app.output_text)

        # Finding 2: read_tail output cap on giant single line + tail seek on >2MB file
        giant_line = self.ws / "giant_line.txt"
        giant_line.write_text("Z" * 100000 + "\n", encoding="utf-8")
        r_tail_cap = await self._run_tool("read_tail", {"path": "giant_line.txt", "lines": 5})
        self.assertEqual(r_tail_cap.exit_code, 0)
        self.assertIn("output capped", r_tail_cap.output_text)
        self.assertLessEqual(len(r_tail_cap.output_text.encode("utf-8")), 66000)

        big_log = self.ws / "big.log"
        big_log.write_bytes(b"line\n" * 450000 + b"FINAL_LINE\n")
        r_tail_big = await self._run_tool("read_tail", {"path": "big.log", "lines": 2})
        self.assertEqual(r_tail_big.exit_code, 0)
        self.assertIn("FINAL_LINE", r_tail_big.output_text)

        # Finding 3: Strict JSON NaN rejection in row_json + 105SF mutation guard + 105SF validate support
        doc = core_create_105a("Metric2", [])
        core_define_field(doc, "val", "number")
        core_add_record_105(doc, [1.0])
        mpath = self.ws / "m2.105a.bejson"
        core_atomic_write(str(mpath), doc)
        r_nan_row = await self._run_tool("bejson_add_row", {"path": "m2.105a.bejson", "row_json": '{"val": NaN}'})
        self.assertEqual(r_nan_row.exit_code, 1)
        self.assertIn("non-standard JSON constant", r_nan_row.output_text)

        sf_path = self.ws / "multi.105sf.bejson"
        sf_path.write_text(json.dumps({
            "Format": "BEJSON",
            "Format_Version": "105SF",
            "Format_Creator": "Elton Boehnen",
            "Records_Type": ["Alpha", "Beta"],
        }), encoding="utf-8")
        r_sf_add = await self._run_tool("bejson_add_row", {"path": "multi.105sf.bejson", "row_json": "[]"})
        self.assertEqual(r_sf_add.exit_code, 1)
        self.assertIn("105SF", r_sf_add.output_text)
        r_sf_val = await self._run_tool("bejson_validate", {"path": "multi.105sf.bejson"})
        self.assertEqual(r_sf_val.exit_code, 1)
        self.assertIn("INVALID", r_sf_val.output_text)

        # Finding 5: verify_python_syntax catches ValueError (null bytes) and fails oversized single file
        nul_py = self.ws / "nul.py"
        nul_py.write_bytes(b"x = 1\x00\n")
        r_nul = await self._run_tool("verify_python_syntax", {"path": "nul.py"})
        self.assertEqual(r_nul.exit_code, 1)
        self.assertTrue("null bytes" in r_nul.output_text.lower() or "ValueError" in r_nul.output_text, r_nul.output_text)

        huge_py = self.ws / "huge.py"
        huge_py.write_bytes(b"# " + b"a" * (2 * 1024 * 1024 + 10) + b"\n")
        r_huge = await self._run_tool("verify_python_syntax", {"path": "huge.py"})
        self.assertEqual(r_huge.exit_code, 1)
        self.assertIn("exceeds", r_huge.output_text)

    async def test_pkg131_bejson_full_crud_and_security(self):
        """PKG131 Feature 2: Full BEJSON 105a CRUD (bejson_create, bejson_add_field, bejson_delete_row) + red-team checks."""
        from agent_core.action.lib_bejson_modern_agent_workspace_backup import BACKUP_DIR_NAME, list_backups
        from agent_core.lib_bejson_modern_agent_errors import E_AGENT_GATEKEEPER_DENIED

        # Dry-run create does not write disk
        self.gatekeeper.set_dry_run(True)
        r_dry = await self._run_tool("bejson_create", {
            "path": "inv.105a.bejson",
            "records_type": "Inventory",
            "fields_json": '[{"name":"sku","type":"string"},{"name":"qty","type":"integer"}]',
        })
        self.assertEqual(r_dry.exit_code, 0)
        self.assertIn("[DRY-RUN]", r_dry.output_text)
        self.assertFalse((self.ws / "inv.105a.bejson").exists())
        self.gatekeeper.set_dry_run(False)

        # Create valid 105a file
        r_cr = await self._run_tool("bejson_create", {
            "path": "inv.105a.bejson",
            "records_type": "Inventory",
            "fields_json": '[{"name":"sku","type":"string"},{"name":"qty","type":"integer"}]',
        })
        self.assertEqual(r_cr.exit_code, 0)
        self.assertTrue((self.ws / "inv.105a.bejson").is_file())

        # Refuse overwrite existing file
        r_dup_file = await self._run_tool("bejson_create", {
            "path": "inv.105a.bejson",
            "records_type": "Inventory",
            "fields_json": '[{"name":"sku","type":"string"}]',
        })
        self.assertEqual(r_dup_file.exit_code, 1)
        self.assertIn("overwrite", r_dup_file.output_text)

        # Reject non-primitive type and reserved field name
        r_bad_type = await self._run_tool("bejson_create", {
            "path": "bad1.105a.bejson",
            "records_type": "Bad",
            "fields_json": '[{"name":"meta","type":"object"}]',
        })
        self.assertEqual(r_bad_type.exit_code, 1)
        self.assertIn("invalid type", r_bad_type.output_text)
        r_bad_res = await self._run_tool("bejson_create", {
            "path": "bad2.105a.bejson",
            "records_type": "Bad",
            "fields_json": '[{"name":"record_uuid","type":"string"}]',
        })
        self.assertEqual(r_bad_res.exit_code, 1)
        self.assertIn("reserved", r_bad_res.output_text)

        # Protected backup dir blocked
        with self.assertRaises(AgentError) as ctx_bak:
            await self._run_tool("bejson_create", {
                "path": f"{BACKUP_DIR_NAME}/evil.105a.bejson",
                "records_type": "Evil",
                "fields_json": '[{"name":"x","type":"string"}]',
            })
        self.assertEqual(ctx_bak.exception.code, E_AGENT_GATEKEEPER_DENIED)

        # Add 2 rows, then add a new field (null-pads existing rows)
        await self._run_tool("bejson_add_row", {"path": "inv.105a.bejson", "row_json": '["SKU-1", 10]'})
        await self._run_tool("bejson_add_row", {"path": "inv.105a.bejson", "row_json": '["SKU-2", 20]'})
        r_af = await self._run_tool("bejson_add_field", {"path": "inv.105a.bejson", "field_name": "active", "field_type": "boolean"})
        self.assertEqual(r_af.exit_code, 0)
        self.assertIn("backup=", r_af.output_text)

        # Verify file still validates and existing rows were null-padded
        r_val = await self._run_tool("bejson_validate", {"path": "inv.105a.bejson"})
        self.assertEqual(r_val.exit_code, 0)
        self.assertIn("VALID", r_val.output_text)

        # Duplicate field rejected with zero orphan backup
        before_b = len(list_backups(self.ws))
        r_af_dup = await self._run_tool("bejson_add_field", {"path": "inv.105a.bejson", "field_name": "active", "field_type": "boolean"})
        self.assertEqual(r_af_dup.exit_code, 1)
        self.assertIn("already exists", r_af_dup.output_text)
        self.assertEqual(len(list_backups(self.ws)), before_b)

        # bejson_delete_row assessed at HIGH risk
        req_del = ActionRequest(
            session_uuid="s-131", turn_uuid="t-131", workspace_root_path=self.ws, working_directory_path=self.ws,
            tool_call=ToolCallRequest("c-delrow", "bejson_delete_row", {"path": "inv.105a.bejson", "row_index": 0}),
        )
        self.assertEqual(self.gatekeeper.assess(req_del).risk_level_enum, RISK_LEVEL_HIGH)

        # Delete row 0, verify remaining row is SKU-2
        r_dr = await self._run_tool("bejson_delete_row", {"path": "inv.105a.bejson", "row_index": 0})
        self.assertEqual(r_dr.exit_code, 0)
        self.assertIn("remaining rows=1", r_dr.output_text)
        r_cols = await self._run_tool("bejson_columns", {"path": "inv.105a.bejson", "columns": "sku,active"})
        self.assertIn("SKU-2", r_cols.output_text)
        self.assertNotIn("SKU-1", r_cols.output_text)

        # Out-of-range delete rejected with zero orphan backup
        before_b2 = len(list_backups(self.ws))
        r_dr_oor = await self._run_tool("bejson_delete_row", {"path": "inv.105a.bejson", "row_index": 99})
        self.assertEqual(r_dr_oor.exit_code, 1)
        self.assertIn("out of range", r_dr_oor.output_text)
        self.assertEqual(len(list_backups(self.ws)), before_b2)

        # Symlink target rejected on bejson_add_field and bejson_delete_row
        sym_b = self.ws / "sym_inv.105a.bejson"
        sym_b.symlink_to(self.ws / "inv.105a.bejson")
        r_sym_af = await self._run_tool("bejson_add_field", {"path": "sym_inv.105a.bejson", "field_name": "note", "field_type": "string"})
        self.assertEqual(r_sym_af.exit_code, 1)
        self.assertIn("symlink", r_sym_af.output_text)
        r_sym_dr = await self._run_tool("bejson_delete_row", {"path": "sym_inv.105a.bejson", "row_index": 0})
        self.assertEqual(r_sym_dr.exit_code, 1)
        self.assertIn("symlink", r_sym_dr.output_text)

    async def test_pkg131_fuzzy_find_and_security(self):
        """PKG131 Feature 3: fuzzy_find ranking, skip dirs, symlink skip, and confinement."""
        (self.ws / "agent_core" / "hud").mkdir(parents=True)
        (self.ws / "agent_core" / "hud" / "hud_slot_registry.py").write_text("# hud\n", encoding="utf-8")
        (self.ws / "agent_core" / "hud" / "slash_commands.py").write_text("# slash\n", encoding="utf-8")
        (self.ws / "__pycache__").mkdir()
        (self.ws / "__pycache__" / "hud_slot_registry.cpython-311.pyc").write_bytes(b"pyc")

        # Multi-token match ranks hud_slot_registry.py #1 and skips __pycache__
        r_ff = await self._run_tool("fuzzy_find", {"query": "hud slot", "max_results": 5})
        self.assertEqual(r_ff.exit_code, 0)
        self.assertIn("agent_core/hud/hud_slot_registry.py", r_ff.output_text)
        self.assertNotIn("__pycache__", r_ff.output_text)

        # Subsequence match ("slshcmd") finds slash_commands.py
        r_sub = await self._run_tool("fuzzy_find", {"query": "slshcmd"})
        self.assertEqual(r_sub.exit_code, 0)
        self.assertIn("slash_commands.py", r_sub.output_text)

        # Empty / oversized query rejected
        r_empty = await self._run_tool("fuzzy_find", {"query": "   "})
        self.assertEqual(r_empty.exit_code, 1)
        r_long = await self._run_tool("fuzzy_find", {"query": "a" * 300})
        self.assertEqual(r_long.exit_code, 1)

        # Confinement blocks traversal
        with self.assertRaises(AgentError) as ctx_trav:
            await self._run_tool("fuzzy_find", {"query": "passwd", "path": "../../etc"})
        self.assertEqual(ctx_trav.exception.code, E_AGENT_PATH_CONFINEMENT_VIOLATION)

    async def test_pkg131_operator_slash_checkpoints_tools_syntax(self):
        """PKG131 Feature 5: /checkpoints, /tools [filter], and /syntax [path] operator slash commands."""
        class _FakeSession:
            workspace_root_path = self.ws
            working_directory_path = self.ws
        class _FakeSM:
            def get_session(self, sid):
                return _FakeSession()
        class _FakeOrch:
            gatekeeper = self.gatekeeper
            session_manager = _FakeSM()
            provider_transport = None

        # Parse checks
        for line, expected_name in (
            ("/checkpoints 5", "checkpoints"),
            ("/tools bejson", "tools"),
            ("/syntax .", "syntax"),
        ):
            cmd = parse_operator_slash_command(line)
            self.assertIsNotNone(cmd)
            self.assertEqual(cmd.payload["name"], expected_name)

        # /checkpoints before and after creating a checkpoint
        out_cp_empty = execute_operator_slash_action("checkpoints", [], orchestrator=_FakeOrch(), session_uuid="s1")
        self.assertIn("no checkpoints", out_cp_empty)

        await self._run_tool("write_file", {"path": "a.py", "content": "x = 1\n"})
        await self._run_tool("write_file", {"path": "a.py", "content": "x = 2\n"})
        await self._run_tool("checkpoint", {"label": "cp-alpha"})
        out_cp = execute_operator_slash_action("checkpoints", ["5"], orchestrator=_FakeOrch(), session_uuid="s1")
        self.assertIn("cp-alpha", out_cp)
        self.assertIn("1 file(s)", out_cp)

        # /tools full & filtered
        out_tools_all = execute_operator_slash_action("tools", [], orchestrator=_FakeOrch(), session_uuid="s1")
        self.assertIn("(34/34)", out_tools_all)
        self.assertIn("[HIGH", out_tools_all)
        out_tools_flt = execute_operator_slash_action("tools", ["bejson"], orchestrator=_FakeOrch(), session_uuid="s1")
        self.assertIn("bejson_create", out_tools_flt)
        self.assertIn("bejson_delete_row", out_tools_flt)
        self.assertNotIn("fuzzy_find", out_tools_flt)

        # /syntax valid, invalid, and traversal denied
        out_syn_ok = execute_operator_slash_action("syntax", ["a.py"], orchestrator=_FakeOrch(), session_uuid="s1")
        self.assertIn("OK: 1 Python file(s)", out_syn_ok)
        (self.ws / "broken.py").write_text("if True print(1)\n", encoding="utf-8")
        out_syn_bad = execute_operator_slash_action("syntax", ["."], orchestrator=_FakeOrch(), session_uuid="s1")
        self.assertIn("SYNTAX ERRORS", out_syn_bad)
        self.assertIn("broken.py", out_syn_bad)
        out_syn_deny = execute_operator_slash_action("syntax", ["../../etc"], orchestrator=_FakeOrch(), session_uuid="s1")
        self.assertIn("syntax denied", out_syn_deny)

if __name__ == "__main__":
    unittest.main()
