# Domains: [global, python, testing]
"""
test_pkg146_five_stage_compaction.py | Verification suite for Five-Stage Pre-Call Compaction Pipeline & Microcompact Blob Spill integrated into MultiSessionOrchestrator | 10110 | 2026-12-20 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | 9a1c7e42-3b68-4f50-8d29-1e4a7c9b6f12
"""
from __future__ import annotations

import asyncio
from dataclasses import replace
import tempfile
import unittest
from pathlib import Path
from typing import Any, List, Optional

from agent_core.event_loop.lib_bejson_modern_agent_compactor import (
    ContextCompactor,
)
from agent_core.event_loop.lib_bejson_modern_agent_event_loop import MultiSessionOrchestrator
from agent_core.spi.lib_bejson_modern_agent_interfaces import (
    ACTOR_ROLE_MODEL,
    ACTOR_ROLE_TOOL,
    ACTOR_ROLE_USER,
    ProviderMessage,
    ProviderRequest,
    ProviderResponse,
    ToolCallRequest,
    SessionStateContext,
    TurnRequest,
)


def _user(text: str) -> ProviderMessage:
    return ProviderMessage(actor_role_enum=ACTOR_ROLE_USER, content_text=text)


def _model(text: str = "", tool_calls: tuple = ()) -> ProviderMessage:
    return ProviderMessage(actor_role_enum=ACTOR_ROLE_MODEL, content_text=text, tool_calls=tool_calls)


def _tool(text: str, call_id: str = "c1", tool_name: str = "read_file") -> ProviderMessage:
    return ProviderMessage(
        actor_role_enum=ACTOR_ROLE_TOOL,
        content_text=text,
        tool_result_call_identifier=call_id,
        tool_result_tool_name=tool_name,
    )


class _StubSessionManager:
    def __init__(self, ws: Path) -> None:
        self._ws = ws
        self._ctx = SessionStateContext(
            session_uuid="sess-compact-1",
            working_directory_path=ws,
            environment_variable_map={},
            active_turn_uuid="",
            context_version=1,
            state_enum="IDLE",
            owner_pid=1,
            owner_start_ticks=1,
        )

    def get_session(self, session_uuid: str) -> SessionStateContext:
        return self._ctx

    async def transition_state(self, session_uuid: str, next_state: str) -> None:
        self._ctx = replace(self._ctx, state_enum=next_state)

    async def commit_turn(self, session_uuid: str, turn_req: TurnRequest) -> None:
        return None


class _StubReconciler:
    async def reconcile_startup(self) -> dict:
        return {}


class _StubGatekeeper:
    require_confirmation_from = "HIGH"


class _StubToolExecutor:
    def tool_declarations(self) -> tuple:
        return ()


class _CapturingTransport:
    def __init__(self) -> None:
        self.seen_requests: List[ProviderRequest] = []

    async def complete(self, request: ProviderRequest) -> ProviderResponse:
        self.seen_requests.append(request)
        return ProviderResponse(narrative_text="Acknowledged.", tool_calls=(), finish_reason="STOP", token_count_metric=12)


