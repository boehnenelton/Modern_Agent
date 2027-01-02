# Domains: [global, python, testing]
"""
test_phase9_ai_core_e2e.py | Phase 4 end-to-end: orchestrator + AICoreProviderTransport (real AI_Core dispatcher, scripted Gemini wire) through Gatekeeper, Supervisor, probe and hash-chained shards; XML channel; loop ceiling; cancellation leaves no orphans | 10102 | 2026-11-17 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | f2a9c5d7-0b36-4e18-a4c9-7d1e8b3f6052
"""
import asyncio
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from ai_core_test_support import build_adapter, call_response, text_response  # noqa: E402
from agent_core import lib_bejson_modern_agent_errors as errors  # noqa: E402
from agent_core.primitives.lib_bejson_modern_agent_config import ModularConfig  # noqa: E402
from agent_core.registry.lib_bejson_modern_agent_action_composer import compose_action_stack  # noqa: E402
from agent_core.registry.lib_bejson_modern_agent_component_router import ComponentRouter  # noqa: E402
from agent_core.registry.lib_bejson_modern_agent_event_loop_composer import compose_event_loop_stack  # noqa: E402
from agent_core.registry.lib_bejson_modern_agent_process_composer import compose_process_stack  # noqa: E402
from agent_core.registry.lib_bejson_modern_agent_provider_composer import ProviderStack  # noqa: E402
from agent_core.registry.lib_bejson_modern_agent_session_composer import compose_session_stack  # noqa: E402
from agent_core.registry.lib_bejson_modern_agent_storage_composer import compose_storage_stack  # noqa: E402
from agent_core.spi.lib_bejson_modern_agent_interfaces import (  # noqa: E402
    AGENT_STATE_IDLE, TURN_OUTCOME_CANCELLED, TURN_OUTCOME_COMPLETED, TURN_OUTCOME_FAILED,
)
from ai_core_test_support import FixedCredentialResolver  # noqa: E402


def _live_processes_with(marker: str) -> list:
    found = []
    for entry in Path("/proc").iterdir():
        if entry.name.isdigit():
            try:
                if marker in (entry / "cmdline").read_bytes().decode("utf-8", "replace"):
                    found.append(entry.name)
            except OSError:
                continue
    return found


