# Domains: [global, python, testing]
"""
test_pkg145_continuous_autonomous_loop.py | End-to-end verification of Milestones 1-4: GoalContract, Task DAG, 8-state FSM, VFS checkpoints + stagnation rollback, objective Static Gate + Runtime Probe + Goal Judge, Reflection Ledger hydration, Artifact Delivery ZIP, SSE events, and Flask /autonomous endpoint | 10110 | 2026-12-20 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | 6e9a1c34-8d52-4b70-a319-2f4c8e7d5b20
"""
from __future__ import annotations

import sys
import tempfile
import unittest
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List

import flask_wrapper
import heartbeat_runner
from agent_core.autonomous.lib_bejson_modern_agent_autonomous_fsm import (
    ContinuousAutonomousController,
    FsmState,
)
from agent_core.autonomous.lib_bejson_modern_agent_autonomous_schemas import (
    GoalContract,
    ReflectionLedger,
    TaskDagNode,
    TaskDagStore,
)
from agent_core.autonomous.lib_bejson_modern_agent_verifier_judge import CheckResult
from agent_core.autonomous.lib_bejson_modern_agent_vfs_checkpoints import VfsCheckpointManager
from agent_core.primitives.lib_bejson_modern_agent_core_bootstrap import core_load_file, core_validate
from agent_core.service.lib_bejson_modern_agent_engine_service import ModernAgentEngineService


@dataclass
class _FakeSession:
    session_uuid: str
    status: str = "ACTIVE"
    turn_count: int = 0


@dataclass
class _FakeOutcome:
    outcome_enum: str
    final_text: str
    error_code: int = 0


class _FakeSessionManager:
    def __init__(self) -> None:
        self._sessions: Dict[str, _FakeSession] = {}

    def list_active_sessions(self) -> List[_FakeSession]:
        return list(self._sessions.values())


class _CallbackOrchestrator:
    """Async orchestrator whose turn behavior is driven by a test callback."""

    def __init__(self, turn_fn: Callable[[int, str], str]) -> None:
        self.session_manager = _FakeSessionManager()
        self._turn_fn = turn_fn
        self.calls: List[str] = []

    async def start(self) -> None:
        return None

    async def shutdown(self) -> None:
        return None

    async def open_session(self) -> _FakeSession:
        sid = f"sess-auto-{len(self.session_manager._sessions) + 1}"
        sess = _FakeSession(session_uuid=sid)
        self.session_manager._sessions[sid] = sess
        return sess

    async def run_turn(self, session_uuid: str, prompt_text: str) -> _FakeOutcome:
        self.calls.append(prompt_text)
        sess = self.session_manager._sessions[session_uuid]
        sess.turn_count += 1
        reply = self._turn_fn(len(self.calls), prompt_text)
        return _FakeOutcome(outcome_enum="COMPLETED", final_text=reply, error_code=0)


