# Domains: [global, python, testing]
"""
test_pkg139_resource_leaks.py | Regression tests for PKG139 memory and resource leak remediations (#1-#8) | 10110 | 2026-12-20 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | 872fbee1-504f-49ed-8fbe-f6fc8774d5a0
"""
import asyncio
import gc
import io
import logging
import os
import signal
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from agent_core.engines.hud.lib_bejson_modern_agent_engine_hud_desktop_decstbm import (
    DesktopDecstbmHudEngine,
)
from agent_core.engines.hud.lib_bejson_modern_agent_engine_hud_mobile_tuipref import (
    MobileTuiPrefHudEngine,
)
from agent_core.event_loop.lib_bejson_modern_agent_event_loop import MultiSessionOrchestrator
from agent_core.hud.lib_bejson_modern_agent_hud_controller import HudController
from agent_core.primitives.lib_bejson_modern_agent_atomic_writer import atomic_replace_file_content
from agent_core.primitives.lib_bejson_modern_agent_path_lock import (
    _async_lock_registry_by_loop,
    path_async_lock_for,
)
from agent_core.primitives.lib_bejson_modern_agent_schema_registry import SchemaRegistry
from agent_core.primitives.lib_bejson_modern_agent_shard_writer import ShardWriter
from agent_core.process.lib_bejson_modern_agent_probe_channel import NullByteProbeChannel
from agent_core.process.lib_bejson_modern_agent_process_group import PosixProcessSupervisor
from agent_core.process.lib_bejson_modern_agent_process_inspector import ProcInspector
from agent_core.session.lib_bejson_modern_agent_audit_trail import AuditTrailManager
from agent_core.session.lib_bejson_modern_agent_session_manager import MultiSessionManager
from agent_core.session.lib_bejson_modern_agent_state_machine import StateMachineValidator
from agent_core.spi.lib_bejson_modern_agent_hud_interfaces import (
    HudCommand,
    HudSnapshot,
    TerminalCapabilities,
)
from agent_core.spi.lib_bejson_modern_agent_interfaces import (
    AGENT_STATE_TERMINATED,
    AGENT_STATE_TERMINATING,
    AGENT_STATE_USER_PROMPT_INGESTED,
    PROCESS_STATE_RUNNING,
    ProcessRequest,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
SCHEMA_REGISTRY_PATH = REPO_ROOT / "config" / "schema_registry.105a.bejson"


def _make_snapshot() -> HudSnapshot:
    return HudSnapshot(
        version_tag="V10110-PKG139",
        viewport_mode="desktop",
        capabilities=TerminalCapabilities(is_tty=True, cols=100, rows=30, color_depth=8, supports_decstbm=True, supports_alt_screen=True, supports_sync_output=False, is_termux=False, is_tmux_or_screen=False),
        active_session_uuid="sess-hud-1",
        known_session_uuids=("sess-hud-1",),
    )


class _SpyProbeChannel(NullByteProbeChannel):
    def __init__(self):
        super().__init__()
        self.opened_handles = []
        self.closed_count = 0

    def open(self, *args, **kwargs):
        handle = super().open(*args, **kwargs)
        orig_close = handle.close

        def _wrapped_close():
            self.closed_count += 1
            return orig_close()

        handle.close = _wrapped_close
        self.opened_handles.append(handle)
        return handle


class _ExplodingRecorder:
    def __init__(self, fail_on_state: str):
        self.fail_on_state = fail_on_state
        self.seen_pids = []

    async def record(self, request, state, pid, exit_code):
        if pid:
            self.seen_pids.append(pid)
        if state == self.fail_on_state:
            raise RuntimeError(f"injected recorder failure on {self.fail_on_state}")


class _SpyBus:
    def __init__(self):
        self._subscribers = {}
        self._seq = 0

    def subscribe(self, cb, replay_pre_attach=False):
        self._seq += 1
        sub_id = f"sub-{self._seq}"
        self._subscribers[sub_id] = cb
        return sub_id

    def unsubscribe(self, sub_id):
        self._subscribers.pop(sub_id, None)

    async def drain(self):
        return None


class _DummyRouter:
    config = {}

    def list_slots(self):
        return []


class _FailingRenderer:
    hud_slot_name = "hud_test_failing"

    def engine_mode_id(self) -> str:
        return "desktop"

    async def hud_start(self, snapshot, command_sink=None, **kwargs):
        raise RuntimeError("injected renderer startup failure")

    async def hud_render(self, snapshot):
        return None

    async def hud_stop(self):
        return None


class _MinimalRenderer:
    hud_slot_name = "hud_test_minimal"

    def engine_mode_id(self) -> str:
        return "desktop"

    async def hud_start(self, snapshot, command_sink=None, **kwargs):
        return None

    async def hud_render(self, snapshot):
        return None

    async def hud_stop(self):
        return None


class Pkg139ResourceLeakTests(unittest.IsolatedAsyncioTestCase):
    async def test_01_process_supervisor_closes_probe_and_reaps_on_recorder_exception(self):
        probe = _SpyProbeChannel()
        recorder = _ExplodingRecorder(fail_on_state=PROCESS_STATE_RUNNING)
        supervisor = PosixProcessSupervisor(
            inspector=ProcInspector(),
            probe_channel=probe,
            recorder=recorder,
            grace_period_seconds=0.2,
            group_empty_deadline_seconds=0.5,
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            req = ProcessRequest(
                command_text="sleep 5",
                working_directory_path=Path(tmpdir),
                environment=dict(os.environ),
                timeout_seconds=5.0,
                session_uuid="sess-leak-1",
                intent_uuid="intent-leak-1",
            )
            with self.assertRaises(RuntimeError):
                await supervisor.run(req)

        self.assertEqual(len(probe.opened_handles), 1)
        self.assertGreaterEqual(probe.closed_count, 1)
        handle = probe.opened_handles[0]
        with self.assertRaises(OSError):
            os.fstat(handle._read_fd)
        with self.assertRaises(OSError):
            os.fstat(handle._write_fd)

    async def test_02_event_loop_unregisters_signal_handlers_and_dedups_shutdown(self):
        loop = asyncio.get_running_loop()
        added = []
        removed = []

        orig_add = loop.add_signal_handler
        orig_remove = loop.remove_signal_handler

        def _spy_add(sig, cb, *args):
            added.append(sig)
            return orig_add(sig, cb, *args)

        def _spy_remove(sig):
            removed.append(sig)
            return orig_remove(sig)

        with tempfile.TemporaryDirectory() as tmpdir:
            orch = MultiSessionOrchestrator(
                session_manager=mock.MagicMock(),
                reconciler=mock.MagicMock(),
                provider_transport=mock.MagicMock(),
                gatekeeper=mock.MagicMock(),
                tool_executor=mock.MagicMock(),
                data_root_path=Path(tmpdir),
                install_signal_handlers=True,
            )
            with mock.patch.object(loop, "add_signal_handler", side_effect=_spy_add), \
                 mock.patch.object(loop, "remove_signal_handler", side_effect=_spy_remove):
                orch._register_signal_handlers()
                self.assertIn(signal.SIGINT, added)
                self.assertTrue(len(orch._registered_signals) >= 1)

                orch._on_signal_shutdown()
                first_task = orch._shutdown_task
                orch._on_signal_shutdown()
                self.assertIs(orch._shutdown_task, first_task)
                if first_task is not None:
                    await first_task

                self.assertEqual(orch._registered_signals, [])
                for sig in added:
                    self.assertIn(sig, removed)

    async def test_03_hud_engines_and_controller_cancel_tracked_tasks_on_stop(self):
        # 1) DesktopDecstbmHudEngine
        desktop = DesktopDecstbmHudEngine(stdout_stream=io.StringIO())
        cancelled_desktop = False

        async def _slow_desktop_cmd(_cmd):
            nonlocal cancelled_desktop
            try:
                await asyncio.sleep(60)
            except asyncio.CancelledError:
                cancelled_desktop = True
                raise

        desktop._loop = asyncio.get_running_loop()
        desktop._command_sink = _slow_desktop_cmd
        desktop._spawn_command_task(HudCommand("noop", {}))
        await asyncio.sleep(0)
        self.assertEqual(len(desktop._command_tasks), 1)
        await desktop.hud_stop()
        self.assertTrue(cancelled_desktop)
        self.assertEqual(len(desktop._command_tasks), 0)

        # 2) MobileTuiPrefHudEngine
        mobile = MobileTuiPrefHudEngine(stdout_stream=io.StringIO())
        cancelled_mobile = False

        async def _slow_mobile_cmd():
            nonlocal cancelled_mobile
            try:
                await asyncio.sleep(60)
            except asyncio.CancelledError:
                cancelled_mobile = True
                raise

        task_m = asyncio.create_task(_slow_mobile_cmd())
        mobile._command_tasks.add(task_m)
        task_m.add_done_callback(mobile._command_tasks.discard)
        await asyncio.sleep(0)
        await mobile.hud_stop()
        self.assertTrue(cancelled_mobile)
        self.assertEqual(len(mobile._command_tasks), 0)

        # 3) HudController
        bus = _SpyBus()
        ctrl = HudController(
            router=_DummyRouter(),
            bus=bus,
            renderer=_MinimalRenderer(),
            initial_snapshot=_make_snapshot(),
            stdout_stream=io.StringIO(),
        )
        await ctrl.start()
        cancelled_ctrl = False

        async def _slow_ctrl_bg():
            nonlocal cancelled_ctrl
            try:
                await asyncio.sleep(60)
            except asyncio.CancelledError:
                cancelled_ctrl = True
                raise

        ctrl._spawn_background_task(_slow_ctrl_bg())
        await asyncio.sleep(0)
        self.assertEqual(len(ctrl._background_tasks), 1)
        await ctrl.stop()
        self.assertTrue(cancelled_ctrl)
        self.assertEqual(len(ctrl._background_tasks), 0)

    async def test_04_hud_controller_start_rolls_back_on_renderer_failure(self):
        bus = _SpyBus()
        ctrl = HudController(
            router=_DummyRouter(),
            bus=bus,
            renderer=_FailingRenderer(),
            initial_snapshot=_make_snapshot(),
            stdout_stream=io.StringIO(),
        )
        with self.assertRaises(RuntimeError):
            await ctrl.start()

        self.assertFalse(ctrl._running)
        self.assertIsNone(ctrl._sub_id)
        self.assertEqual(len(bus._subscribers), 0)
        self.assertNotIn(ctrl.logging_bridge, logging.getLogger().handlers)
        self.assertFalse(getattr(ctrl.terminal_guard, '_installed', False))

    async def test_05_release_session_evicts_in_memory_maps(self):
        from agent_core.primitives.lib_bejson_modern_agent_config import ModularConfig
        from agent_core.registry.lib_bejson_modern_agent_component_router import ComponentRouter
        from agent_core.registry.lib_bejson_modern_agent_process_composer import compose_process_stack
        from agent_core.registry.lib_bejson_modern_agent_session_composer import compose_session_stack
        from agent_core.registry.lib_bejson_modern_agent_storage_composer import compose_storage_stack

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            db_root = root / "db"
            data_root = root / "data"
            cfg = ModularConfig.from_file()
            router = ComponentRouter(cfg)
            storage_stack = compose_storage_stack(router, db_root)
            process_stack = compose_process_stack(router, storage_stack)
            session_stack = compose_session_stack(router, storage_stack, process_stack, data_root)
            manager = session_stack.session_manager
            shard_writer = storage_stack.shard_store
            state_machine = manager.state_machine

            sess = "sess-evict-1"
            await manager.create_session(root, {}, session_uuid=sess)
            shard_writer._active_shard_by_key[(sess, "TURNS")] = db_root / "dummy.bejson"
            state_machine._iteration_count_by_session[sess] = 3

            orch = MultiSessionOrchestrator(
                session_manager=manager,
                reconciler=session_stack.reconciler,
                provider_transport=mock.MagicMock(),
                gatekeeper=mock.MagicMock(),
                tool_executor=mock.MagicMock(),
                data_root_path=data_root,
                install_signal_handlers=False,
            )
            orch._session_messages[sess] = [{"role": "user", "content": "hi"}]
            orch._session_workspaces[sess] = str(root)

            await manager.transition_state(sess, AGENT_STATE_TERMINATING)
            await manager.transition_state(sess, AGENT_STATE_TERMINATED)
            orch.release_session(sess)

            self.assertNotIn(sess, manager._session_contexts)
            self.assertNotIn(sess, manager._session_locks)
            self.assertNotIn(sess, state_machine._iteration_count_by_session)
            self.assertFalse(any(k[0] == sess for k in shard_writer._active_shard_by_key))
            self.assertNotIn(sess, orch._session_messages)
            self.assertNotIn(sess, orch._session_workspaces)

    async def test_06_path_async_lock_registry_reclaims_idle_locks_via_weakref(self):
        loop = asyncio.get_running_loop()
        with tempfile.TemporaryDirectory() as tmpdir:
            target = Path(tmpdir) / "ephemeral_target.bejson"
            lock = path_async_lock_for(target)
            key = str(target.resolve())
            loop_map = _async_lock_registry_by_loop.get(loop)
            self.assertIsNotNone(loop_map)
            self.assertIn(key, loop_map)

            del lock
            gc.collect()
            self.assertNotIn(key, loop_map)

    async def test_07_desktop_hud_line_buf_bounded_and_cleared_on_stop(self):
        desktop = DesktopDecstbmHudEngine(stdout_stream=io.StringIO())
        r_fd, w_fd = os.pipe()
        try:
            os.set_blocking(r_fd, False)
            desktop._reader_fd = r_fd
            desktop._last_snapshot = _make_snapshot()
            desktop._line_buf = "A" * (desktop._max_line_buf_chars - 50)
            os.write(w_fd, b"B" * 200)
            desktop._on_stdin_readable()
            self.assertEqual(len(desktop._line_buf), desktop._max_line_buf_chars)
            self.assertTrue(desktop._line_buf.endswith("B" * 200))

            desktop._reader_fd = None
            await desktop.hud_stop()
            self.assertEqual(desktop._line_buf, "")
        finally:
            os.close(r_fd)
            os.close(w_fd)

    async def test_08_atomic_writer_closes_raw_fd_when_fdopen_fails(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            target = Path(tmpdir) / "target.txt"
            opened_fds = []
            orig_mkstemp = tempfile.mkstemp

            def _spy_mkstemp(*args, **kwargs):
                fd, path = orig_mkstemp(*args, **kwargs)
                opened_fds.append((fd, path))
                return fd, path

            with mock.patch("tempfile.mkstemp", side_effect=_spy_mkstemp), \
                 mock.patch("os.fdopen", side_effect=OSError("injected fdopen failure")):
                with self.assertRaises(Exception):
                    atomic_replace_file_content(target, "hello")

            self.assertEqual(len(opened_fds), 1)
            fd, temp_path = opened_fds[0]
            with self.assertRaises(OSError):
                os.fstat(fd)
            self.assertFalse(os.path.exists(temp_path))


if __name__ == "__main__":
    unittest.main()
