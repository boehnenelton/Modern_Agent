# Domains: [global, python, testing]
"""
test_hud_02_bus_reducer_confirm.py | TelemetryBus 10k burst & drop accounting, pure reducer, HudRedactor, HudConfirmationBridge M1/I9 | 10109 | 2026-12-02
"""
import asyncio
import sys
import threading
import unittest
from dataclasses import dataclass
from types import MappingProxyType
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from agent_core.engines.hud.lib_bejson_modern_agent_engine_hud_bus_async import AsyncRingTelemetryBusEngine  # noqa: E402
from agent_core.hud.lib_bejson_modern_agent_hud_confirmation_bridge import HudConfirmationBridge  # noqa: E402
from agent_core.hud.lib_bejson_modern_agent_hud_redactor import HudRedactor  # noqa: E402
from agent_core.hud.lib_bejson_modern_agent_hud_reducer import reduce_hud_state  # noqa: E402
from agent_core.lib_bejson_modern_agent_constants import (  # noqa: E402
    HUD_CONFIRM_RESULT_APPROVED,
    HUD_CONFIRM_RESULT_DECLINED,
    HUD_CONFIRM_RESULT_TIMEOUT,
    HUD_LOG_RING_MAX_ITEMS,
    HUD_TOOL_TIMELINE_MAX_ITEMS,
    HUD_TRANSCRIPT_RING_MAX_ITEMS,
    PROJECT_VERSION,
)
from agent_core.spi.lib_bejson_modern_agent_hud_interfaces import (  # noqa: E402
    HUD_EVENT_BUS_DROPPED,
    HUD_EVENT_CONFIRM_REQUESTED,
    HUD_EVENT_CONFIRM_RESOLVED,
    HUD_EVENT_LOG_RECORD,
    HUD_EVENT_THINKING_TOGGLED,
    HUD_EVENT_TOOL_STARTED,
    HUD_EVENT_TRANSCRIPT_CLEARED,
    HUD_EVENT_TURN_STARTED,
    HudEvent,
    HudSnapshot,
    TerminalCapabilities,
)


@dataclass
class _DummyToolCall:
    tool_name: str = "bash"
    arguments: dict = None

    def __post_init__(self):
        if self.arguments is None:
            self.arguments = {"cmd": "rm build/"}


@dataclass
class _DummyReq:
    session_uuid: str = "sess-1"
    tool_call: _DummyToolCall = None

    def __post_init__(self):
        if self.tool_call is None:
            self.tool_call = _DummyToolCall()


@dataclass
class _DummyAssess:
    risk_level_enum: str = "HIGH"
    reason_text: str = "mutating command"


def _base_snapshot() -> HudSnapshot:
    caps = TerminalCapabilities(True, 100, 30, 256, True, True, True, False, False)
    return HudSnapshot(PROJECT_VERSION, "headless", caps, "sess-1", ("sess-1",))


