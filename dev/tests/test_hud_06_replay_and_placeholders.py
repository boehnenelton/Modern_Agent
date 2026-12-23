# Domains: [global, python, testing]
"""
test_hud_06_replay_and_placeholders.py | Deterministic replay via virtual clock, E585 tamper & unmarked gap detection, marker-covered gaps, staged slots [5]-[8], resume_session & duplicate-UUID guard (D13/D14) | 10109 | 2026-12-02
"""
import asyncio
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from agent_core.engines.hud.lib_bejson_modern_agent_engine_hud_headless_cli import HeadlessCliHudEngine  # noqa: E402
from agent_core.hud.lib_bejson_modern_agent_hud_replay import (  # noqa: E402
    HudReplayLedger,
    load_and_validate_replay_events,
    replay_hud_ledger,
)
from agent_core.hud.lib_bejson_modern_agent_hud_slot_registry import HudSlotRegistry  # noqa: E402
from agent_core.lib_bejson_modern_agent_constants import PROJECT_VERSION  # noqa: E402
from agent_core.lib_bejson_modern_agent_errors import (  # noqa: E402
    E_AGENT_HUD_REPLAY_CORRUPT,
    E_AGENT_SESSION_ISOLATION_BREACH,
    AgentError,
)
from agent_core.primitives.lib_bejson_modern_agent_config import ModularConfig  # noqa: E402
from agent_core.registry.lib_bejson_modern_agent_action_composer import compose_action_stack  # noqa: E402
from agent_core.registry.lib_bejson_modern_agent_component_router import ComponentRouter  # noqa: E402
from agent_core.registry.lib_bejson_modern_agent_event_loop_composer import compose_event_loop_stack  # noqa: E402
from agent_core.registry.lib_bejson_modern_agent_process_composer import compose_process_stack  # noqa: E402
from agent_core.registry.lib_bejson_modern_agent_provider_composer import compose_provider_stack  # noqa: E402
from agent_core.registry.lib_bejson_modern_agent_session_composer import compose_session_stack  # noqa: E402
from agent_core.registry.lib_bejson_modern_agent_storage_composer import compose_storage_stack  # noqa: E402
from agent_core.spi.lib_bejson_modern_agent_hud_interfaces import (  # noqa: E402
    HUD_EVENT_BUS_DROPPED,
    HUD_EVENT_LOG_RECORD,
    HUD_EVENT_TURN_STARTED,
    HudEvent,
    HudSnapshot,
    TerminalCapabilities,
)


