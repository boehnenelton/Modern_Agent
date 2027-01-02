# Domains: [global, python, testing]
"""
test_phase6_orchestrator.py | Phase 6 Multi-session asynchronous orchestrator end-to-end tests (multi-session concurrency, tool loops, probe persistence, TC_CANCEL_01, tool-loop bound, shutdown, gating) | 10102 | 2026-11-17 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
"""
import asyncio
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Callable, Dict, List

PROJECT_ROOT_PATH = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT_PATH))
sys.dont_write_bytecode = True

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
    ACTOR_ROLE_TOOL, AGENT_STATE_IDLE, AGENT_STATE_TERMINATED,
    CredentialResolverInterface, ProviderRequest, ProviderResponse,
    ProviderTransportInterface, TURN_OUTCOME_CANCELLED,
    TURN_OUTCOME_COMPLETED, TURN_OUTCOME_FAILED, ToolCallRequest,
)


class _DummyCredentialResolver(CredentialResolverInterface):
    def resolve(self) -> tuple:
        return ("x-goog-api-key", "test-key")


class _ScriptedTransport(ProviderTransportInterface):
    """Deterministic async transport driven by a per-session handler function."""

    def __init__(self, handler: Callable[[ProviderRequest], ProviderResponse]):
        self.handler = handler
        self.call_counts: Dict[str, int] = {}

    async def complete(self, request: ProviderRequest) -> ProviderResponse:
        self.call_counts[request.session_uuid] = self.call_counts.get(request.session_uuid, 0) + 1
        result = self.handler(request)
        if asyncio.iscoroutine(result):
            return await result
        return result


