# Domains: [global, python, bejson105, libraries_105]
"""
lib_bejson_modern_agent_hud_controller.py | RenderScheduler (<=10 Hz, injectable clock) & HudController (hot-swap, rollback, logging bridge, confirmation degrade) | 10109 | 2026-12-17 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | 57211a63-18bf-4cfa-8bef-06468e3fcced
"""
from __future__ import annotations

import asyncio
import logging
import sys
import time
from dataclasses import replace
from typing import Any, Callable, Optional

from agent_core.hud.lib_bejson_modern_agent_hud_capabilities import viewport_to_component_name
from agent_core.hud.lib_bejson_modern_agent_hud_confirmation_bridge import HudConfirmationBridge
from agent_core.hud.lib_bejson_modern_agent_hud_init_args_factory import ComponentInitArgsFactory
from agent_core.hud.lib_bejson_modern_agent_hud_logging_bridge import HudLoggingBridgeHandler
from agent_core.hud.lib_bejson_modern_agent_slash_commands import execute_operator_slash_action
from agent_core.hud.lib_bejson_modern_agent_hud_reducer import reduce_hud_state
from agent_core.hud.lib_bejson_modern_agent_hud_replay import HudReplayLedger
from agent_core.hud.lib_bejson_modern_agent_hud_slot_registry import HudSlotRegistry
from agent_core.hud.lib_bejson_modern_agent_hud_terminal_guard import TERMINAL_RESET_SEQUENCE, TerminalGuard
from agent_core.lib_bejson_modern_agent_constants import (
    HUD_MAX_REFRESH_HZ,
    HUD_SUBMENU_FRAME_COLS,
    HUD_VIEWPORT_HEADLESS,
)
from agent_core.lib_bejson_modern_agent_errors import E_AGENT_HUD_SWAP_FAILED, AgentError
from agent_core.registry.lib_bejson_modern_agent_component_router import ComponentRouter
from agent_core.registry.lib_bejson_modern_agent_engine_switcher import EngineSwitchCoordinator
from agent_core.spi.lib_bejson_modern_agent_hud_interfaces import (
    HUD_EVENT_CHAT_EXPAND_TOGGLED,
    HUD_EVENT_CONFIRM_REQUESTED,
    HUD_EVENT_FEEDBACK_SET,
    HUD_EVENT_LOG_RECORD,
    HUD_EVENT_CONFIRM_RESOLVED,
    HUD_EVENT_ENGINE_SWAPPED,
    HUD_EVENT_SESSION_CREATED,
    HUD_EVENT_SESSION_SELECTED,
    HUD_EVENT_THINKING_TOGGLED,
    HUD_EVENT_TRANSCRIPT_CLEARED,
    HUD_EVENT_VIEWPORT_RESIZED,
    HudCommand,
    HudEngineInterface,
    HudEvent,
    HudSnapshot,
    TelemetryBusInterface,
)
from agent_core.spi.lib_bejson_modern_agent_interfaces import (
    OrchestratorInterface,
    ProcessRecorderInterface,
    ProviderTransportInterface,
    SessionManagerInterface,
    ToolExecutorInterface,
)

LOGGER = logging.getLogger("modern_agent.hud.controller")
VERSION = 10109

IMMEDIATE_FLUSH_EVENTS = frozenset({
    HUD_EVENT_CONFIRM_REQUESTED,
    HUD_EVENT_CONFIRM_RESOLVED,
    HUD_EVENT_VIEWPORT_RESIZED,
    HUD_EVENT_CHAT_EXPAND_TOGGLED,
})


class RenderScheduler:
    """Coalesces render calls to <= HUD_MAX_REFRESH_HZ with injectable clock and unthrottled replay mode (I7/M10)."""

    def __init__(
        self,
        refresh_hz: int = HUD_MAX_REFRESH_HZ,
        *,
        clock_fn: Optional[Callable[[], float]] = None,
        unthrottled: bool = False,
    ):
        self.effective_hz = max(1, min(int(refresh_hz), HUD_MAX_REFRESH_HZ))
        self.min_interval = 1.0 / self.effective_hz
        self._clock = clock_fn or time.monotonic
        self._unthrottled = bool(unthrottled)
        self._last_render_ts = -1e9
        self._paused = False
        self._dirty = False
        self.render_count = 0

    def pause(self) -> None:
        self._paused = True

    def resume(self) -> None:
        self._paused = False

    def maybe_render(
        self,
        renderer: HudEngineInterface,
        snapshot: HudSnapshot,
        *,
        force: bool = False,
    ) -> bool:
        if self._paused:
            self._dirty = True
            return False
        now = self._clock()
        if not self._unthrottled and not force and (now - self._last_render_ts) < self.min_interval:
            self._dirty = True
            return False
        renderer.render_snapshot(snapshot)
        self._last_render_ts = now
        self._dirty = False
        self.render_count += 1
        return True