class Pkg145ContinuousAutonomousLoopTests(unittest.TestCase):
    def test_01_milestone1_goal_contract_task_dag_and_cycle_guard(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            contract = GoalContract(
                objective_summary="Create hello module",
                acceptance_criteria=["python3 -c 'import hello' passes"],
                max_iterations=5,
                max_wall_time_sec=120,
                target_repo_path=str(root),
            )
            cpath = contract.save(root / "goal_contract.105a.bejson")
            core_validate(core_load_file(cpath))
            reloaded = GoalContract.load(cpath)
            self.assertEqual(reloaded.goal_id, contract.goal_id)
            self.assertEqual(reloaded.acceptance_criteria, contract.acceptance_criteria)

            dag = TaskDagStore(root / "task_dag.105a.bejson")
            dag.set_nodes(
                [
                    TaskDagNode(task_id="t1", description="Write module", dependencies=[]),
                    TaskDagNode(task_id="t2", description="Write tests", dependencies=["t1"]),
                ]
            )
            core_validate(core_load_file(dag.file_path))
            self.assertEqual(dag.next_ready_task().task_id, "t1")
            dag.mark_status("t1", "DONE")
            self.assertEqual(dag.next_ready_task().task_id, "t2")
            dag.mark_status("t2", "DONE")
            self.assertTrue(dag.all_done())

            # Cycle detection must raise ValueError
            with self.assertRaises(ValueError):
                dag.set_nodes(
                    [
                        TaskDagNode(task_id="a", description="A", dependencies=["b"]),
                        TaskDagNode(task_id="b", description="B", dependencies=["a"]),
                    ]
                )

    def test_02_milestone2_vfs_checkpoint_and_3x_stagnation_automatic_rollback(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ws = root / "workspace"
            ws.mkdir()
            target_file = ws / "app.py"
            target_file.write_text("VALUE = 1\n", encoding="utf-8")

            # Direct VFS checkpoint + rollback check
            vfs = VfsCheckpointManager(ws, root / "ckpts")
            c0 = vfs.checkpoint("baseline")
            target_file.write_text("VALUE = 999\n", encoding="utf-8")
            (ws / "stray.txt").write_text("should be removed", encoding="utf-8")
            vfs.rollback(c0["checkpoint_id"])
            self.assertEqual(target_file.read_text(encoding="utf-8"), "VALUE = 1\n")
            self.assertFalse((ws / "stray.txt").exists())

            # Full FSM test: 3 identical failing attempts trigger automatic ROLLBACK,
            # then attempt 4 writes the real fix and passes the objective check!
            def _turn(call_num: int, prompt: str) -> str:
                if call_num <= 3:
                    # Agent keeps writing broken code & falsely claims COMPLETE
                    target_file.write_text("VALUE = 0\n", encoding="utf-8")
                    (ws / f"junk_{call_num}.tmp").write_text("bad", encoding="utf-8")
                    return f"Attempt {call_num} done.\n[GOAL_STATUS: COMPLETE]"
                # After rollback, junk files should have been cleaned and reflections hydrated!
                assert not (ws / "junk_1.tmp").exists(), "VFS rollback did not clean stray files!"
                assert "PRIOR FAILURE REFLECTIONS" in prompt, "Reflection ledger was not hydrated!"
                target_file.write_text("VALUE = 42\n", encoding="utf-8")
                return "Fixed VALUE to 42.\n[GOAL_STATUS: COMPLETE]"

            orch = _CallbackOrchestrator(_turn)
            check_cmd = f'{sys.executable} -c "import app; assert app.VALUE == 42"'
            with ModernAgentEngineService(
                project_root=root,
                orchestrator_factory=lambda: orch,
            ) as svc:
                sub_q = svc.subscribe_events()
                controller = ContinuousAutonomousController(
                    svc,
                    workspace_root=ws,
                    state_dir=root / "auto_state",
                    check_commands=[check_cmd],
                    stagnation_threshold=3,
                )
                contract = GoalContract(
                    objective_summary="Set app.VALUE to 42",
                    acceptance_criteria=["app.VALUE == 42"],
                    max_iterations=6,
                    target_repo_path=str(ws),
                )
                result = controller.run(contract)
                self.assertEqual(result["status"], "COMPLETE")
                self.assertEqual(result["iterations"], 4)
                self.assertEqual(result["rollbacks"], 1)
                self.assertIn(FsmState.ROLLBACK.value, result["transitions"])
                self.assertIn(FsmState.DELIVER.value, result["transitions"])

                # Verify Milestone 4 Delivery ZIP + Reflection Ledger 105a
                delivery_zip = Path(result["delivery"]["archive_path"])
                self.assertTrue(delivery_zip.is_file())
                with zipfile.ZipFile(delivery_zip, "r") as zf:
                    self.assertIsNone(zf.testzip())
                    self.assertIn("app.py", zf.namelist())

                ledger = ReflectionLedger(root / "auto_state" / "reflection_ledger.105a.bejson")
                self.assertEqual(len(ledger.recent(10)), 3)

                # Verify SSE event stream captured full lifecycle
                evts = []
                while not sub_q.empty():
                    evts.append(sub_q.get_nowait()["event_type"])
                for expected_evt in ("FSM_STATE_CHANGE", "VERIFY_RESULT", "VFS_ROLLBACK", "PREVIEW_READY"):
                    self.assertIn(expected_evt, evts)
                svc.unsubscribe_events(sub_q)

    def test_03_milestone3_runtime_probe_and_flask_autonomous_endpoint_and_cli(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ws = root / "ws"
            ws.mkdir()
            (ws / "ready.txt").write_text("ok", encoding="utf-8")

            orch = _CallbackOrchestrator(lambda n, p: "Ready.\n[GOAL_STATUS: COMPLETE]")
            svc = ModernAgentEngineService(
                project_root=root,
                orchestrator_factory=lambda: orch,
                version_tag="V10110-PKG145",
            )
            svc.start()
            try:
                # Test custom runtime probe failing -> then passing
                probe_state = {"ok": False}

                def _custom_probe() -> CheckResult:
                    if not probe_state["ok"]:
                        probe_state["ok"] = True
                        return CheckResult(name="live_probe", passed=False, exit_code=1, stderr="not ready yet")
                    return CheckResult(name="live_probe", passed=True, exit_code=0, stdout="healthy")

                controller = ContinuousAutonomousController(
                    svc,
                    workspace_root=ws,
                    state_dir=root / "probe_state",
                    custom_probes=[_custom_probe],
                )
                probe_res = controller.run(
                    GoalContract(
                        objective_summary="Boot service and pass live probe",
                        acceptance_criteria=["live_probe healthy"],
                        max_iterations=3,
                        target_repo_path=str(ws),
                    )
                )
                self.assertEqual(probe_res["status"], "COMPLETE")
                self.assertEqual(probe_res["iterations"], 2)

                # Test Flask POST /api/sessions/<uuid>/autonomous
                app = flask_wrapper.create_app(service=svc, auto_start=False, allow_unauthenticated=True)
                client = app.test_client()
                sid = client.post("/api/sessions").get_json()["session_uuid"]
                resp = client.post(
                    f"/api/sessions/{sid}/autonomous",
                    json={
                        "objective": "Verify autonomous API endpoint",
                        "acceptance_criteria": ["ready.txt exists"],
                        "check_commands": [f'{sys.executable} -c "import pathlib; assert pathlib.Path(\'ready.txt\').exists()"'],
                        "workspace_root": str(ws),
                        "max_iterations": 3,
                    },
                )
                self.assertEqual(resp.status_code, 200)
                data = resp.get_json()
                self.assertEqual(data["status"], "COMPLETE")
                self.assertTrue(Path(data["delivery"]["archive_path"]).is_file())
            finally:
                svc.stop()

        # Verify CLI parser flags for --autonomous
        parsed = heartbeat_runner.parse_args(
            ["--goal", "Build app", "--autonomous", "--check", "pytest", "--criteria", "All green", "--stagnation-threshold", "2"]
        )
        self.assertTrue(parsed.autonomous)
        self.assertEqual(parsed.check, ["pytest"])
        self.assertEqual(parsed.criteria, ["All green"])
        self.assertEqual(parsed.stagnation_threshold, 2)


if __name__ == "__main__":
    unittest.main()
