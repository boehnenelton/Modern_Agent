# Domains: [global, python, testing]
"""
test_pkg147_observability_diagnostics.py | Verification suite for PKG147 observability & diagnostics remediations: Flask X-Request-ID + /api/ready (200/503), slot log rotation, heartbeat_runner --log-level, throttled heartbeat disk persistence, and HUD subscriber error counting | 10110 | 2026-12-21 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | 1d4e8b73-5a92-4c61-9f30-7b2e6a8d4c19
"""
from __future__ import annotations

import tempfile
import unittest
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List

import advanced_launcher
import flask_wrapper
import heartbeat_runner
from types import MappingProxyType
from agent_core.engines.hud.lib_bejson_modern_agent_engine_hud_bus_async import AsyncRingTelemetryBusEngine
from agent_core.spi.lib_bejson_modern_agent_hud_interfaces import HudEvent
from agent_core.service.lib_bejson_modern_agent_engine_service import ModernAgentEngineService
from agent_core.service.lib_bejson_modern_agent_heartbeat import ModernAgentHeartbeatRunner


@dataclass
class _StubSession:
    session_uuid: str
    status: str = "ACTIVE"
    turn_count: int = 0


class _StubSessionMgr:
    def __init__(self) -> None:
        self._s: Dict[str, _StubSession] = {}

    def list_active_sessions(self) -> List[_StubSession]:
        return list(self._s.values())


class _StubOrchestrator:
    def __init__(self) -> None:
        self.session_manager = _StubSessionMgr()

    async def start(self) -> None:
        return None

    async def shutdown(self) -> None:
        return None


class Pkg147ObservabilityDiagnosticsTests(unittest.TestCase):
    def test_01_flask_request_id_and_readiness_200_vs_503(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            svc = ModernAgentEngineService(
                project_root=root,
                orchestrator_factory=lambda: _StubOrchestrator(),
                version_tag="V10110-PKG147",
            )
            svc.start()
            try:
                app = flask_wrapper.create_app(service=svc, auto_start=False, allow_unauthenticated=True)
                client = app.test_client()

                # Ready -> 200 + auto-generated X-Request-ID
                r_ok = client.get("/api/ready")
                self.assertEqual(r_ok.status_code, 200)
                self.assertTrue(r_ok.get_json()["ready"])
                self.assertTrue(bool(r_ok.headers.get("X-Request-ID")))

                # Caller-supplied X-Request-ID echoed back verbatim
                r_echo = client.get("/api/health", headers={"X-Request-ID": "trace-abc-999"})
                self.assertEqual(r_echo.status_code, 200)
                self.assertEqual(r_echo.headers.get("X-Request-ID"), "trace-abc-999")

                # Arm killswitch -> /api/ready MUST return 503 not_ready
                svc.heartbeat.arm_killswitch("Maintenance halt")
                r_halted = client.get("/api/ready")
                self.assertEqual(r_halted.status_code, 503)
                body = r_halted.get_json()
                self.assertFalse(body["ready"])
                self.assertFalse(body["checks"]["killswitch_unarmed"])

                svc.heartbeat.disarm_killswitch("Resume")
                self.assertEqual(client.get("/api/ready").status_code, 200)
            finally:
                svc.stop()

    def test_02_launcher_slot_log_rotation_and_heartbeat_cli_log_level(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            log_file = Path(td) / "launcher_slot_1.log"
            log_file.write_bytes(b"A" * 2048)
            self.assertFalse(advanced_launcher.rotate_slot_log_if_needed(log_file, max_bytes=4096))
            self.assertTrue(advanced_launcher.rotate_slot_log_if_needed(log_file, max_bytes=1024))
            self.assertFalse(log_file.exists())
            self.assertTrue(log_file.with_suffix(".log.1").is_file())

        parsed = heartbeat_runner.parse_args(["--status", "--log-level", "DEBUG"])
        self.assertEqual(parsed.log_level, "DEBUG")

    def test_03_hud_bus_counts_subscriber_errors(self) -> None:
        bus = AsyncRingTelemetryBusEngine()
        self.assertEqual(bus.subscriber_error_count(), 0)

        def _bad_cb(_ev: object) -> None:
            raise RuntimeError("subscriber crashed")

        bus.subscribe(_bad_cb, replay_pre_attach=False)
        bus.emit_nowait(HudEvent(ts_monotonic=0.0, ts_utc="2026-12-21T00:00:00Z", event_seq=1, session_uuid="s1", tier_origin="T7", event_type="test.evt", status="OK", payload=MappingProxyType({})))
        bus.drain_sync()
        self.assertEqual(bus.subscriber_error_count(), 1)

    def test_04_heartbeat_disk_persist_throttle_config(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            runner = ModernAgentHeartbeatRunner(
                None,
                data_dir=root / "data",
                disk_persist_every_n_beats=5,
            )
            self.assertEqual(runner.disk_persist_every_n_beats, 5)


if __name__ == "__main__":
    unittest.main()
