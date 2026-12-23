# Domains: [global, python, testing]
"""
test_phase3_session.py | Phase 3 Session, Turn Graph, Recovery, Cancellation tests | 10102 | 2026-11-10 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
Covers: TC_STATE_01, TC_STATE_02, TC_STATE_04, TC_STATE_06, TC_STATE_07, TC_REC_01, blob spill, and gating.
"""
import asyncio
import os
import shutil
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

PROJECT_ROOT_PATH = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT_PATH))
sys.dont_write_bytecode = True

from agent_core import lib_bejson_modern_agent_errors as errors  # noqa: E402
from agent_core.primitives.lib_bejson_modern_agent_config import ModularConfig  # noqa: E402
from agent_core.registry.lib_bejson_modern_agent_component_router import ComponentRouter  # noqa: E402
from agent_core.registry.lib_bejson_modern_agent_process_composer import compose_process_stack  # noqa: E402
from agent_core.registry.lib_bejson_modern_agent_session_composer import compose_session_stack  # noqa: E402
from agent_core.registry.lib_bejson_modern_agent_storage_composer import compose_storage_stack  # noqa: E402
from agent_core.spi.lib_bejson_modern_agent_interfaces import (  # noqa: E402
    AGENT_STATE_ANALYZING_ACTION, AGENT_STATE_AWAITING_CONFIRMATION,
    AGENT_STATE_CANCELLING, AGENT_STATE_COMMITTING_TURN_TRANSACTION,
    AGENT_STATE_DISPATCHING_PROVIDER, AGENT_STATE_EXECUTING_SUBPROCESS,
    AGENT_STATE_IDLE, AGENT_STATE_OUTCOME_RECORDED, AGENT_STATE_RECORDING_INTENT,
    AGENT_STATE_RECOVERING_ERROR, AGENT_STATE_STREAMING_RESPONSE,
    AGENT_STATE_TERMINATED, AGENT_STATE_TERMINATING, AGENT_STATE_UNINITIALIZED,
    AGENT_STATE_USER_PROMPT_INGESTED, AUDIT_PHASE_COMPLETED,
    AuditCompletionRequest, AuditIntentRequest, ProcessRequest,
    SIDE_EFFECT_MUTATING, SIDE_EFFECT_READ_ONLY, TurnRequest,
)


