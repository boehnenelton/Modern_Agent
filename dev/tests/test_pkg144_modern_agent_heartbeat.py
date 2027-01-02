# Domains: [global, python, testing]
"""
test_pkg144_modern_agent_heartbeat.py | Verification suite for native Modern_Agent heartbeat watchdog, fail-closed killswitch, autonomous goal loop, Flask endpoints, and launcher heartbeat mode | 10110 | 2026-12-20 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | 4d7f1a92-8e5b-4c63-b20a-1e9f3c7d5a81
"""
from __future__ import annotations

import tempfile
import time
import unittest
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List

import advanced_launcher
import flask_wrapper
import heartbeat_runner
from agent_core.primitives.lib_bejson_modern_agent_core_bootstrap import core_load_file, core_validate
from agent_core.service.lib_bejson_modern_agent_engine_service import ModernAgentEngineService
from agent_core.service.lib_bejson_modern_agent_heartbeat import (
    ModernAgentHeartbeatRunner,
    parse_goal_status,
    persist_heartbeat_state,
    read_heartbeat_state,
    read_killswitch_state,
    write_killswitch_state,
)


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


class _ScriptedOrchestrator:
    """Scripted async orchestrator that returns deterministic replies for multi-turn goal tests."""

    def __init__(self, scripted_replies: List[Any]) -> None:
        self.session_manager = _FakeSessionManager()
        self._replies = list(scripted_replies)
        self._call_idx = 0
        self.received_prompts: List[str] = []

    async def start(self) -> None:
        return None

    async def shutdown(self) -> None:
        return None

    async def open_session(self) -> _FakeSession:
        sid = f"sess-hb-{len(self.session_manager._sessions) + 1}"
        sess = _FakeSession(session_uuid=sid)
        self.session_manager._sessions[sid] = sess
        return sess

    async def run_turn(self, session_uuid: str, prompt_text: str) -> _FakeOutcome:
        self.received_prompts.append(prompt_text)
        sess = self.session_manager._sessions[session_uuid]
        sess.turn_count += 1
        item = self._replies[min(self._call_idx, len(self._replies) - 1)]
        self._call_idx += 1
        if isinstance(item, Exception):
            raise item
        return _FakeOutcome(outcome_enum="COMPLETED", final_text=str(item), error_code=0)


