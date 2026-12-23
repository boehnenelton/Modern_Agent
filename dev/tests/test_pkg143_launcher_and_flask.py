#!/usr/bin/env python3
# Domains: [global, python, testing]
"""
PKG143 Regression Tests: ModernAgentEngineService, flask_wrapper.py, and advanced_launcher.py.
"""
from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from agent_core.service.lib_bejson_modern_agent_engine_service import (
    ModernAgentEngineService,
)
import flask_wrapper
import advanced_launcher


class _StubSessionManager:
    def __init__(self) -> None:
        self.sessions: list[SimpleNamespace] = []

    def list_active_sessions(self) -> list[SimpleNamespace]:
        return list(self.sessions)


class _StubOrchestrator:
    def __init__(self) -> None:
        self.started = False
        self.stopped = False
        self.session_manager = _StubSessionManager()
        self._counter = 0

    async def start(self) -> None:
        self.started = True

    async def shutdown(self) -> None:
        self.stopped = True

    async def open_session(self) -> SimpleNamespace:
        self._counter += 1
        ctx = SimpleNamespace(
            session_uuid=f"sess-stub-{self._counter}",
            status="ACTIVE",
            turn_count=0,
        )
        self.session_manager.sessions.append(ctx)
        return ctx

    async def run_turn(self, session_uuid: str, prompt_text: str) -> SimpleNamespace:
        for s in self.session_manager.sessions:
            if s.session_uuid == session_uuid:
                s.turn_count += 1
        return SimpleNamespace(
            outcome_enum="COMPLETED",
            final_text=f"echo:{prompt_text}",
            error_code=0,
        )


class Pkg143LauncherAndFlaskTests(unittest.TestCase):
    def test_01_engine_service_lifecycle_and_turns(self) -> None:
        stub = _StubOrchestrator()
        svc = ModernAgentEngineService(orchestrator_factory=lambda: stub, version_tag="V10110-PKG143")
        with svc:
            self.assertTrue(svc.is_running)
            self.assertTrue(stub.started)
            health = svc.health()
            self.assertEqual(health["status"], "ok")
            self.assertEqual(health["version"], "V10110-PKG143")

            sub_q = svc.subscribe_events()
            created = svc.create_session()
            self.assertEqual(created["session_uuid"], "sess-stub-1")
            evt1 = sub_q.get(timeout=2.0)
            self.assertEqual(evt1["event_type"], "SESSION_CREATED")

            res = svc.run_turn("sess-stub-1", "hello world")
            self.assertEqual(res["final_text"], "echo:hello world")
            self.assertEqual(res["error_code"], 0)
            svc.unsubscribe_events(sub_q)

        self.assertFalse(svc.is_running)
        self.assertTrue(stub.stopped)

    def test_02_flask_wrapper_rest_and_sse_endpoints(self) -> None:
        stub = _StubOrchestrator()
        svc = ModernAgentEngineService(orchestrator_factory=lambda: stub, version_tag="V10110-PKG143")
        svc.start()
        try:
            app = flask_wrapper.create_app(service=svc, api_token="secret-tok", auto_start=False)
            client = app.test_client()

            # Unauthenticated API call -> 401
            r_unauth = client.get("/api/health")
            self.assertEqual(r_unauth.status_code, 401)

            # Web console HTML -> 200
            r_html = client.get("/")
            self.assertEqual(r_html.status_code, 200)
            self.assertIn(b"MODERN_AGENT FLASK WRAPPER", r_html.data)

            hdrs = {"X-Agent-Token": "secret-tok"}
            r_health = client.get("/api/health", headers=hdrs)
            self.assertEqual(r_health.status_code, 200)
            self.assertEqual(r_health.get_json()["status"], "ok")

            # Create session + run turn
            r_sess = client.post("/api/sessions", headers=hdrs, json={})
            self.assertEqual(r_sess.status_code, 201)
            sid = r_sess.get_json()["session_uuid"]

            r_bad = client.post(f"/api/sessions/{sid}/turn", headers=hdrs, json={"prompt": "   "})
            self.assertEqual(r_bad.status_code, 400)

            r_turn = client.post(f"/api/sessions/{sid}/turn", headers=hdrs, json={"prompt": "ping"})
            self.assertEqual(r_turn.status_code, 200)
            self.assertEqual(r_turn.get_json()["final_text"], "echo:ping")

            # List sessions
            r_list = client.get("/api/sessions", headers=hdrs)
            self.assertEqual(r_list.status_code, 200)
            self.assertEqual(r_list.get_json()["count"], 1)

            # SSE stream emits CONNECTED event cleanly
            r_sse = client.get("/api/events?max_events=1", headers=hdrs)
            self.assertEqual(r_sse.status_code, 200)
            self.assertIn(b"CONNECTED", r_sse.data)
        finally:
            svc.stop()

    def test_03_advanced_launcher_modes_and_render_once(self) -> None:
        for mode in ("plain", "auto", "mobile", "desktop", "textual", "headless", "flask"):
            cmd = advanced_launcher.build_mode_command(mode, prompt="hi", host="127.0.0.1", port=5055)
            self.assertTrue(len(cmd) >= 2)
            if mode == "flask":
                self.assertIn("flask_wrapper.py", cmd[1])
                self.assertIn("5055", cmd)
            else:
                self.assertIn("run_agent.py", cmd[1])

        with self.assertRaises(ValueError):
            advanced_launcher.build_mode_command("unknown_mode")

        # Isolated BEJSON 105a config + registry + --render-once check
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            buf = io.StringIO()
            with mock.patch.object(advanced_launcher, "CONFIG_PATH", tmp_path / "launcher_config.105a.bejson"), \
                 mock.patch.object(advanced_launcher, "REGISTRY_PATH", tmp_path / "launcher_registry.105a.bejson"), \
                 mock.patch.object(advanced_launcher, "_workers", {}), \
                 mock.patch("sys.stdout", buf):
                rc = advanced_launcher.main(["--render-once"])
            self.assertEqual(rc, 0)
            out = buf.getvalue()
            self.assertIn("MODERN AGENT LAUNCHER", out)
            self.assertIn("Spawn Flask", out)
            self.assertTrue((tmp_path / "launcher_config.105a.bejson").is_file())


if __name__ == "__main__":
    unittest.main()