class TestHud02BusReducerConfirm(unittest.TestCase):
    def test_redactor_scrubs_patterns_and_registered_secrets(self) -> None:
        r = HudRedactor(known_secrets=("my-super-secret-value",))
        raw = "AIzaSyA12345678901234567890123456789012 sk-1234567890abcdefghijkl my-super-secret-value"
        red = r.redact_text(raw)
        self.assertNotIn("AIza", red)
        self.assertNotIn("sk-1234", red)
        self.assertNotIn("my-super-secret-value", red)
        d = r.redact_value({"api_key": "topsecret", "safe": "ok", "confirm_nonce": "4f9"})
        self.assertEqual(d["api_key"], "[REDACTED]")
        self.assertEqual(d["safe"], "ok")
        self.assertEqual(d["confirm_nonce"], "4f9")

    def test_bus_10k_burst_drop_accounting_and_frozen_payload(self) -> None:
        bus = AsyncRingTelemetryBusEngine(maxsize=64)
        received = []
        bus.subscribe(received.append)
        for i in range(10000):
            bus.emit_nowait(HudEvent(0.0, "", 0, "s1", "T7", HUD_EVENT_LOG_RECORD, payload={"message": f"m{i}"}))
        bus.drain_sync()
        self.assertGreater(bus.dropped_event_count(), 0)
        self.assertEqual(bus.dropped_event_count(), 10000 - 64)
        self.assertTrue(any(ev.event_type == HUD_EVENT_BUS_DROPPED for ev in received))
        self.assertIsInstance(received[0].payload, MappingProxyType)

    def test_bus_off_loop_thread_marshaling(self) -> None:
        async def _run():
            bus = AsyncRingTelemetryBusEngine(maxsize=128)
            bus.bind_loop(asyncio.get_running_loop())
            received = []
            bus.subscribe(received.append)

            def _worker():
                bus.emit_nowait(HudEvent(0.0, "", 0, "s1", "T4", HUD_EVENT_LOG_RECORD, payload={"message": "from_thread"}))

            t = threading.Thread(target=_worker)
            t.start()
            t.join()
            await asyncio.sleep(0.02)
            await bus.drain()
            self.assertEqual(len(received), 1)
            self.assertEqual(received[0].payload["message"], "from_thread")

        asyncio.run(_run())

    def test_reducer_purity_tails_and_commands(self) -> None:
        snap = _base_snapshot()
        for i in range(HUD_TRANSCRIPT_RING_MAX_ITEMS + 20):
            ev = HudEvent(float(i), "2026-12-02T12:34:56Z", i + 1, "sess-1", "T6",
                          HUD_EVENT_TURN_STARTED, payload={"prompt_text": f"p{i}"})
            snap = reduce_hud_state(snap, ev)
        self.assertEqual(len(snap.transcript), HUD_TRANSCRIPT_RING_MAX_ITEMS)
        self.assertEqual(snap.transcript[-1][1], "12:34:56")

        for i in range(HUD_TOOL_TIMELINE_MAX_ITEMS + 10):
            ev = HudEvent(float(i), "2026-12-02T12:34:56Z", 1000 + i, "sess-1", "T5",
                          HUD_EVENT_TOOL_STARTED, payload={"call_id": f"c{i}", "tool_name": "bash"})
            snap = reduce_hud_state(snap, ev)
        self.assertEqual(len(snap.tool_timeline), HUD_TOOL_TIMELINE_MAX_ITEMS)

        for i in range(HUD_LOG_RING_MAX_ITEMS + 10):
            ev = HudEvent(float(i), "2026-12-02T12:34:56Z", 2000 + i, "sess-1", "T7",
                          HUD_EVENT_LOG_RECORD, payload={"message": f"l{i}"})
            snap = reduce_hud_state(snap, ev)
        self.assertEqual(len(snap.recent_logs), HUD_LOG_RING_MAX_ITEMS)

        snap = reduce_hud_state(snap, HudEvent(1.0, "", 3001, "sess-1", "T7", HUD_EVENT_THINKING_TOGGLED, payload={}))
        self.assertTrue(snap.thinking_visible)
        snap = reduce_hud_state(snap, HudEvent(2.0, "", 3002, "sess-1", "T7", HUD_EVENT_TRANSCRIPT_CLEARED, payload={}))
        self.assertEqual(snap.transcript, ())

    def test_confirmation_bridge_nonce_arming_cancel_and_degrade(self) -> None:
        async def _run():
            bus = AsyncRingTelemetryBusEngine()
            events = []
            bus.subscribe(events.append)
            bridge = HudConfirmationBridge(bus, interactive_enabled=True, timeout_seconds=2.0, arming_delay_seconds=0.05)

            # 1. Approve flow with arming delay + nonce
            task = asyncio.create_task(bridge.decision_callback(_DummyReq(), _DummyAssess()))
            await asyncio.sleep(0.01)
            await bus.drain()
            req_events = [e for e in events if e.event_type == HUD_EVENT_CONFIRM_REQUESTED]
            self.assertEqual(len(req_events), 1)
            nonce = req_events[0].payload["confirm_nonce"]
            # Wrong input ignored
            self.assertIsNone(bridge.submit_operator_input("y bad"))
            # Too early (still arming) ignored
            self.assertIsNone(bridge.submit_operator_input(f"y {nonce}"))
            await asyncio.sleep(0.06)
            self.assertEqual(bridge.submit_operator_input(f"y {nonce}"), HUD_CONFIRM_RESULT_APPROVED)
            self.assertEqual(await task, HUD_CONFIRM_RESULT_APPROVED)

            # 2. CancelledError must propagate AND emit CANCELLED
            events.clear()
            task_cancel = asyncio.create_task(bridge.decision_callback(_DummyReq(), _DummyAssess()))
            await asyncio.sleep(0.01)
            task_cancel.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task_cancel
            await bus.drain()
            res_ev = [e for e in events if e.event_type == HUD_EVENT_CONFIRM_RESOLVED]
            self.assertEqual(res_ev[-1].payload["status"], "CANCELLED")
            self.assertEqual(bridge.pending_count(), 0)

            # 3. set_interactive_enabled(False) resolves pending DECLINED immediately
            task_deg = asyncio.create_task(bridge.decision_callback(_DummyReq(), _DummyAssess()))
            await asyncio.sleep(0.01)
            bridge.set_interactive_enabled(False)
            self.assertEqual(await task_deg, HUD_CONFIRM_RESULT_DECLINED)
            self.assertEqual(bridge.pending_count(), 0)

            # 4. Headless (interactive=False) fails closed immediately
            self.assertEqual(await bridge.decision_callback(_DummyReq(), _DummyAssess()), HUD_CONFIRM_RESULT_DECLINED)

            # 5. Timeout returns TIMEOUT
            bridge_to = HudConfirmationBridge(bus, interactive_enabled=True, timeout_seconds=0.01, arming_delay_seconds=0.0)
            # Short guard margin for fast test
            orig_margin = __import__("agent_core.hud.lib_bejson_modern_agent_hud_confirmation_bridge", fromlist=["HUD_CONFIRM_GUARD_MARGIN_SEC"])
            prev = orig_margin.HUD_CONFIRM_GUARD_MARGIN_SEC
            orig_margin.HUD_CONFIRM_GUARD_MARGIN_SEC = 0.02
            try:
                res = await bridge_to.decision_callback(_DummyReq(), _DummyAssess())
                self.assertEqual(res, HUD_CONFIRM_RESULT_TIMEOUT)
            finally:
                orig_margin.HUD_CONFIRM_GUARD_MARGIN_SEC = prev

        asyncio.run(_run())


if __name__ == "__main__":
    unittest.main()
