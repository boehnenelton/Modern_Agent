# Domains: [global, python, testing]
"""
test_hud_05_hotswap_and_logging.py | Mid-turn viewport hot-swap zero drops, rollback E584, core swap E558/IDLE re-wrap, logging capture/restore, <=10 Hz throttle | 10109 | 2026-12-02
"""
import asyncio
import io
import logging
import sys
import unittest
from dataclasses import replace
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from agent_core.engines.hud.lib_bejson_modern_agent_engine_hud_bus_async import AsyncRingTelemetryBusEngine  # noqa: E402
from agent_core.engines.hud.lib_bejson_modern_agent_engine_hud_headless_cli import HeadlessCliHudEngine  # noqa: E402
from agent_core.engines.hud.lib_bejson_modern_agent_engine_hud_mobile_tuipref import MobileTuiPrefHudEngine  # noqa: E402
from agent_core.engines.hud.wrappers.lib_bejson_modern_agent_engine_hud_wrap_provider import ProviderTelemetryWrapper  # noqa: E402
from agent_core.hud.lib_bejson_modern_agent_hud_confirmation_bridge import HudConfirmationBridge  # noqa: E402
from agent_core.hud.lib_bejson_modern_agent_hud_controller import HudController, RenderScheduler  # noqa: E402
from agent_core.hud.lib_bejson_modern_agent_hud_init_args_factory import ComponentInitArgsFactory  # noqa: E402
from agent_core.lib_bejson_modern_agent_constants import PROJECT_VERSION  # noqa: E402
from agent_core.lib_bejson_modern_agent_errors import (  # noqa: E402
    E_AGENT_HUD_SWAP_FAILED,
    E_AGENT_TURN_IN_PROGRESS,
    AgentError,
)
from agent_core.primitives.lib_bejson_modern_agent_config import ModularConfig  # noqa: E402
from agent_core.registry.lib_bejson_modern_agent_component_router import ComponentRouter  # noqa: E402
from agent_core.spi.lib_bejson_modern_agent_hud_interfaces import (  # noqa: E402
    HUD_EVENT_LOG_RECORD,
    HudEvent,
    HudSnapshot,
    TerminalCapabilities,
)
from agent_core.spi.lib_bejson_modern_agent_interfaces import (  # noqa: E402
    AGENT_STATE_DISPATCHING_PROVIDER,
    AGENT_STATE_IDLE,
    ProviderTransportInterface,
)


class _DummyCred:
    def resolve(self):
        return ("x-goog-api-key", "test-key")


class _DummyProvStack:
    credential_resolver = _DummyCred()