class Pkg146FiveStageCompactionTests(unittest.TestCase):
    def test_01_stage1_under_budget_no_op(self) -> None:
        compactor = ContextCompactor()
        msgs = [_user("hi"), _model("hello")]
        with tempfile.TemporaryDirectory() as td:
            out, report = compactor.compact_messages(msgs, token_budget=10000, blob_dir=Path(td))
        self.assertEqual(out, msgs)
        self.assertEqual(report.stages_applied, ())
        self.assertEqual(report.blobs_spilled, 0)

    def test_02_stage2_microcompact_atomic_blob_spill_and_dedup(self) -> None:
        compactor = ContextCompactor()
        big_output = "HEADER-" + ("X" * 5000) + "-FOOTER"
        msgs = [
            _user("turn 1"),
            _tool(big_output, call_id="c1", tool_name="read_file"),
            _user("turn 2"),
            _model("ok 2"),
            _user("turn 3"),
            _model("ok 3"),
        ]
        with tempfile.TemporaryDirectory() as td:
            blob_dir = Path(td) / "blobs"
            out, report = compactor.compact_messages(msgs, token_budget=100000, blob_dir=blob_dir)
            self.assertEqual(report.stages_applied, ("microcompact",))
            self.assertEqual(report.blobs_spilled, 1)
            self.assertEqual(len(report.blob_paths), 1)
            blob_file = Path(report.blob_paths[0])
            self.assertTrue(blob_file.is_file())
            self.assertEqual(blob_file.read_text(encoding="utf-8"), big_output)
            self.assertIn("[MICROCOMPACT:", out[1].content_text)
            self.assertIn("HEADER-", out[1].content_text)
            self.assertIn("-FOOTER", out[1].content_text)
            self.assertLess(len(out[1].content_text), 1000)

            # Second pass on already-spilled message must be idempotent
            out2, report2 = compactor.compact_messages(out, token_budget=100000, blob_dir=blob_dir)
            self.assertEqual(report2.blobs_spilled, 0)
            self.assertEqual(out2, out)

    def test_03_stage2_protects_recent_two_turns(self) -> None:
        compactor = ContextCompactor()
        big_output = "Z" * 5000
        msgs = [
            _user("recent turn 1"),
            _tool(big_output, call_id="c1"),
            _user("recent turn 2"),
        ]
        with tempfile.TemporaryDirectory() as td:
            out, report = compactor.compact_messages(msgs, token_budget=100000, blob_dir=Path(td))
        self.assertEqual(report.blobs_spilled, 0)
        self.assertEqual(out[1].content_text, big_output)

    def test_04_stage3_snip_superseded_duplicate_reads_above_65pct(self) -> None:
        compactor = ContextCompactor()
        tc1 = ToolCallRequest(call_identifier="c1", tool_name="read_file", arguments={"path": "src/app.py"})
        tc2 = ToolCallRequest(call_identifier="c2", tool_name="read_file", arguments={"path": "src/app.py"})
        msgs = [
            _user("read app"),
            _model("", tool_calls=(tc1,)),
            _tool("A" * 1600, call_id="c1", tool_name="read_file"),
            _user("read app again"),
            _model("", tool_calls=(tc2,)),
            _tool("B" * 1600, call_id="c2", tool_name="read_file"),
        ]
        # Total chars ~3300 -> ~825 tokens; with budget=1100 utilization is ~75% (>65%, <78%)
        out, report = compactor.compact_messages(msgs, token_budget=1100)
        self.assertIn("snip", report.stages_applied)
        self.assertEqual(report.snipped_count, 1)
        self.assertIn("[SNIPPED:", out[2].content_text)
        self.assertEqual(out[5].content_text, "B" * 1600)

    def test_05_stage4_context_collapse_older_tool_loops_above_78pct(self) -> None:
        compactor = ContextCompactor()
        tc1 = ToolCallRequest(call_identifier="c1", tool_name="bash", arguments={"command": "ls"})
        msgs = [
            _user("turn 1"),
            _model("", tool_calls=(tc1,)),
            _tool("output " * 200, call_id="c1", tool_name="bash"),
            _user("turn 2"),
            _model("reply 2"),
            _user("turn 3"),
            _model("reply 3"),
            _user("turn 4"),
            _model("reply 4"),
            _user("turn 5"),
            _model("reply 5"),
        ]
        # ~1500 chars -> ~375 tokens; budget=450 -> ~83% (>78%, <88%)
        out, report = compactor.compact_messages(msgs, token_budget=450)
        self.assertIn("context_collapse", report.stages_applied)
        self.assertGreater(report.collapsed_count, 0)
        self.assertTrue(any("[COLLAPSED TOOL LOOP:" in m.content_text for m in out))
        # Last 4 user turns remain verbatim
        self.assertEqual(out[-1].content_text, "reply 5")

    def test_06_stage5_autocompact_preserves_checklist_files_and_errors(self) -> None:
        compactor = ContextCompactor()
        msgs = [
            _user("Work on agent_core/service/app.py:\n- [x] Init module\n- [ ] Fix timeout"),
            _model("Encountered Error: timeout waiting for socket in agent_core/service/app.py " + ("x" * 2000)),
            _user("turn 2"),
            _model("ok 2"),
            _user("turn 3"),
            _model("ok 3"),
            _user("turn 4"),
            _model("ok 4"),
            _user("turn 5"),
            _model("ok 5"),
        ]
        # ~2200 chars -> ~550 tokens; budget=500 -> >100% (>88%)
        out, report = compactor.compact_messages(msgs, token_budget=500)
        self.assertTrue(report.auto_compacted)
        self.assertIn("auto_compact", report.stages_applied)
        summary = out[0].content_text
        self.assertIn("[AUTO-COMPACT SUMMARY:", summary)
        self.assertIn("- [ ] Fix timeout", summary)
        self.assertIn("agent_core/service/app.py", summary)
        self.assertIn("Error: timeout", summary)
        # Recent 4 turns preserved verbatim
        self.assertEqual(out[-1].content_text, "ok 5")

    def test_07_orchestrator_pre_call_compaction_integration(self) -> None:
        async def _run() -> None:
            with tempfile.TemporaryDirectory() as td:
                root = Path(td)
                ws = root / "ws"
                ws.mkdir()
                transport = _CapturingTransport()
                orch = MultiSessionOrchestrator(
                    session_manager=_StubSessionManager(ws),
                    reconciler=_StubReconciler(),
                    provider_transport=transport,
                    gatekeeper=_StubGatekeeper(),
                    tool_executor=_StubToolExecutor(),
                    data_root_path=root / "data",
                    context_token_budget=100000,
                )
                # Pre-populate session with an older oversized tool output
                orch._session_messages["sess-compact-1"] = [
                    _user("turn 1"),
                    _tool("BIG-" + ("Q" * 5000) + "-END", call_id="c1"),
                    _user("turn 2"),
                    _model("reply 2"),
                ]
                outcome = await orch.run_turn("sess-compact-1", "turn 3 prompt")
                self.assertEqual(outcome.final_text, "Acknowledged.")
                self.assertEqual(len(transport.seen_requests), 1)
                sent_msgs = transport.seen_requests[0].messages
                self.assertIn("[MICROCOMPACT:", sent_msgs[1].content_text)
                rep = orch.last_compaction_report("sess-compact-1")
                self.assertIsNotNone(rep)
                assert rep is not None
                self.assertEqual(rep.blobs_spilled, 1)
                self.assertTrue(Path(rep.blob_paths[0]).is_file())

        asyncio.run(_run())

    def test_08_missing_blob_dir_created_atomically(self) -> None:
        compactor = ContextCompactor()
        msgs = [_user("t1"), _tool("M" * 4500), _user("t2"), _user("t3")]
        with tempfile.TemporaryDirectory() as td:
            nested_blobs = Path(td) / "deep" / "nested" / "blobs"
            self.assertFalse(nested_blobs.exists())
            _, report = compactor.compact_messages(msgs, token_budget=50000, blob_dir=nested_blobs)
            self.assertEqual(report.blobs_spilled, 1)
            self.assertTrue(nested_blobs.is_dir())


if __name__ == "__main__":
    unittest.main()