class Pkg144ModernAgentHeartbeatTests(unittest.TestCase):
    def test_01_parse_goal_status_and_105a_persistence_fail_closed(self) -> None:
        self.assertEqual(
            parse_goal_status("Step 1 done.\n[GOAL_STATUS: CONTINUE | NEXT: Run tests]"),
            ("CONTINUE", "Run tests"),
        )
        self.assertEqual(
            parse_goal_status("All verified.\n[GOAL_STATUS: COMPLETE]"),
            ("COMPLETE", ""),
        )
        self.assertEqual(
            parse_goal_status("Need key.\n[GOAL_STATUS: BLOCKED | REASON: Missing API key]"),
            ("BLOCKED", "Missing API key"),
        )
        status, _ = parse_goal_status("No marker emitted")
        self.assertEqual(status, "CONTINUE")

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            state_path = root / "heartbeat_state.105a.bejson"
            ks_path = root / "heartbeat_killswitch.105a.bejson"

            # Default missing killswitch -> unarmed RUN
            ks_default = read_killswitch_state(ks_path)
            self.assertFalse(ks_default["armed"])
            self.assertEqual(ks_default["mode"], "RUN")

            # Persist + validate strict BEJSON 105a state
            persist_heartbeat_state(
                state_path,
                session_uuid="sess-1",
                goal_text="Build feature",
                status="RUNNING",
                turn_count=2,
                beat_count=5,
                consecutive_errors=0,
                idle_seconds=1,
                next_step="Step 3",
                last_outcome="COMPLETED",
                started_at="2026-12-20T00:00:00Z",
            )
            core_validate(core_load_file(state_path))
            loaded = read_heartbeat_state(state_path)
            self.assertEqual(loaded["session_uuid"], "sess-1")
            self.assertEqual(loaded["turn_count"], 2)
            self.assertEqual(loaded["beat_count"], 5)

            # Write valid killswitch + verify armed/disarmed
            write_killswitch_state(ks_path, armed=True, reason="Emergency stop")
            core_validate(core_load_file(ks_path))
            self.assertTrue(read_killswitch_state(ks_path)["armed"])

            write_killswitch_state(ks_path, armed=False, reason="Clear")
            self.assertFalse(read_killswitch_state(ks_path)["armed"])

            # Corrupt killswitch file MUST fail closed to armed=True (HALT)
            ks_path.write_text("{not valid json", encoding="utf-8")
            corrupt_ks = read_killswitch_state(ks_path)
            self.assertTrue(corrupt_ks["armed"])
            self.assertEqual(corrupt_ks["mode"], "HALT")

    def test_02_goal_loop_continue_complete_blocked_errors_and_killswitch(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            orch = _ScriptedOrchestrator(
                [
                    "Checked files.\n[GOAL_STATUS: CONTINUE | NEXT: Apply patch]",
                    "Patch applied and tests pass.\n[GOAL_STATUS: COMPLETE]",
                ]
            )
            with ModernAgentEngineService(
                project_root=root,
                orchestrator_factory=lambda: orch,
            ) as svc:
                runner = ModernAgentHeartbeatRunner(
                    svc,
                    data_dir=root / "data",
                    interval_sec=0.05,
                    idle_timeout_sec=5.0,
                    max_turns=5,
                    retry_backoff_sec=0.0,
                )
                result = runner.run_goal("Patch and verify module")
                self.assertEqual(result["status"], "COMPLETE")
                self.assertEqual(result["turns"], 2)
                self.assertEqual(len(result["history"]), 2)
                self.assertIn("Apply patch", orch.received_prompts[1])

                # Arm killswitch before starting a new goal -> immediate HALT
                runner.arm_killswitch("Operator stop")
                halted = runner.run_goal("Should not run")
                self.assertEqual(halted["status"], "HALTED")
                self.assertEqual(halted["turns"], 0)

                # Disarm + test consecutive-error circuit breaker
                runner.disarm_killswitch("Resume")
                orch._replies = [RuntimeError("boom"), RuntimeError("boom")]
                orch._call_idx = 0
                runner.max_consecutive_errors = 2
                errored = runner.run_goal("Trigger circuit breaker")
                self.assertEqual(errored["status"], "ERROR")
                self.assertEqual(errored["consecutive_errors"], 2)

    def test_03_watchdog_idle_timeout_and_sse_events(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            orch = _ScriptedOrchestrator(["[GOAL_STATUS: COMPLETE]"])
            with ModernAgentEngineService(
                project_root=root,
                orchestrator_factory=lambda: orch,
            ) as svc:
                sub_q = svc.subscribe_events()
                runner = ModernAgentHeartbeatRunner(
                    svc,
                    data_dir=root / "data",
                    interval_sec=0.05,
                    idle_timeout_sec=0.12,
                )
                idle_evt = runner.start_watchdog()
                self.assertTrue(idle_evt.wait(timeout=2.0), "watchdog should signal idle timeout")
                runner.stop_watchdog()

                seen_types: List[str] = []
                while not sub_q.empty():
                    seen_types.append(str(sub_q.get_nowait().get("event_type")))
                self.assertIn("HEARTBEAT_TICK", seen_types)
                self.assertIn("HEARTBEAT_IDLE_TIMEOUT", seen_types)
                svc.unsubscribe_events(sub_q)

    def test_04_flask_heartbeat_and_goal_endpoints_and_launcher_mode(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            orch = _ScriptedOrchestrator(["All done.\n[GOAL_STATUS: COMPLETE]"])
            svc = ModernAgentEngineService(
                project_root=root,
                orchestrator_factory=lambda: orch,
                version_tag="V10110-PKG144",
            )
            svc.start()
            try:
                app = flask_wrapper.create_app(service=svc, auto_start=False, allow_unauthenticated=True)
                client = app.test_client()

                # Create session + run goal via Flask API
                sess_resp = client.post("/api/sessions")
                self.assertEqual(sess_resp.status_code, 201)
                sid = sess_resp.get_json()["session_uuid"]

                goal_resp = client.post(
                    f"/api/sessions/{sid}/goal",
                    json={"goal": "Verify Flask goal endpoint", "max_turns": 3},
                )
                self.assertEqual(goal_resp.status_code, 200)
                goal_data = goal_resp.get_json()
                self.assertEqual(goal_data["status"], "COMPLETE")
                self.assertEqual(goal_data["turns"], 1)

                # Inspect /api/heartbeat and toggle killswitch
                hb_resp = client.get("/api/heartbeat")
                self.assertEqual(hb_resp.status_code, 200)
                self.assertEqual(hb_resp.get_json()["status"], "COMPLETE")

                ks_arm = client.post("/api/heartbeat/killswitch", json={"armed": True, "reason": "Test halt"})
                self.assertEqual(ks_arm.status_code, 200)
                self.assertTrue(ks_arm.get_json()["armed"])

                health = client.get("/api/health").get_json()
                self.assertTrue(health["killswitch_halted"])

                ks_disarm = client.post("/api/heartbeat/killswitch", json={"armed": False})
                self.assertEqual(ks_disarm.status_code, 200)
                self.assertFalse(ks_disarm.get_json()["armed"])

                stop_resp = client.post("/api/heartbeat/stop")
                self.assertEqual(stop_resp.status_code, 200)
                self.assertTrue(stop_resp.get_json()["stopped"])
            finally:
                svc.stop()

        # Verify launcher heartbeat mode command + CLI parser
        hb_cmd = advanced_launcher.build_mode_command("heartbeat", prompt="Audit repo", max_turns=7)
        self.assertIn("heartbeat_runner.py", " ".join(hb_cmd))
        self.assertIn("--goal", hb_cmd)
        self.assertIn("Audit repo", hb_cmd)
        self.assertIn("7", hb_cmd)

        parsed = heartbeat_runner.parse_args(["--goal", "Ship PKG144", "--max-turns", "4", "--json"])
        self.assertEqual(parsed.goal, "Ship PKG144")
        self.assertEqual(parsed.max_turns, 4)
        self.assertTrue(parsed.json_output)


if __name__ == "__main__":
    unittest.main()