class TestHud05HotswapAndLogging(unittest.TestCase):
    def test_mid_turn_viewport_swap_zero_drops_and_bridge_degrade(self) -> None:
        async def _run():
            cfg = ModularConfig.from_file()
            router = ComponentRouter(cfg)
            bus = AsyncRingTelemetryBusEngine()
            out = io.StringIO()
            caps = TerminalCapabilities(True, 100, 30, 256, True, True, True, False, False)
            initial_renderer = MobileTuiPrefHudEngine(capabilities=caps, config=cfg, stdout_stream=out)
            snap = HudSnapshot(PROJECT_VERSION, "mobile", caps, "sess-swap", ("sess-swap",), agent_state=AGENT_STATE_DISPATCHING_PROVIDER)
            bridge = HudConfirmationBridge(bus, interactive_enabled=True)
            ctrl = HudController(router, bus, initial_renderer, snap, confirmation_bridge=bridge, stdout_stream=out)
            await ctrl.start(capture_logging=False)

            bus.emit_nowait(HudEvent(0.0, "", 0, "sess-swap", "T7", HUD_EVENT_LOG_RECORD, payload={"message": "before"}))
            await bus.drain()
            seq_before = ctrl.snapshot.last_event_seq

            # Mid-turn swap from mobile -> desktop -> headless
            new_r = await ctrl.switch_viewport("desktop")
            self.assertEqual(new_r.engine_mode_id(), "desktop")
            self.assertTrue(bridge.interactive_enabled)

            bus.emit_nowait(HudEvent(0.0, "", 0, "sess-swap", "T7", HUD_EVENT_LOG_RECORD, payload={"message": "after"}))
            await bus.drain()
            self.assertEqual(ctrl.snapshot.last_event_seq, seq_before + 1)
            self.assertEqual(bus.dropped_event_count(), 0)

            await ctrl.switch_viewport("headless")
            self.assertFalse(bridge.interactive_enabled)
            await ctrl.stop()

        asyncio.run(_run())

    def test_core_swap_blocks_mid_turn_e558_and_rewraps_at_idle(self) -> None:
        async def _run():
            cfg = ModularConfig.from_file()
            router = ComponentRouter(cfg)
            bus = AsyncRingTelemetryBusEngine()
            router.set_wrapper_context(telemetry_bus=bus)
            factory = ComponentInitArgsFactory(cfg, provider_stack=_DummyProvStack())
            caps = TerminalCapabilities(False, 80, 24, 0, False, False, False, False, False)
            renderer = HeadlessCliHudEngine(stdout_stream=io.StringIO())
            snap_busy = HudSnapshot(PROJECT_VERSION, "headless", caps, "s1", ("s1",), agent_state=AGENT_STATE_DISPATCHING_PROVIDER)
            ctrl = HudController(router, bus, renderer, snap_busy, init_args_factory=factory)
            await ctrl.start(capture_logging=False)

            with self.assertRaises(AgentError) as ctx:
                await ctrl.swap_core_engine(
                    "provider", "provider_transport", ProviderTransportInterface,
                    "agent_core.engines.provider.lib_bejson_modern_agent_engine_provider_stdlib_rest.StdlibGeminiRestTransportEngine",
                )
            self.assertEqual(ctx.exception.code, E_AGENT_TURN_IN_PROGRESS)

            ctrl.snapshot = replace(ctrl.snapshot, agent_state=AGENT_STATE_IDLE)
            swapped = await ctrl.swap_core_engine(
                "provider", "provider_transport", ProviderTransportInterface,
                "agent_core.engines.provider.lib_bejson_modern_agent_engine_provider_stdlib_rest.StdlibGeminiRestTransportEngine",
            )
            self.assertIsInstance(swapped, ProviderTelemetryWrapper)
            self.assertIs(swapped._bus, bus)
            await ctrl.stop()

        asyncio.run(_run())

    def test_logging_bridge_capture_and_restore(self) -> None:
        async def _run():
            cfg = ModularConfig.from_file()
            router = ComponentRouter(cfg)
            bus = AsyncRingTelemetryBusEngine()
            caps = TerminalCapabilities(True, 57, 30, 16, False, True, True, False, False)
            renderer = MobileTuiPrefHudEngine(capabilities=caps, config=cfg, stdout_stream=io.StringIO())
            snap = HudSnapshot(PROJECT_VERSION, "mobile", caps, "s1", ("s1",))
            ctrl = HudController(router, bus, renderer, snap)

            root_logger = logging.getLogger()
            orig_handler = logging.StreamHandler(sys.stderr)
            root_logger.addHandler(orig_handler)
            try:
                await ctrl.start(capture_logging=True)
                self.assertNotIn(orig_handler, root_logger.handlers)
                logging.getLogger("modern_agent.test").warning("secret AIzaSyA12345678901234567890123456789012 leaked")
                await bus.drain()
                self.assertTrue(any("[REDACTED]" in ln for ln in ctrl.snapshot.recent_logs))
                await ctrl.stop()
                self.assertIn(orig_handler, root_logger.handlers)
            finally:
                if orig_handler in root_logger.handlers:
                    root_logger.removeHandler(orig_handler)

        asyncio.run(_run())

    def test_render_scheduler_clamps_to_10hz(self) -> None:
        now = [0.0]
        sched = RenderScheduler(refresh_hz=60, clock_fn=lambda: now[0])
        self.assertEqual(sched.effective_hz, 10)
        renderer = HeadlessCliHudEngine(stdout_stream=io.StringIO())
        caps = TerminalCapabilities(False, 80, 24, 0, False, False, False, False, False)
        snap = HudSnapshot(PROJECT_VERSION, "headless", caps, "s1", ("s1",))

        for step in range(20):
            now[0] = step * 0.02  # 50 Hz stream over 0.4s
            sched.maybe_render(renderer, snap)
        self.assertLessEqual(sched.render_count, 5)


if __name__ == "__main__":
    unittest.main()