class Phase3SessionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.db_dir = Path(self.temp_dir) / "db"
        self.data_dir = Path(self.temp_dir) / "data"
        self.config = ModularConfig.from_file().with_overrides(
            payload_inline_cap=1024,
            max_tool_iterations_per_turn=4,
        )
        self.router = ComponentRouter(self.config)
        self.storage_stack = compose_storage_stack(self.router, self.db_dir)
        self.process_stack = compose_process_stack(self.router, self.storage_stack)
        self.session_stack = compose_session_stack(
            self.router, self.storage_stack, self.process_stack, self.data_dir
        )
        self.manager = self.session_stack.session_manager
        self.reconciler = self.session_stack.reconciler

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    async def test_session_creation_and_hydration(self):
        session_uuid = str(uuid.uuid4())
        ctx = await self.manager.create_session(
            working_directory_path=self.data_dir / "sessions" / session_uuid / "work",
            environment={"AGENT_ENV": "test"},
            session_uuid=session_uuid,
        )
        self.assertEqual(ctx.session_uuid, session_uuid)
        self.assertEqual(ctx.state_enum, AGENT_STATE_IDLE)
        self.assertEqual(ctx.context_version, 1)

        hydrated = self.manager.get_session(session_uuid)
        self.assertEqual(hydrated.session_uuid, session_uuid)
        self.assertEqual(hydrated.context_version, 1)

    async def test_tc_state_02_cas_context_swap_and_isolation(self):
        """CAS rejects stale context version writes; concurrent sessions run independently."""
        session_a = str(uuid.uuid4())
        session_b = str(uuid.uuid4())
        ctx_a = await self.manager.create_session(self.data_dir / "a", {}, session_a)
        ctx_b = await self.manager.create_session(self.data_dir / "b", {}, session_b)

        # Successful CAS update on A
        ctx_a_next = ctx_a.with_updates(state_enum=AGENT_STATE_USER_PROMPT_INGESTED)
        await self.manager.swap_context(ctx_a, ctx_a_next)

        # Stale CAS update on A using original ctx_a must fail with E_AGENT_SESSION_ISOLATION_BREACH
        with self.assertRaises(errors.AgentError) as caught:
            await self.manager.swap_context(ctx_a, ctx_a_next)
        self.assertEqual(caught.exception.code, errors.E_AGENT_SESSION_ISOLATION_BREACH)

        # Session B is untouched and at version 1
        self.assertEqual(self.manager.get_session(session_b).context_version, 1)

    async def test_tc_state_07_state_transitions_and_fuzz(self):
        """Verify legal transitions advance and illegal transitions raise E_AGENT_INVALID_STATE_TRANSITION."""
        session_uuid = str(uuid.uuid4())
        ctx = await self.manager.create_session(self.data_dir / "work", {}, session_uuid)

        # Legal path: IDLE -> USER_PROMPT_INGESTED -> DISPATCHING_PROVIDER
        ctx1 = await self.manager.transition_state(session_uuid, AGENT_STATE_USER_PROMPT_INGESTED)
        self.assertEqual(ctx1.state_enum, AGENT_STATE_USER_PROMPT_INGESTED)

        ctx2 = await self.manager.transition_state(session_uuid, AGENT_STATE_DISPATCHING_PROVIDER)
        self.assertEqual(ctx2.state_enum, AGENT_STATE_DISPATCHING_PROVIDER)

        # Illegal leap: DISPATCHING_PROVIDER directly to TERMINATED
        with self.assertRaises(errors.AgentError) as caught:
            await self.manager.transition_state(session_uuid, AGENT_STATE_TERMINATED)
        self.assertEqual(caught.exception.code, errors.E_AGENT_INVALID_STATE_TRANSITION)

    async def test_tc_state_06_tool_loop_bound_enforced(self):
        """Tool loop counter raises E_AGENT_TOOL_LOOP_DEPTH_EXCEEDED when bound is reached."""
        session_uuid = str(uuid.uuid4())
        await self.manager.create_session(self.data_dir / "work", {}, session_uuid)

        # Bound set to 4 in setUp. Simulate 4 iterations
        for _ in range(4):
            # COMMITTING_TURN_TRANSACTION -> DISPATCHING_PROVIDER
            self.session_stack.state_machine.validate_transition(
                session_uuid, AGENT_STATE_COMMITTING_TURN_TRANSACTION, AGENT_STATE_DISPATCHING_PROVIDER
            )

        # 5th iteration must exceed cap
        with self.assertRaises(errors.AgentError) as caught:
            self.session_stack.state_machine.validate_transition(
                session_uuid, AGENT_STATE_COMMITTING_TURN_TRANSACTION, AGENT_STATE_DISPATCHING_PROVIDER
            )
        self.assertEqual(caught.exception.code, errors.E_AGENT_TOOL_LOOP_DEPTH_EXCEEDED)

    async def test_turn_commit_and_blob_spill(self):
        """Turn payloads under cap stay inline; payloads exceeding cap spill to content-addressed blobs."""
        session_uuid = str(uuid.uuid4())
        await self.manager.create_session(self.data_dir / "work", {}, session_uuid)

        # Inline turn
        small_text = "small turn text"
        turn1_id = await self.manager.commit_turn(session_uuid, TurnRequest(payload_content_text=small_text))
        shards = self.storage_stack.shard_store.load_shards(session_uuid, "TURNS")
        self.assertEqual(shards[0]["Values"][0][3], small_text)
        self.assertEqual(shards[0]["Values"][0][4], "")  # no blob

        # Oversized turn (cap = 1024 bytes)
        large_text = "x" * 2048
        turn2_id = await self.manager.commit_turn(session_uuid, TurnRequest(payload_content_text=large_text))
        shards = self.storage_stack.shard_store.load_shards(session_uuid, "TURNS")
        row2 = shards[0]["Values"][1]
        self.assertEqual(row2[3], "")  # inline text empty
        blob_sha = row2[4]
        self.assertTrue(len(blob_sha) == 64)
        blob_file = self.data_dir / "sessions" / session_uuid / "blobs" / blob_sha
        self.assertTrue(blob_file.exists())
        self.assertEqual(blob_file.read_text(), large_text)

    async def test_tc_state_01_revert_lock_prevents_branching_across_mutations(self):
        """Mutating intent creates a revert lock; branching from parent older than head is rejected."""
        session_uuid = str(uuid.uuid4())
        await self.manager.create_session(self.data_dir / "work", {}, session_uuid)

        # Turn 1: read-only
        t1 = await self.manager.commit_turn(session_uuid, TurnRequest(payload_content_text="turn 1"))
        await self.manager.record_intent(session_uuid, AuditIntentRequest(
            turn_uuid=t1, tool_name="cat", surface_enum="BASH_SHELL",
            sanitized_arguments_json="{}", risk_level_enum="READ_ONLY",
            confirmation_status_enum="NOT_REQUIRED", side_effect_class_enum=SIDE_EFFECT_READ_ONLY,
        ))

        # Turn 2: mutating action
        t2 = await self.manager.commit_turn(session_uuid, TurnRequest(payload_content_text="turn 2", parent_uuid=t1))
        intent2 = await self.manager.record_intent(session_uuid, AuditIntentRequest(
            turn_uuid=t2, tool_name="rm", surface_enum="BASH_SHELL",
            sanitized_arguments_json='{"target":"file"}', risk_level_enum="HIGH",
            confirmation_status_enum="APPROVED", side_effect_class_enum=SIDE_EFFECT_MUTATING,
        ))
        await self.manager.record_completion(session_uuid, AuditCompletionRequest(intent_uuid=intent2))

        # Turn 3: forward turn
        t3 = await self.manager.commit_turn(session_uuid, TurnRequest(payload_content_text="turn 3", parent_uuid=t2))

        # Attempt to branch from t1 (rewinding across mutating turn t2) must fail
        with self.assertRaises(errors.AgentError) as caught:
            await self.manager.commit_turn(session_uuid, TurnRequest(payload_content_text="branch turn", parent_uuid=t1))
        self.assertEqual(caught.exception.code, errors.E_AGENT_REVERT_LOCK_VIOLATION)

    async def test_tc_rec_01_and_state_04_startup_reconciliation(self):
        """Crash recovery: cleans stray tmp files, marks uncompleted INTENT as UNKNOWN, reaps live orphan procs."""
        session_uuid = str(uuid.uuid4())
        await self.manager.create_session(self.data_dir / "work", {}, session_uuid)

        # 1. Create stray tmp file
        stray_tmp = self.db_dir / ".stray_doc.tmp_12345"
        stray_tmp.write_text("abandoned")

        # 2. Commit turn and INTENT without COMPLETED (simulating crash mid-execution)
        t1 = await self.manager.commit_turn(session_uuid, TurnRequest(payload_content_text="intent only turn"))
        intent_uuid = await self.manager.record_intent(session_uuid, AuditIntentRequest(
            turn_uuid=t1, tool_name="rm", surface_enum="BASH_SHELL",
            sanitized_arguments_json="{}", risk_level_enum="HIGH",
            confirmation_status_enum="APPROVED", side_effect_class_enum=SIDE_EFFECT_MUTATING,
        ))

        # 3. Simulate post-crash state: a live process and a dead process both left in RUNNING state
        import subprocess
        dummy = subprocess.Popen(["sleep", "60"], start_new_session=True)
        identity = self.process_stack.inspector.identity_of(dummy.pid)
        start_ticks = identity.start_ticks if identity else 0
        await self.storage_stack.shard_store.append(session_uuid, "PROCESS", [
            intent_uuid, dummy.pid, dummy.pid, start_ticks, "sleep 60", "RUNNING", "2026-11-10T00:00:00+00:00"
        ])
        await self.storage_stack.shard_store.append(session_uuid, "PROCESS", [
            intent_uuid, 9999999, 9999999, 0, "sleep 10", "RUNNING", "2026-11-10T00:00:00+00:00"
        ])

        # Run startup reconciliation!
        report = await self.reconciler.reconcile_startup()
        self.assertGreaterEqual(report["cleaned_temp_files"], 1)
        self.assertIn(intent_uuid, report["repaired_audit_intents"])
        self.assertIn(dummy.pid, report["swept_processes"])
        self.assertFalse(stray_tmp.exists())

        # Verify dummy was killed by reconciler
        await asyncio.sleep(0.1)
        self.assertIsNotNone(dummy.poll())

        # The turn must now be revert-locked due to the UNKNOWN audit row
        self.assertIn(t1, self.session_stack.audit_trail.get_revert_locked_turn_uuids(session_uuid))
        self.assertTrue(self.session_stack.audit_trail.is_revert_locked(session_uuid, "", [t1, ""]))

    async def test_session_gating(self):
        """Disabling session_manager gate disables component resolution."""
        config = self.config.with_overrides(component__session__session_manager__enabled=False)
        with self.assertRaises(errors.AgentError) as caught:
            compose_session_stack(ComponentRouter(config), self.storage_stack, self.process_stack, self.data_dir)
        self.assertEqual(caught.exception.code, errors.E_AGENT_ENGINE_DISABLED)

    async def test_session_subsystem_gate_cascade(self):
        config = self.config.with_overrides(subsystem__session__enabled=False)
        with self.assertRaises(errors.AgentError) as caught:
            compose_session_stack(ComponentRouter(config), self.storage_stack, self.process_stack, self.data_dir)
        self.assertEqual(caught.exception.code, errors.E_AGENT_GATE_DISABLED_CASCADE)


if __name__ == "__main__":
    import contextlib
    unittest.main()