class TestHud06ReplayAndPlaceholders(unittest.TestCase):
    def test_replay_determinism_tamper_e585_and_marker_covered_gaps(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            cfg = ModularConfig.from_file()
            router = ComponentRouter(cfg)
            storage = compose_storage_stack(router, td_path / "db")

            ledger = HudReplayLedger(storage, "sess-rep-1", logs_dir=td_path / "logs")
            ledger.append_event(HudEvent(1.0, "2026-12-02T10:00:00Z", 1, "sess-rep-1", "T6",
                                         HUD_EVENT_TURN_STARTED, payload={"prompt_text": "hello"}))
            # Marker-covered gap for seq 2..4
            ledger.append_event(HudEvent(2.0, "2026-12-02T10:00:01Z", 5, "sess-rep-1", "T7",
                                         HUD_EVENT_BUS_DROPPED, payload={"dropped_count": 3, "seq_gap": [2, 4]}))
            ledger.append_event(HudEvent(3.0, "2026-12-02T10:00:02Z", 6, "sess-rep-1", "T7",
                                         HUD_EVENT_LOG_RECORD, payload={"message": "after gap"}))

            snap1 = replay_hud_ledger(ledger.path, storage, HeadlessCliHudEngine(stdout_stream=io.StringIO()))
            snap2 = replay_hud_ledger(ledger.path, storage, HeadlessCliHudEngine(stdout_stream=io.StringIO()))
            self.assertEqual(snap1, snap2)
            self.assertEqual(snap1.dropped_event_count, 3)
            self.assertEqual(len(snap1.transcript), 1)

            # Tamper payload -> E585
            doc = json.loads(ledger.path.read_text(encoding="utf-8"))
            doc["Values"][0][-2] = '{"prompt_text": "tampered"}'
            tampered_path = td_path / "logs" / "tampered.105a.bejson"
            tampered_path.write_text(json.dumps(doc), encoding="utf-8")
            with self.assertRaises(AgentError) as ctx:
                load_and_validate_replay_events(tampered_path, storage)
            self.assertEqual(ctx.exception.code, E_AGENT_HUD_REPLAY_CORRUPT)

            # Unmarked gap -> E585
            ledger2 = HudReplayLedger(storage, "sess-gap", logs_dir=td_path / "logs")
            ledger2.append_event(HudEvent(1.0, "2026-12-02T10:00:00Z", 1, "sess-gap", "T7",
                                          HUD_EVENT_LOG_RECORD, payload={"message": "a"}))
            ledger2.append_event(HudEvent(2.0, "2026-12-02T10:00:01Z", 4, "sess-gap", "T7",
                                          HUD_EVENT_LOG_RECORD, payload={"message": "b"}))
            with self.assertRaises(AgentError) as ctx2:
                load_and_validate_replay_events(ledger2.path, storage)
            self.assertEqual(ctx2.exception.code, E_AGENT_HUD_REPLAY_CORRUPT)

    def test_staged_slots_5_to_8_render_safely_and_read_only(self) -> None:
        cfg = ModularConfig.from_file()
        router = ComponentRouter(cfg)
        reg = HudSlotRegistry(router)
        caps = TerminalCapabilities(True, 80, 24, 16, True, True, True, False, False)
        snap = HudSnapshot(PROJECT_VERSION, "mobile", caps, "s1", ("s1",))
        for sid in ("slot.context_bubble", "slot.job_runner", "slot.subagents", "slot.mfdb_logs"):
            eng = reg.engine_for(sid)
            self.assertIsNotNone(eng)
            expected_cap = "staged" if sid == "slot.subagents" else "active"
            self.assertIn(expected_cap, eng.capabilities())
            lines = eng.render_mobile_submenu_lines(snap, 44)
            self.assertTrue(len(lines) >= 1)
            self.assertIsNone(eng.handle_slot_input("anything", snap))

    def test_open_session_duplicate_uuid_guard_and_resume_session(self) -> None:
        async def _run():
            with tempfile.TemporaryDirectory() as td:
                td_path = Path(td)
                cfg = ModularConfig.from_file()
                router = ComponentRouter(cfg)
                storage = compose_storage_stack(router, td_path / "db")
                process = compose_process_stack(router, storage)
                session = compose_session_stack(router, storage, process, td_path / "data")
                action = compose_action_stack(router, storage, process)
                provider = compose_provider_stack(router, fallback_env={"GEMINI_KEY_1": "dummy"})
                orch = compose_event_loop_stack(router, session, provider, action, td_path / "data").orchestrator
                await orch.start()
                ctx1 = await orch.open_session(session_uuid="fixed-uuid-001")
                self.assertEqual(ctx1.session_uuid, "fixed-uuid-001")

                # Opening an existing session_uuid must raise E_AGENT_SESSION_ISOLATION_BREACH (no E93 duplicate)
                with self.assertRaises(AgentError) as err:
                    await orch.open_session(session_uuid="fixed-uuid-001")
                self.assertEqual(err.exception.code, E_AGENT_SESSION_ISOLATION_BREACH)

                # resume_session hydrates cleanly without duplicating registry rows
                resumed = await orch.resume_session("fixed-uuid-001")
                self.assertEqual(resumed.session_uuid, "fixed-uuid-001")
                await orch.shutdown()

        asyncio.run(_run())




class TestAuditRemediationRegressions(unittest.TestCase):
    def test_bus_overflow_partial_drain_replay_monotonic(self) -> None:
        from agent_core.engines.hud.lib_bejson_modern_agent_engine_hud_bus_async import AsyncRingTelemetryBusEngine
        from agent_core.hud.lib_bejson_modern_agent_hud_replay import HudReplayLedger, load_and_validate_replay_events
        from agent_core.primitives.lib_bejson_modern_agent_config import ModularConfig
        from agent_core.registry.lib_bejson_modern_agent_component_router import ComponentRouter
        from agent_core.registry.lib_bejson_modern_agent_storage_composer import compose_storage_stack
        from agent_core.spi.lib_bejson_modern_agent_hud_interfaces import HudEvent

        bus = AsyncRingTelemetryBusEngine(maxsize=4)
        received = []
        bus.subscribe(received.append)
        for i in range(4):
            bus.emit_nowait(HudEvent(0.0, "", 0, "s1", "T7", "hud.feedback_set", payload={"raw_message": f"a{i}"}))
        bus.emit_nowait(HudEvent(0.0, "", 0, "s1", "T7", "hud.feedback_set", payload={"raw_message": "dropped"}))
        bus._queue.popleft()
        bus._queue.popleft()
        bus.emit_nowait(HudEvent(0.0, "", 0, "s1", "T7", "hud.feedback_set", payload={"raw_message": "after_drop"}))
        bus.drain_sync()
        seqs = [ev.event_seq for ev in received]
        self.assertEqual(seqs, sorted(seqs))
        with tempfile.TemporaryDirectory() as td:
            cfg = ModularConfig.from_file(PROJECT_ROOT / "config" / "config.json")
            router = ComponentRouter(cfg)
            storage = compose_storage_stack(router, Path(td) / "db")
            ledger = HudReplayLedger(storage, "s1", logs_dir=Path(td) / "logs")
            for ev in received:
                ledger.append_event(ev)
            replayed = load_and_validate_replay_events(ledger.path, storage)
            self.assertEqual(len(replayed), len(received))

    def test_strict_hud_raises_e586_on_degrade(self) -> None:
        from agent_core.lib_bejson_modern_agent_errors import E_AGENT_HUD_CAPABILITY_UNSUPPORTED, AgentError
        from agent_core.primitives.lib_bejson_modern_agent_config import ModularConfig
        from agent_core.registry.lib_bejson_modern_agent_component_router import ComponentRouter
        from agent_core.registry.lib_bejson_modern_agent_hud_composer import resolve_hud_renderer
        from agent_core.spi.lib_bejson_modern_agent_hud_interfaces import TerminalCapabilities

        cfg = ModularConfig.from_file(PROJECT_ROOT / "config" / "config.json")
        router = ComponentRouter(cfg)
        small_caps = TerminalCapabilities(True, 60, 10, 256, False, True, True, False, False)
        with self.assertRaises(AgentError) as ctx:
            resolve_hud_renderer(router, "desktop", capabilities=small_caps, strict_hud=True)
        self.assertEqual(ctx.exception.code, E_AGENT_HUD_CAPABILITY_UNSUPPORTED)

    def test_mfdb_logs_placeholder_surfaces_task_queue(self) -> None:
        from agent_core.engines.hud.slots.lib_bejson_modern_agent_engine_hud_slot_placeholder import PlaceholderSlotEngine
        from agent_core.hud.lib_bejson_modern_agent_hud_slot_registry import SlotDescriptor
        from agent_core.spi.lib_bejson_modern_agent_hud_interfaces import HudSnapshot, TerminalCapabilities

        desc = SlotDescriptor("slot.mfdb_logs", "slot_mfdb_logs", "subsystem.storage.enabled", "8", "MFDB/Logs*", "Shards & Logs", "SHARD", "STGD", 8, "desc")
        eng = PlaceholderSlotEngine(slot_descriptor=desc)
        snap = HudSnapshot(PROJECT_VERSION, "mobile", TerminalCapabilities(False, 57, 24, 0, False, False, False, False, False), "s1", ("s1",))
        lines = eng.render_mobile_submenu_lines(snap, 44)
        self.assertTrue(any("TaskQueue:" in ln for ln in lines), f"TaskQueue missing from {lines}")

    def test_controller_handles_select_slot_and_sigint_callbacks_wired(self) -> None:
        import asyncio
        from agent_core.engines.hud.lib_bejson_modern_agent_engine_hud_bus_async import AsyncRingTelemetryBusEngine
        from agent_core.engines.hud.lib_bejson_modern_agent_engine_hud_headless_cli import HeadlessCliHudEngine
        from agent_core.hud.lib_bejson_modern_agent_hud_controller import HudController
        from agent_core.hud.lib_bejson_modern_agent_hud_slot_registry import HudSlotRegistry
        from agent_core.primitives.lib_bejson_modern_agent_config import ModularConfig
        from agent_core.registry.lib_bejson_modern_agent_component_router import ComponentRouter
        from agent_core.spi.lib_bejson_modern_agent_hud_interfaces import HudCommand, HudSnapshot, TerminalCapabilities

        cfg = ModularConfig.from_file(PROJECT_ROOT / "config" / "config.json")
        router = ComponentRouter(cfg)
        bus = AsyncRingTelemetryBusEngine()
        reg = HudSlotRegistry(router)
        snap = HudSnapshot(PROJECT_VERSION, "headless", TerminalCapabilities(False, 80, 24, 0, False, False, False, False, False), "s1", ("s1",))
        ctrl = HudController(router, bus, HeadlessCliHudEngine(stdout_stream=io.StringIO()), snap, slot_registry=reg)
        self.assertIsNotNone(ctrl.terminal_guard._on_interrupt)
        self.assertIsNotNone(ctrl.terminal_guard._on_double_interrupt_quit)

        async def _run():
            await ctrl.start(capture_logging=False, install_terminal_guard=False)
            await ctrl.handle_command(HudCommand("select_slot", {"hotkey": "3"}))
            self.assertEqual(ctrl.snapshot.active_slot_id, "slot.engine_router")
            await ctrl.stop()

        asyncio.run(_run())

    def test_textual_engine_snapshot_formatter_and_command_parser(self) -> None:
        from agent_core.engines.hud.lib_bejson_modern_agent_engine_hud_desktop_textual import (
            DesktopTextualHudEngine,
            format_textual_snapshot_sections,
        )
        from agent_core.spi.lib_bejson_modern_agent_hud_interfaces import HudSnapshot, TerminalCapabilities

        snap = HudSnapshot(PROJECT_VERSION, "desktop-textual", TerminalCapabilities(True, 120, 40, 16777216, True, True, True, False, False), "abcd1234", ("abcd1234",))
        hdr, tr, st = format_textual_snapshot_sections(snap)
        self.assertIn("MODERN AGENT HUD", hdr)
        self.assertIn("GATE:ARMED", st)
        eng = DesktopTextualHudEngine()
        eng._last_snapshot = snap
        self.assertEqual(eng._parse_input_to_command("/exit").command_type, "quit")
        self.assertEqual(eng._parse_input_to_command("/hud mobile").payload["target"], "mobile")




class TestHudAudit2Remediations(unittest.TestCase):
    """Regression tests for Rev 4 second-pass audit remediations (PKG118)."""

    def test_pre_attach_event_no_duplicate_delivery_in_replay_ledger(self):
        import asyncio, io, tempfile
        from agent_core.engines.hud.lib_bejson_modern_agent_engine_hud_bus_async import AsyncRingTelemetryBusEngine
        from agent_core.engines.hud.lib_bejson_modern_agent_engine_hud_headless_cli import HeadlessCliHudEngine
        from agent_core.hud.lib_bejson_modern_agent_hud_controller import HudController
        from agent_core.hud.lib_bejson_modern_agent_hud_replay import HudReplayLedger, load_and_validate_replay_events
        from agent_core.primitives.lib_bejson_modern_agent_config import ModularConfig
        from agent_core.registry.lib_bejson_modern_agent_component_router import ComponentRouter
        from agent_core.registry.lib_bejson_modern_agent_storage_composer import compose_storage_stack
        from agent_core.spi.lib_bejson_modern_agent_hud_interfaces import (
            HUD_EVENT_SESSION_CREATED, HudEvent, HudSnapshot, TerminalCapabilities,
        )

        async def _run():
            with tempfile.TemporaryDirectory() as tmp:
                cfg = ModularConfig.from_file()
                router = ComponentRouter(cfg)
                storage = compose_storage_stack(router, Path(tmp) / "db")
                bus = AsyncRingTelemetryBusEngine(maxsize=64)
                # Emit BEFORE controller.start() (mirrors run_agent.py open_session)
                bus.emit_nowait(HudEvent(0.0, "", 0, "sess-dup-1", "T3", HUD_EVENT_SESSION_CREATED, payload={"session_uuid": "sess-dup-1"}))
                ledger = HudReplayLedger(storage, "sess-dup-1", logs_dir=Path(tmp) / "logs")
                renderer = HeadlessCliHudEngine(stdout_stream=io.StringIO())
                snap = HudSnapshot(PROJECT_VERSION, "headless", TerminalCapabilities(False, 80, 24, 0, False, False, False, False, False), "", ())
                ctrl = HudController(router, bus, renderer, snap, replay_ledger=ledger)
                await ctrl.start(capture_logging=False, install_terminal_guard=False)
                await ctrl.stop()
                events = load_and_validate_replay_events(ledger.path, storage)
                self.assertEqual(len(events), 1)
                self.assertEqual(events[0].event_seq, 1)

        asyncio.run(_run())

    def test_compose_hud_stack_forwards_strict_hud_e586(self):
        from agent_core.lib_bejson_modern_agent_errors import E_AGENT_HUD_CAPABILITY_UNSUPPORTED, AgentError
        from agent_core.primitives.lib_bejson_modern_agent_config import ModularConfig
        from agent_core.registry.lib_bejson_modern_agent_component_router import ComponentRouter
        from agent_core.registry.lib_bejson_modern_agent_hud_composer import compose_hud_stack
        from agent_core.spi.lib_bejson_modern_agent_hud_interfaces import TerminalCapabilities

        cfg = ModularConfig.from_file()
        router = ComponentRouter(cfg)
        small_caps = TerminalCapabilities(True, 60, 10, 16, False, False, False, False, False)
        with self.assertRaises(AgentError) as ctx:
            compose_hud_stack(
                router, cfg,
                cli_viewport="desktop-textual",
                capabilities=small_caps,
                strict_hud=True,
            )
        self.assertEqual(ctx.exception.code, E_AGENT_HUD_CAPABILITY_UNSUPPORTED)

    def test_async_bus_auto_drain_delivers_confirm_during_live_await(self):
        import asyncio, io
        from types import SimpleNamespace
        from agent_core.engines.hud.lib_bejson_modern_agent_engine_hud_bus_async import AsyncRingTelemetryBusEngine
        from agent_core.engines.hud.lib_bejson_modern_agent_engine_hud_headless_cli import HeadlessCliHudEngine
        from agent_core.hud.lib_bejson_modern_agent_hud_confirmation_bridge import HudConfirmationBridge
        from agent_core.hud.lib_bejson_modern_agent_hud_controller import HudController
        from agent_core.primitives.lib_bejson_modern_agent_config import ModularConfig
        from agent_core.registry.lib_bejson_modern_agent_component_router import ComponentRouter
        from agent_core.spi.lib_bejson_modern_agent_hud_interfaces import HudSnapshot, TerminalCapabilities

        async def _run():
            cfg = ModularConfig.from_file()
            router = ComponentRouter(cfg)
            bus = AsyncRingTelemetryBusEngine(maxsize=64)
            bus.bind_loop(asyncio.get_running_loop())
            bridge = HudConfirmationBridge(bus, interactive_enabled=True, timeout_seconds=5.0, arming_delay_seconds=0.0)
            bridge.set_active_session("sess-live")
            renderer = HeadlessCliHudEngine(stdout_stream=io.StringIO())
            snap = HudSnapshot(PROJECT_VERSION, "headless", TerminalCapabilities(False, 80, 24, 0, False, False, False, False, False), "sess-live", ("sess-live",))
            ctrl = HudController(router, bus, renderer, snap, confirmation_bridge=bridge)
            await ctrl.start(capture_logging=False, install_terminal_guard=False)

            req = SimpleNamespace(session_uuid="sess-live", tool_name="bash", arguments={"cmd": "rm -rf tmp"})
            assess = SimpleNamespace(risk_level="HIGH", reason="destructive")
            task = asyncio.create_task(bridge.decision_callback(req, assess))
            # Yield once; auto-drain must deliver CONFIRM_REQUESTED without manual drain()
            await asyncio.sleep(0.01)
            self.assertIsNotNone(ctrl.snapshot.pending_confirmation)
            nonce = ctrl.snapshot.pending_confirmation.confirm_nonce
            bridge.submit_operator_input(f"y {nonce}")
            decision = await task
            self.assertEqual(decision, "APPROVED")
            await ctrl.stop()

        asyncio.run(_run())

    def test_slot3_swap_engine_without_explicit_interface_resolves_spi(self):
        import asyncio, io
        from agent_core.engines.hud.lib_bejson_modern_agent_engine_hud_bus_async import AsyncRingTelemetryBusEngine
        from agent_core.engines.hud.lib_bejson_modern_agent_engine_hud_headless_cli import HeadlessCliHudEngine
        from agent_core.engines.hud.slots.lib_bejson_modern_agent_engine_hud_slot_engine_router import EngineRouterSlotEngine
        from agent_core.hud.lib_bejson_modern_agent_hud_controller import HudController
        from agent_core.hud.lib_bejson_modern_agent_hud_init_args_factory import ComponentInitArgsFactory
        from agent_core.primitives.lib_bejson_modern_agent_config import ModularConfig
        from agent_core.registry.lib_bejson_modern_agent_component_router import ComponentRouter
        from agent_core.registry.lib_bejson_modern_agent_provider_composer import compose_provider_stack
        from agent_core.spi.lib_bejson_modern_agent_hud_interfaces import HudSnapshot, TerminalCapabilities

        async def _run():
            cfg = ModularConfig.from_file()
            router = ComponentRouter(cfg)
            bus = AsyncRingTelemetryBusEngine(maxsize=64)
            router.set_wrapper_context(telemetry_bus=bus)
            prov_stack = compose_provider_stack(router)
            factory = ComponentInitArgsFactory(cfg, provider_stack=prov_stack)
            renderer = HeadlessCliHudEngine(stdout_stream=io.StringIO())
            snap = HudSnapshot(PROJECT_VERSION, "headless", TerminalCapabilities(False, 80, 24, 0, False, False, False, False, False), "s1", ("s1",))
            ctrl = HudController(router, bus, renderer, snap, init_args_factory=factory)
            await ctrl.start(capture_logging=False, install_terminal_guard=False)

            slot3 = EngineRouterSlotEngine(router=router)
            target_cls = "agent_core.engines.provider.lib_bejson_modern_agent_engine_provider_stdlib_rest.StdlibGeminiRestTransportEngine"
            cmd = slot3.handle_slot_input(f"provider provider_transport {target_cls}", ctrl.snapshot)
            self.assertIsNotNone(cmd)
            self.assertNotIn("interface", cmd.payload)
            await ctrl.handle_command(cmd)
            self.assertEqual(ctrl.snapshot.active_provider_engine, "StdlibGeminiRestTransportEngine")
            await ctrl.stop()

        asyncio.run(_run())

    def test_placeholder_slot_clips_wide_unicode_safely(self):
        from types import SimpleNamespace
        from agent_core.engines.hud.slots.lib_bejson_modern_agent_engine_hud_slot_placeholder import PlaceholderSlotEngine
        from agent_core.hud.lib_bejson_modern_agent_hud_formatting import visible_width
        from agent_core.spi.lib_bejson_modern_agent_hud_interfaces import HudSnapshot, TerminalCapabilities

        desc = SimpleNamespace(
            slot_id="slot.custom",
            desktop_title="漢字テスト" * 10,
            description="日本語の長い説明テキスト" * 5,
        )
        eng = PlaceholderSlotEngine(slot_descriptor=desc)
        snap = HudSnapshot(PROJECT_VERSION, "mobile", TerminalCapabilities(True, 57, 24, 16, False, False, False, False, False), "s1", ("s1",))
        for line in eng.render_mobile_submenu_lines(snap, 20):
            self.assertLessEqual(visible_width(line), 20)



    def test_run_conversation_legacy_loop_has_no_hud_bus_reference(self):
        import inspect
        import run_agent
        src = inspect.getsource(run_agent.run_conversation)
        self.assertNotIn("bus", src)
        self.assertNotIn("bridge", src)
        hud_src = inspect.getsource(run_agent.run_hud_conversation)
        self.assertIn("register_secret", hud_src)


if __name__ == "__main__":
    unittest.main()