class E2EBase(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.db_dir, self.data_dir = self.tmp / "db", self.tmp / "data"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def build(self, script, max_iterations=16, **adapter_options):
        adapter, wire = build_adapter(script, self.tmp, **adapter_options)
        config = ModularConfig.from_file().with_overrides(max_tool_iterations_per_turn=max_iterations)
        router = ComponentRouter(config)
        storage = compose_storage_stack(router, self.db_dir)
        process = compose_process_stack(router, storage)
        session = compose_session_stack(router, storage, process, self.data_dir)
        action = compose_action_stack(router, storage, process, decision_callback=(lambda req, ass: asyncio.sleep(0, result="APPROVED")))
        loop = compose_event_loop_stack(router, session, ProviderStack(FixedCredentialResolver(), adapter), action, self.data_dir)
        return loop.orchestrator, storage, session, wire


class NativeE2ETests(E2EBase):
    async def test_multi_turn_native_calls_through_gatekeeper_supervisor_and_shards(self):
        script = [
            call_response(("write_file", {"path": "note.txt", "content": "agent-data"}), ("bash", {"command": "cat note.txt"}),
                          text="Working.", signature="SIG-A"),
            call_response(("read_file", {"path": "note.txt"})),
            text_response("All done: agent-data"),
        ]
        orchestrator, storage, session, wire = self.build(script)
        await orchestrator.start()
        await orchestrator.open_session("e2e")
        outcome = await orchestrator.run_turn("e2e", "write a note and read it")
        self.assertEqual(outcome.outcome_enum, TURN_OUTCOME_COMPLETED)
        self.assertEqual(outcome.tool_iterations, 2)
        self.assertEqual(outcome.final_text, "All done: agent-data")
        self.assertEqual(len(wire.requests), 3)
        # The thought signature from turn 1 is echoed verbatim on turns 2 and 3.
        for later in wire.requests[1:]:
            self.assertEqual(later["contents"][1]["parts"][-1]["thoughtSignature"], "SIG-A")
        # Parallel tool results travelled as one user content with two functionResponse parts.
        self.assertEqual(len(wire.requests[1]["contents"][2]["parts"]), 2)
        ctx = session.session_manager.get_session("e2e")
        self.assertEqual(ctx.state_enum, AGENT_STATE_IDLE)
        self.assertEqual((ctx.working_directory_path / "note.txt").read_text(), "agent-data")
        for kind in ("TURNS", "AUDIT", "PROCESS"):
            storage.shard_store.verify_chain("e2e", kind)
        phases = [row[3] for shard in storage.shard_store.load_shards("e2e", "AUDIT") for row in shard["Values"]]
        self.assertGreaterEqual(phases.count("INTENT"), 3)
        self.assertEqual(phases.count("INTENT"), phases.count("COMPLETED"))

    async def test_tool_loop_ceiling_applies_with_the_adapter(self):
        orchestrator, _, session, wire = self.build([call_response(("bash", {"command": "true"}))], max_iterations=3)
        await orchestrator.start()
        await orchestrator.open_session("loop")
        outcome = await orchestrator.run_turn("loop", "never stop")
        self.assertEqual(outcome.outcome_enum, TURN_OUTCOME_FAILED)
        self.assertEqual(outcome.error_code, errors.E_AGENT_TOOL_LOOP_DEPTH_EXCEEDED)
        self.assertEqual(session.session_manager.get_session("loop").state_enum, AGENT_STATE_IDLE)

    async def test_default_ceiling_is_sixteen(self):
        self.assertEqual(ModularConfig.from_file().get("max_tool_iterations_per_turn", 16), 16)

    async def test_unknown_tool_from_model_fails_the_turn_and_session_recovers(self):
        orchestrator, _, session, _ = self.build([call_response(("format_disk", {}))])
        await orchestrator.start()
        await orchestrator.open_session("bad")
        outcome = await orchestrator.run_turn("bad", "do it")
        self.assertEqual(outcome.outcome_enum, TURN_OUTCOME_FAILED)
        self.assertEqual(outcome.error_code, errors.E_AGENT_UNKNOWN_TOOL)
        self.assertEqual(session.session_manager.get_session("bad").state_enum, AGENT_STATE_IDLE)

    async def test_cancellation_leaves_no_orphan_processes(self):
        marker = "1240"
        orchestrator, _, session, _ = self.build([call_response(("bash", {"command": f"(sleep {marker} &); sleep {marker}"})), text_response("x")])
        await orchestrator.start()
        await orchestrator.open_session("cancel")
        task = asyncio.create_task(orchestrator.run_turn("cancel", "sleep"))
        await asyncio.sleep(0.8)
        self.assertTrue(await orchestrator.cancel_turn("cancel"))
        outcome = await task
        self.assertEqual(outcome.outcome_enum, TURN_OUTCOME_CANCELLED)
        await asyncio.sleep(0.3)
        self.assertEqual([pid for pid in _live_processes_with(f"sleep\x00{marker}")], [])


class XmlChannelE2ETests(E2EBase):
    async def test_xml_actions_execute_through_the_same_gatekeeper_path(self):
        script = [
            text_response("Writing.\n<write_file path=\"x.txt\"><![CDATA[via-xml]]></write_file>\n<exec><![CDATA[cat x.txt]]></exec>"),
            text_response("Finished: via-xml"),
        ]
        orchestrator, storage, session, wire = self.build(script, tool_channel="xml", action_tags_enabled=True)
        await orchestrator.start()
        await orchestrator.open_session("xml")
        outcome = await orchestrator.run_turn("xml", "go")
        self.assertEqual(outcome.outcome_enum, TURN_OUTCOME_COMPLETED)
        self.assertEqual(outcome.tool_iterations, 1)
        self.assertNotIn("tools", wire.requests[0])  # no native declarations on the XML channel
        self.assertIn("<exec>", wire.requests[0]["systemInstruction"]["parts"][0]["text"])
        results_turn = wire.requests[1]["contents"][-1]["parts"][0]["text"]
        self.assertIn("<tool_output", results_turn)
        self.assertIn("via-xml", results_turn)
        self.assertEqual((session.session_manager.get_session("xml").working_directory_path / "x.txt").read_text(), "via-xml")
        storage.shard_store.verify_chain("xml", "AUDIT")

    async def test_malformed_tag_aborts_the_turn_and_executes_nothing(self):
        script = [text_response("<write_file path=\"leak.txt\"><![CDATA[x]]></write_file>\n<exec><![CDATA[ls]]>")]
        orchestrator, _, session, _ = self.build(script, tool_channel="xml", action_tags_enabled=True)
        await orchestrator.start()
        ctx = await orchestrator.open_session("partial")
        outcome = await orchestrator.run_turn("partial", "go")
        self.assertEqual(outcome.outcome_enum, TURN_OUTCOME_FAILED)
        self.assertEqual(outcome.error_code, errors.E_AGENT_ACTION_PARSE_FAILED)
        self.assertFalse((ctx.working_directory_path / "leak.txt").exists())  # the first, valid tag did not run

    async def test_truncated_xml_response_is_rejected(self):
        script = [{"candidates": [{"content": {"parts": [{"text": "<exec><![CDATA[echo hi]]></exec>"}]}, "finishReason": "MAX_TOKENS"}]}]
        orchestrator, *_ = self.build(script, tool_channel="xml", action_tags_enabled=True)
        await orchestrator.start()
        await orchestrator.open_session("trunc")
        outcome = await orchestrator.run_turn("trunc", "go")
        self.assertEqual(outcome.error_code, errors.E_AGENT_ACTION_PARSE_FAILED)


if __name__ == "__main__":
    unittest.main()