class Phase6OrchestratorTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp_dir = Path(tempfile.mkdtemp()).resolve()
        self.db_dir = self.temp_dir / "db"
        self.data_dir = self.temp_dir / "data"
        self.config = ModularConfig.from_file().with_overrides(max_tool_iterations_per_turn=3)

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _build_orchestrator(self, transport_handler, config=None):
        cfg = config or self.config
        router = ComponentRouter(cfg)
        storage_stack = compose_storage_stack(router, self.db_dir)
        process_stack = compose_process_stack(router, storage_stack)
        session_stack = compose_session_stack(router, storage_stack, process_stack, self.data_dir)
        action_stack = compose_action_stack(router, storage_stack, process_stack, decision_callback=(lambda req, ass: asyncio.sleep(0, result="APPROVED")))
        provider_stack = ProviderStack(_DummyCredentialResolver(), _ScriptedTransport(transport_handler))
        loop_stack = compose_event_loop_stack(
            router, session_stack, provider_stack, action_stack, self.data_dir
        )
        return loop_stack.orchestrator, storage_stack, session_stack

    async def test_end_to_end_tool_cycle_and_probe_state_persistence(self):
        """Full turn executes write_file + bash cd/export, updates SessionStateContext, and commits shards."""
        def responder(req: ProviderRequest) -> ProviderResponse:
            tool_msgs = [m for m in req.messages if m.actor_role_enum == ACTOR_ROLE_TOOL]
            if len(tool_msgs) == 0:
                return ProviderResponse(
                    narrative_text="",
                    tool_calls=(
                        ToolCallRequest("c1", "write_file", {"path": "note.txt", "content": "agent-data"}),
                        ToolCallRequest("c2", "bash", {"command": "mkdir -p sub && cd sub && export CUSTOM_FLAG=active && cat ../note.txt"}),
                    ),
                    finish_reason="STOP",
                    token_count_metric=15,
                )
            return ProviderResponse(
                narrative_text=f"Completed with: {tool_msgs[-1].content_text.strip()}",
                tool_calls=(),
                finish_reason="STOP",
                token_count_metric=20,
            )

        orchestrator, storage_stack, session_stack = self._build_orchestrator(responder)
        await orchestrator.start()
        ctx = await orchestrator.open_session("sess-e2e")
        outcome = await orchestrator.run_turn("sess-e2e", "create note and enter sub")

        self.assertEqual(outcome.outcome_enum, TURN_OUTCOME_COMPLETED)
        self.assertEqual(outcome.tool_iterations, 1)
        self.assertIn("agent-data", outcome.final_text)

        updated_ctx = session_stack.session_manager.get_session("sess-e2e")
        self.assertEqual(updated_ctx.state_enum, AGENT_STATE_IDLE)
        self.assertEqual(updated_ctx.working_directory_path, (ctx.working_directory_path / "sub").resolve())
        self.assertEqual(updated_ctx.environment_variable_map.get("CUSTOM_FLAG"), "active")

        # Verify TURNS, AUDIT, and PROCESS shards all have valid hash chains and row digests
        for shard_kind in ("TURNS", "AUDIT", "PROCESS"):
            storage_stack.shard_store.verify_chain("sess-e2e", shard_kind)
            shards = storage_stack.shard_store.load_shards("sess-e2e", shard_kind)
            self.assertGreaterEqual(len(shards[0]["Values"]), 1)

    async def test_multi_session_concurrent_isolation(self):
        """4 sessions execute bash & file tool loops concurrently with strict workspace and env isolation."""
        def responder(req: ProviderRequest) -> ProviderResponse:
            sid = req.session_uuid
            tool_msgs = [m for m in req.messages if m.actor_role_enum == ACTOR_ROLE_TOOL]
            if not tool_msgs:
                return ProviderResponse(
                    narrative_text="",
                    tool_calls=(ToolCallRequest(
                        f"call_{sid}",
                        "bash",
                        {"command": f"echo {sid} > id.txt && export SESS_TAG={sid} && cat id.txt"},
                    ),),
                    finish_reason="STOP",
                )
            return ProviderResponse(
                narrative_text=f"done:{tool_msgs[-1].content_text.strip()}",
                tool_calls=(),
                finish_reason="STOP",
            )

        orchestrator, storage_stack, session_stack = self._build_orchestrator(responder)
        await orchestrator.start()
        session_ids = [f"concurrent-{idx}" for idx in range(4)]
        for sid in session_ids:
            await orchestrator.open_session(sid)

        outcomes = await asyncio.gather(*(orchestrator.run_turn(sid, f"go {sid}") for sid in session_ids))
        for sid, outcome in zip(session_ids, outcomes):
            self.assertEqual(outcome.outcome_enum, TURN_OUTCOME_COMPLETED)
            self.assertEqual(outcome.final_text, f"done:{sid}")
            ctx = session_stack.session_manager.get_session(sid)
            self.assertEqual(ctx.state_enum, AGENT_STATE_IDLE)
            self.assertEqual(ctx.environment_variable_map.get("SESS_TAG"), sid)
            self.assertEqual((ctx.working_directory_path / "id.txt").read_text().strip(), sid)
            storage_stack.shard_store.verify_chain(sid, "TURNS")
            storage_stack.shard_store.verify_chain(sid, "AUDIT")

    async def test_tc_cancel_01_single_session_cancel_leaves_sibling_intact(self):
        """Canceling a slow subprocess turn in session A writes CANCELLED audit row and does not disturb session B."""
        def responder(req: ProviderRequest) -> ProviderResponse:
            tool_msgs = [m for m in req.messages if m.actor_role_enum == ACTOR_ROLE_TOOL]
            if not tool_msgs:
                cmd = "sleep 30" if req.session_uuid == "sess-slow" else "echo fast-ok"
                return ProviderResponse(
                    narrative_text="",
                    tool_calls=(ToolCallRequest("c1", "bash", {"command": cmd}),),
                    finish_reason="STOP",
                )
            return ProviderResponse(
                narrative_text=f"finished:{tool_msgs[-1].content_text.strip()}",
                tool_calls=(),
                finish_reason="STOP",
            )

        orchestrator, storage_stack, session_stack = self._build_orchestrator(responder)
        await orchestrator.start()
        await orchestrator.open_session("sess-slow")
        await orchestrator.open_session("sess-fast")

        slow_task = asyncio.create_task(orchestrator.run_turn("sess-slow", "run slow"))
        fast_task = asyncio.create_task(orchestrator.run_turn("sess-fast", "run fast"))

        fast_outcome = await fast_task
        self.assertEqual(fast_outcome.outcome_enum, TURN_OUTCOME_COMPLETED)
        self.assertEqual(fast_outcome.final_text, "finished:fast-ok")

        # Wait briefly so sess-slow is inside EXECUTING_SUBPROCESS, then cancel it
        await asyncio.sleep(0.25)
        cancelled = await orchestrator.cancel_turn("sess-slow")
        self.assertTrue(cancelled)
        slow_outcome = await slow_task
        self.assertEqual(slow_outcome.outcome_enum, TURN_OUTCOME_CANCELLED)
        self.assertEqual(slow_outcome.error_code, errors.E_AGENT_TURN_CANCELLED)

        # Session slow recovered to IDLE and recorded a CANCELLED audit completion row
        slow_ctx = session_stack.session_manager.get_session("sess-slow")
        self.assertEqual(slow_ctx.state_enum, AGENT_STATE_IDLE)
        audit_shards = storage_stack.shard_store.load_shards("sess-slow", "AUDIT")
        phases = [row[3] for row in audit_shards[0]["Values"]]
        self.assertIn("INTENT", phases)
        self.assertIn("CANCELLED", phases)

    async def test_tool_loop_bound_enforced_across_real_turn_cycle(self):
        """Infinite tool-calling model hits E_AGENT_TOOL_LOOP_DEPTH_EXCEEDED (555) and session recovers to IDLE."""
        def endless_tool_responder(_req: ProviderRequest) -> ProviderResponse:
            return ProviderResponse(
                narrative_text="",
                tool_calls=(ToolCallRequest("c_loop", "bash", {"command": "true"}),),
                finish_reason="STOP",
            )

        orchestrator, _, session_stack = self._build_orchestrator(endless_tool_responder)
        await orchestrator.start()
        await orchestrator.open_session("sess-loop")
        outcome = await orchestrator.run_turn("sess-loop", "loop forever")
        self.assertEqual(outcome.outcome_enum, TURN_OUTCOME_FAILED)
        self.assertEqual(outcome.error_code, errors.E_AGENT_TOOL_LOOP_DEPTH_EXCEEDED)
        self.assertEqual(session_stack.session_manager.get_session("sess-loop").state_enum, AGENT_STATE_IDLE)

    async def test_graceful_shutdown_and_gating(self):
        orchestrator, _, session_stack = self._build_orchestrator(
            lambda _r: ProviderResponse("ok", (), "STOP")
        )
        await orchestrator.start()
        await orchestrator.open_session("sess-shut")
        await orchestrator.shutdown()
        self.assertEqual(
            session_stack.session_manager.get_session("sess-shut").state_enum,
            AGENT_STATE_TERMINATED,
        )
        with self.assertRaises(errors.AgentError) as caught:
            await orchestrator.run_turn("sess-shut", "after shutdown")
        self.assertEqual(caught.exception.code, errors.E_AGENT_SHUTDOWN_IN_PROGRESS)

        # Subsystem gate cascade check
        disabled_cfg = self.config.with_overrides(subsystem__event_loop__enabled=False)
        with self.assertRaises(errors.AgentError) as c_gate:
            self._build_orchestrator(lambda _r: ProviderResponse("ok", (), "STOP"), config=disabled_cfg)
        self.assertEqual(c_gate.exception.code, errors.E_AGENT_GATE_DISABLED_CASCADE)


if __name__ == "__main__":
    unittest.main()