class HudController:
    """Drives the Tier 7 HUD microkernel: bus subscription, reducer, scheduler, hot-swap, logging, and commands."""

    def __init__(
        self,
        router: ComponentRouter,
        bus: TelemetryBusInterface,
        renderer: HudEngineInterface,
        initial_snapshot: HudSnapshot,
        *,
        slot_registry: Optional[HudSlotRegistry] = None,
        confirmation_bridge: Optional[HudConfirmationBridge] = None,
        replay_ledger: Optional[HudReplayLedger] = None,
        init_args_factory: Optional[ComponentInitArgsFactory] = None,
        orchestrator: Any = None,
        scheduler: Optional[RenderScheduler] = None,
        stdout_stream=None,
    ):
        self.router = router
        self.bus = bus
        self.renderer = renderer
        self.snapshot = initial_snapshot
        if router is not None and router.config.get("hud.chat_expand_default") is False:
            self.snapshot = replace(self.snapshot, responses_expanded=False)
        self.slot_registry = slot_registry
        self.bridge = confirmation_bridge
        self.replay_ledger = replay_ledger
        self.init_args_factory = init_args_factory
        self.orchestrator = orchestrator
        self._stdout = stdout_stream if stdout_stream is not None else sys.stdout

        cfg_hz = int(router.config.get("hud.refresh_hz", HUD_MAX_REFRESH_HZ))
        self.scheduler = scheduler or RenderScheduler(refresh_hz=cfg_hz)
        self.switcher = EngineSwitchCoordinator(router)
        self.logging_bridge = HudLoggingBridgeHandler(bus)
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._quit_event: Optional[asyncio.Event] = None
        self.terminal_guard = TerminalGuard(
            stdout_stream=self._stdout,
            on_interrupt=self._schedule_interrupt_cancel,
            on_double_interrupt_quit=self._schedule_double_interrupt_quit,
            is_idle_fn=lambda: self.snapshot.agent_state == "IDLE",
        )
        self._sub_id: Optional[str] = None
        self._running = False
        self._quit_requested = False
        self._background_tasks: set = set()

    def _spawn_background_task(self, coro) -> None:
        task = asyncio.create_task(coro)
        self._background_tasks.add(task)
        task.add_done_callback(self._background_tasks.discard)

    def _schedule_interrupt_cancel(self) -> None:
        if self._loop is not None and not self._loop.is_closed():
            try:
                self._loop.call_soon_threadsafe(
                    lambda: self._spawn_background_task(self.handle_command(HudCommand("cancel_turn", {})))
                )
            except RuntimeError:
                pass

    def _schedule_double_interrupt_quit(self) -> None:
        self._quit_requested = True
        if self._loop is not None and not self._loop.is_closed() and self._quit_event is not None:
            try:
                self._loop.call_soon_threadsafe(self._quit_event.set)
            except RuntimeError:
                pass

    @property
    def quit_requested(self) -> bool:
        return self._quit_requested

    async def wait_until_quit(self) -> None:
        if self._quit_requested:
            return
        if self._quit_event is None:
            self._quit_event = asyncio.Event()
        await self._quit_event.wait()

    async def start(self, *, capture_logging: bool = True, install_terminal_guard: bool = False) -> None:
        if self._running:
            return
        self._running = True
        try:
            try:
                self._loop = asyncio.get_running_loop()
            except RuntimeError:
                self._loop = None
            self._quit_event = asyncio.Event()
            if capture_logging and self.renderer.engine_mode_id() != HUD_VIEWPORT_HEADLESS:
                self.logging_bridge.install()
            if install_terminal_guard and self.renderer.engine_mode_id() != HUD_VIEWPORT_HEADLESS:
                self.terminal_guard.install(install_signals=True)
            try:
                self._sub_id = self.bus.subscribe(self._on_event, replay_pre_attach=True)
            except TypeError:
                self._sub_id = self.bus.subscribe(self._on_event)
            await self.bus.drain()
            await self.renderer.hud_start(self.snapshot, self.handle_command)
        except BaseException:
            self._running = False
            if self._sub_id is not None:
                self.bus.unsubscribe(self._sub_id)
                self._sub_id = None
            self.logging_bridge.uninstall()
            self.terminal_guard.uninstall()
            raise

    async def stop(self) -> None:
        if not self._running:
            return
        self._running = False
        if self._sub_id is not None:
            self.bus.unsubscribe(self._sub_id)
            self._sub_id = None
        pending = [t for t in list(self._background_tasks) if not t.done()]
        for task in pending:
            task.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
        self._background_tasks.clear()
        await self.renderer.hud_stop()
        self.logging_bridge.uninstall()
        self.terminal_guard.uninstall()

    def _resolve_active_cwd(self) -> str:
        sid = self.snapshot.active_session_uuid
        orch = getattr(self, "orchestrator", None)
        if orch is not None and sid:
            sm = getattr(orch, "session_manager", None)
            if sm is not None:
                try:
                    ctx = sm.get_session(sid)
                    wd = str(getattr(ctx, "working_directory_path", "") or "")
                    if wd:
                        return wd
                except Exception:
                    pass
        return self.snapshot.working_directory

    def _on_event(self, event: HudEvent) -> None:
        self.snapshot = reduce_hud_state(self.snapshot, event)
        cwd_now = self._resolve_active_cwd()
        if cwd_now and cwd_now != self.snapshot.working_directory:
            self.snapshot = replace(self.snapshot, working_directory=cwd_now)
        if self.slot_registry is not None:
            self.snapshot = replace(self.snapshot, slots=self.slot_registry.build_view_models(self.snapshot))
        if self.bridge is not None and event.event_type in (HUD_EVENT_SESSION_CREATED, HUD_EVENT_SESSION_SELECTED):
            self.bridge.set_active_session(self.snapshot.active_session_uuid)
        if self.replay_ledger is not None:
            try:
                self.replay_ledger.append_event(event, agent_state=self.snapshot.agent_state)
            except Exception as exc:
                LOGGER.warning("hud replay ledger append failed: %s", exc)
        active_sub = getattr(self.renderer, "_active_submenu_title", None)
        if active_sub is not None and self.slot_registry is not None and hasattr(self.renderer, "open_submenu"):
            slot_id = self.snapshot.active_slot_id
            eng = self.slot_registry.engine_for(slot_id)
            if eng is not None and slot_id.replace("slot.", "") == active_sub:
                self.renderer.open_submenu(active_sub, eng.render_mobile_submenu_lines(self.snapshot, HUD_SUBMENU_FRAME_COLS))
        force = event.event_type in IMMEDIATE_FLUSH_EVENTS
        self.scheduler.maybe_render(self.renderer, self.snapshot, force=force)

    async def switch_viewport(self, target_mode: str, *, output_format: str = "text") -> HudEngineInterface:
        """Safe mid-turn viewport hot-swap with atomic rollback on failure (E584) and zero dropped events (§6.4)."""
        old_renderer = self.renderer
        old_mode = old_renderer.engine_mode_id()
        old_comp = viewport_to_component_name(old_mode)
        target_comp = viewport_to_component_name(target_mode)

        self.scheduler.pause()
        try:
            await old_renderer.hud_stop()
            await old_renderer.hud_eject()
            try:
                self._stdout.write(TERMINAL_RESET_SEQUENCE)
                self._stdout.flush()
            except Exception as _exc:
                LOGGER.debug("suppressed error in %s:%d: %s", __name__, 262, _exc)
            self.router.reset("hud", old_comp)
            self.router.reset("hud", target_comp)
            new_renderer = self.router.resolve(
                "hud",
                target_comp,
                HudEngineInterface,
                capabilities=self.snapshot.capabilities,
                config=self.router.config,
                output_format=output_format,
                stdout_stream=self._stdout,
            )
            self.snapshot = replace(self.snapshot, viewport_mode=new_renderer.engine_mode_id())
            await new_renderer.hud_start(self.snapshot, self.handle_command)
            self.renderer = new_renderer
            is_interactive = new_renderer.engine_mode_id() != HUD_VIEWPORT_HEADLESS
            if self.bridge is not None:
                self.bridge.set_interactive_enabled(is_interactive)
            if is_interactive:
                self.logging_bridge.install()
            else:
                self.logging_bridge.uninstall()
            self.scheduler.resume()
            self.scheduler.maybe_render(self.renderer, self.snapshot, force=True)
            return new_renderer
        except Exception as exc:
            # Atomic rollback to previous renderer, or headless last resort
            try:
                await old_renderer.hud_start(self.snapshot, self.handle_command)
                self.renderer = old_renderer
                self.snapshot = replace(self.snapshot, viewport_mode=old_mode)
            except Exception as rb_exc:
                LOGGER.warning("HUD renderer rollback failed; degrading to headless: %s", rb_exc, exc_info=True)
                self.router.reset("hud", "renderer_headless")
                fallback = self.router.resolve("hud", "renderer_headless", HudEngineInterface, stdout_stream=self._stdout)
                self.renderer = fallback
                self.snapshot = replace(self.snapshot, viewport_mode=HUD_VIEWPORT_HEADLESS)
                if self.bridge is not None:
                    self.bridge.set_interactive_enabled(False)
            self.scheduler.resume()
            raise AgentError(f"viewport swap to {target_mode!r} failed: {exc}", E_AGENT_HUD_SWAP_FAILED) from exc

    async def swap_core_engine(
        self,
        subsystem: str,
        component: str,
        interface: type,
        new_class_path: str,
    ) -> Any:
        """IDLE-only core engine swap via EngineSwitchCoordinator with ComponentInitArgsFactory kwargs (H10/H11)."""
        kwargs = self.init_args_factory.kwargs_for(subsystem, component) if self.init_args_factory else {}
        swapped = await self.switcher.swap(
            subsystem,
            component,
            interface,
            new_class_path,
            session_state_enum=self.snapshot.agent_state,
            **kwargs,
        )
        short_name = new_class_path.rpartition(".")[2]
        self.bus.emit_nowait(
            HudEvent(
                0.0, "", 0, self.snapshot.active_session_uuid, "T7",
                HUD_EVENT_ENGINE_SWAPPED,
                payload={"subsystem": subsystem, "component": component, "engine_short_name": short_name},
            )
        )
        await self.bus.drain()
        return swapped

    async def handle_command(self, cmd: HudCommand) -> None:
        ct = cmd.command_type
        p = cmd.payload
        if ct == "quit":
            self._quit_requested = True
            if self._quit_event is not None:
                self._quit_event.set()
            return
        if ct == "select_slot":
            slot_id = str(p.get("slot_id", ""))
            if not slot_id and p.get("hotkey") and self.slot_registry is not None:
                slot_id = self.slot_registry.slot_id_for_hotkey(str(p.get("hotkey"))) or ""
            if slot_id:
                cwd_now = self._resolve_active_cwd()
                self.snapshot = replace(self.snapshot, active_slot_id=slot_id, working_directory=cwd_now)
                if self.slot_registry is not None and hasattr(self.renderer, "open_submenu"):
                    eng = self.slot_registry.engine_for(slot_id)
                    if eng is not None:
                        lines = eng.render_mobile_submenu_lines(self.snapshot, HUD_SUBMENU_FRAME_COLS)
                        self.renderer.open_submenu(slot_id.replace("slot.", ""), lines)
                self.scheduler.maybe_render(self.renderer, self.snapshot, force=True)
            return
        if ct == "new_session" and self.orchestrator is not None:
            ctx = await self.orchestrator.open_session()
            sid = ctx.session_uuid
            if self.bridge is not None:
                self.bridge.set_active_session(sid)
            self.bus.emit_nowait(
                HudEvent(0.0, "", 0, sid, "T7", HUD_EVENT_SESSION_SELECTED, payload={"session_uuid": sid})
            )
            await self.bus.drain()
            return
        if ct == "swap_engine":
            subsys = str(p.get("subsystem", ""))
            comp = str(p.get("component", ""))
            cls_path = str(p.get("class_path", ""))
            iface = p.get("interface") or {
                ("provider", "provider_transport"): ProviderTransportInterface,
                ("session", "session_manager"): SessionManagerInterface,
                ("action", "tool_executor"): ToolExecutorInterface,
                ("process", "process_recorder"): ProcessRecorderInterface,
                ("event_loop", "orchestrator"): OrchestratorInterface,
            }.get((subsys, comp))
            if subsys and comp and cls_path and iface is not None:
                await self.swap_core_engine(subsys, comp, iface, cls_path)
            return
        if ct == "refresh":
            self.scheduler.maybe_render(self.renderer, self.snapshot, force=True)
            return
        if ct == "toggle_thinking":
            self.bus.emit_nowait(HudEvent(0.0, "", 0, self.snapshot.active_session_uuid, "T7", HUD_EVENT_THINKING_TOGGLED, payload={}))
            await self.bus.drain()
            return
        if ct == "toggle_chat_expand":
            cfg = getattr(getattr(self, "router", None), "config", None)
            if cfg is not None and not cfg.gate_enabled("gate.hud.chat_expand_toggle_enabled", default=True):
                self.bus.emit_nowait(
                    HudEvent(
                        0.0, "", 0, self.snapshot.active_session_uuid, "T7",
                        HUD_EVENT_FEEDBACK_SET,
                        payload={"kind": "INFO", "raw_message": "Expand toggle is config-gated off."},
                    )
                )
                await self.bus.drain()
                return
            self.bus.emit_nowait(
                HudEvent(0.0, "", 0, self.snapshot.active_session_uuid, "T7", HUD_EVENT_CHAT_EXPAND_TOGGLED, payload={})
            )
            await self.bus.drain()
            return
        if ct == "clear_transcript":
            self.bus.emit_nowait(HudEvent(0.0, "", 0, self.snapshot.active_session_uuid, "T7", HUD_EVENT_TRANSCRIPT_CLEARED, payload={}))
            await self.bus.drain()
            return
        if ct == "confirm_decision" and self.bridge is not None:
            self.bridge.submit_operator_input(str(p.get("raw_input", "")))
            await self.bus.drain()
            return
        if ct == "switch_viewport":
            await self.switch_viewport(str(p.get("target", HUD_VIEWPORT_HEADLESS)))
            return
        if ct == "select_session":
            self.bus.emit_nowait(
                HudEvent(
                    0.0, "", 0, str(p.get("session_uuid", "")), "T7",
                    HUD_EVENT_SESSION_SELECTED,
                    payload={"session_uuid": p.get("session_uuid", ""), "transcript": p.get("transcript", ())},
                )
            )
            await self.bus.drain()
            return
        if ct == "resume_session" and self.orchestrator is not None:
            sid = str(p.get("session_uuid", ""))
            if sid and hasattr(self.orchestrator, "resume_session"):
                await self.orchestrator.resume_session(sid)
                hydrated_msgs = getattr(self.orchestrator, "_session_messages", {}).get(sid, ())
                transcript = tuple(
                    (str(getattr(m, "actor_role_enum", "USER")), "00:00:00", str(getattr(m, "content_text", "")))
                    for m in hydrated_msgs
                )
                if self.bridge is not None:
                    self.bridge.set_active_session(sid)
                self.bus.emit_nowait(
                    HudEvent(
                        0.0, "", 0, sid, "T7", HUD_EVENT_SESSION_SELECTED,
                        payload={"session_uuid": sid, "transcript": transcript},
                    )
                )
                await self.bus.drain()
            return
        if ct == "cancel_turn" and self.orchestrator is not None:
            if self.snapshot.active_session_uuid:
                await self.orchestrator.cancel_turn(self.snapshot.active_session_uuid)
            return
        if ct == "slash_action":
            sid = str(p.get("session_uuid") or self.snapshot.active_session_uuid)
            out_msg = execute_operator_slash_action(
                str(p.get("name", "")),
                list(p.get("args", [])),
                orchestrator=self.orchestrator,
                session_uuid=sid,
                config=getattr(getattr(self, 'router', None), 'config', None),
                raw=str(p.get("raw", "")),
            )
            self._last_slash_output = out_msg
            self.bus.emit_nowait(
                HudEvent(0.0, "", 0, sid, "T7", HUD_EVENT_LOG_RECORD, payload={"message": out_msg, "level": "INFO"})
            )
            await self.bus.drain()
            return
        if ct == "prompt" and self.orchestrator is not None:
            sid = str(p.get("session_uuid") or self.snapshot.active_session_uuid)
            text = str(p.get("text", "")).strip()
            if sid and text:
                await self.orchestrator.run_turn(sid, text)
                await self.bus.drain()
