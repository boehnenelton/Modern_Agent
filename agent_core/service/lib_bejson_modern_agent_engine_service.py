# Domains: [global, python, agent_harness, automation]
"""
lib_bejson_modern_agent_engine_service.py | Thread-safe async-to-sync service host exposing Modern_Agent engines to WSGI/Flask and external wrappers | 10110 | 2026-12-20 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | f72f578a-28b6-43c1-bb04-5107e9f93328
"""
from __future__ import annotations

import asyncio
import logging
import queue
import threading
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from agent_core.lib_bejson_modern_agent_errors import (
    AgentError,
    E_AGENT_SHUTDOWN_IN_PROGRESS,
)
from agent_core.primitives.lib_bejson_modern_agent_config import ModularConfig

VERSION = 10110
LOGGER = logging.getLogger("modern_agent.service")



class ServiceConfirmationBridge:
    """Thread-safe confirmation queue bridging headless PolicyConfirmationDispatcher to WSGI/Flask APIs (SEC-01)."""

    def __init__(self, service: "ModernAgentEngineService", timeout_seconds: float = 30.0) -> None:
        self._service = service
        self.timeout_seconds = max(1.0, float(timeout_seconds))
        self._lock = threading.Lock()
        self._pending: Dict[str, Dict[str, Any]] = {}

    async def decision_callback(self, action_request: Any, assessment: Any) -> str:
        import secrets as _secrets
        from agent_core.spi.lib_bejson_modern_agent_interfaces import (
            CONFIRMATION_APPROVED,
            CONFIRMATION_DECLINED,
            CONFIRMATION_TIMEOUT,
        )

        loop = asyncio.get_running_loop()
        fut: "asyncio.Future[str]" = loop.create_future()
        request_id = f"cfm_{_secrets.token_hex(8)}"
        tool_call = getattr(action_request, "tool_call", None)
        tool_name = str(getattr(tool_call, "tool_name", getattr(action_request, "tool_name", "unknown")))
        session_uuid = str(getattr(action_request, "session_uuid", ""))
        risk_level = str(getattr(assessment, "risk_level_enum", "HIGH"))
        reason = str(getattr(assessment, "reason_text", ""))
        meta = {
            "request_id": request_id,
            "session_uuid": session_uuid,
            "tool_name": tool_name,
            "risk_level": risk_level,
            "reason": reason,
            "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
        with self._lock:
            self._pending[request_id] = {"meta": meta, "future": fut, "loop": loop}
        self._service.publish_event("CONFIRMATION_REQUESTED", meta)
        try:
            return await asyncio.wait_for(fut, timeout=self.timeout_seconds)
        except asyncio.TimeoutError:
            with self._lock:
                self._pending.pop(request_id, None)
            self._service.publish_event("CONFIRMATION_TIMEOUT", {"request_id": request_id})
            return CONFIRMATION_TIMEOUT
        except asyncio.CancelledError:
            with self._lock:
                self._pending.pop(request_id, None)
            return CONFIRMATION_DECLINED

    def list_pending(self) -> List[Dict[str, Any]]:
        with self._lock:
            return [dict(entry["meta"]) for entry in self._pending.values()]

    def resolve(self, request_id: str, approved: bool) -> bool:
        from agent_core.spi.lib_bejson_modern_agent_interfaces import (
            CONFIRMATION_APPROVED,
            CONFIRMATION_DECLINED,
        )

        with self._lock:
            entry = self._pending.pop(request_id, None)
        if entry is None:
            return False
        verdict = CONFIRMATION_APPROVED if approved else CONFIRMATION_DECLINED
        loop = entry["loop"]
        fut = entry["future"]

        def _set() -> None:
            if not fut.done():
                fut.set_result(verdict)

        try:
            loop.call_soon_threadsafe(_set)
        except RuntimeError:
            return False
        return True


class ModernAgentEngineService:
    """Owns a dedicated background asyncio event loop hosting the Modern_Agent runtime stack.

    Provides synchronous, thread-safe methods so WSGI frameworks (such as Flask)
    can drive sessions, turns, engine inspection, confirmations, and SSE event
    streams without blocking or leaking event loops.
    """

    def __init__(
        self,
        config: Optional[ModularConfig] = None,
        *,
        project_root: Optional[Path] = None,
        orchestrator_factory: Optional[Callable[[], Any]] = None,
        version_tag: str = "V10110-PKG159",
        require_credentials: bool = False,
    ) -> None:
        self._config = config
        self._project_root = (
            Path(project_root).resolve()
            if project_root is not None
            else Path(__file__).resolve().parents[2]
        )
        self._orchestrator_factory = orchestrator_factory
        self._version_tag = version_tag
        self._require_credentials = require_credentials

        self._state_lock = threading.Lock()
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._thread: Optional[threading.Thread] = None
        self._started_monotonic: float = 0.0
        self._started: bool = False

        self._router: Any = None
        self._orchestrator: Any = None
        self._session_stack: Any = None
        self._confirmation_bridge: Any = None

        self._sub_lock = threading.Lock()
        self._subscribers: List["queue.Queue[Dict[str, Any]]"] = []
        self._heartbeat: Any = None

    @property
    def heartbeat(self) -> Any:
        """Return the lazily initialized native ModernAgentHeartbeatRunner bound to this service."""
        with self._state_lock:
            if self._heartbeat is None:
                from agent_core.service.lib_bejson_modern_agent_heartbeat import ModernAgentHeartbeatRunner
                self._heartbeat = ModernAgentHeartbeatRunner(self, data_dir=self._project_root / "data")
            return self._heartbeat

    @property
    def is_running(self) -> bool:
        """Return True when the background event loop and orchestrator are active."""
        with self._state_lock:
            return self._started and self._loop is not None and not self._loop.is_closed()

    def start(self) -> None:
        """Start the background asyncio loop thread and initialize the Modern_Agent runtime."""
        with self._state_lock:
            if self._started:
                return
            ready_event = threading.Event()
            startup_cancelled = threading.Event()
            startup_error: List[BaseException] = []

            def _loop_runner() -> None:
                loop = asyncio.new_event_loop()
                asyncio.set_event_loop(loop)
                self._loop = loop
                try:
                    loop.run_until_complete(self._async_bootstrap())
                except BaseException as exc:  # noqa: BLE001
                    startup_error.append(exc)
                    ready_event.set()
                    loop.close()
                    self._loop = None
                    return
                ready_event.set()
                try:
                    if not startup_cancelled.is_set():
                        loop.run_forever()
                finally:
                    try:
                        loop.run_until_complete(self._async_teardown())
                    except Exception as exc:  # noqa: BLE001
                        LOGGER.warning("service async teardown warning: %s", exc)
                    pending = [t for t in asyncio.all_tasks(loop) if not t.done()]
                    for task in pending:
                        task.cancel()
                    if pending:
                        loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
                    loop.close()
                    self._loop = None

            self._thread = threading.Thread(
                target=_loop_runner,
                name="modern-agent-engine-loop",
                daemon=True,
            )
            self._thread.start()
            ready = ready_event.wait(timeout=30.0)
            if startup_error:
                self._thread.join(timeout=2.0)
                self._thread = None
                raise startup_error[0]
            if not ready:
                startup_cancelled.set()
                if self._loop is not None and not self._loop.is_closed():
                    try:
                        self._loop.call_soon_threadsafe(self._loop.stop)
                    except RuntimeError:
                        pass
                LOGGER.warning("ModernAgentEngineService startup timed out; cancellation flag set for daemon thread.")
                raise RuntimeError("ModernAgentEngineService startup timed out after 30.0s.")
            if self._loop is None:
                raise RuntimeError("ModernAgentEngineService failed to start background event loop.")
            self._started_monotonic = time.monotonic()
            self._started = True
            LOGGER.info("ModernAgentEngineService started (%s)", self._version_tag)

    def stop(self) -> None:
        """Gracefully shut down the orchestrator and join the background event loop thread."""
        with self._state_lock:
            if not self._started:
                return
            loop = self._loop
            thread = self._thread
            self._started = False

        if getattr(self, "_confirmation_bridge", None) is not None:
            try:
                for item in self._confirmation_bridge.list_pending():
                    self._confirmation_bridge.resolve(item["request_id"], False)
            except Exception as exc:  # noqa: BLE001
                LOGGER.debug("confirmation bridge drain warning: %s", exc)

        if self._heartbeat is not None:
            try:
                self._heartbeat.stop()
            except Exception as exc:  # noqa: BLE001
                LOGGER.warning("heartbeat stop warning: %s", exc)

        if loop is not None and not loop.is_closed():
            try:
                loop.call_soon_threadsafe(loop.stop)
            except RuntimeError:
                LOGGER.debug("event loop closed before call_soon_threadsafe(loop.stop)")
        if thread is not None and thread.is_alive():
            thread.join(timeout=10.0)
        still_alive = thread is not None and thread.is_alive()
        if still_alive:
            LOGGER.warning("background event loop thread did not exit within 10.0s; retaining references")

        dropped_shutdown_events = 0
        with self._sub_lock:
            for sub_q in self._subscribers:
                try:
                    sub_q.put_nowait({"event_type": "SERVICE_SHUTDOWN", "payload": {}})
                except queue.Full:
                    dropped_shutdown_events += 1
            self._subscribers.clear()
        if dropped_shutdown_events:
            LOGGER.debug("SERVICE_SHUTDOWN event dropped for %d full subscriber queue(s)", dropped_shutdown_events)

        if not still_alive:
            with self._state_lock:
                self._thread = None
                self._orchestrator = None
                self._router = None
                self._session_stack = None
                self._confirmation_bridge = None
        LOGGER.info("ModernAgentEngineService stopped.")

    def __enter__(self) -> "ModernAgentEngineService":
        self.start()
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.stop()

    async def _async_bootstrap(self) -> None:
        if self._orchestrator_factory is not None:
            self._orchestrator = self._orchestrator_factory()
            if hasattr(self._orchestrator, "start"):
                await self._orchestrator.start()
            return

        from agent_core.registry.lib_bejson_modern_agent_action_composer import compose_action_stack
        from agent_core.registry.lib_bejson_modern_agent_component_router import ComponentRouter
        from agent_core.registry.lib_bejson_modern_agent_event_loop_composer import compose_event_loop_stack
        from agent_core.registry.lib_bejson_modern_agent_process_composer import compose_process_stack
        from agent_core.registry.lib_bejson_modern_agent_provider_composer import compose_provider_stack
        from agent_core.registry.lib_bejson_modern_agent_session_composer import compose_session_stack
        from agent_core.registry.lib_bejson_modern_agent_storage_composer import compose_storage_stack

        cfg = self._config if self._config is not None else ModularConfig.from_file()
        self._config = cfg
        router = ComponentRouter(cfg)
        data_dir = self._project_root / "data"
        db_dir = self._project_root / "db"
        storage = compose_storage_stack(router, db_dir)
        process = compose_process_stack(router, storage)
        session = compose_session_stack(router, storage, process, data_dir)
        cfm_timeout = float(cfg.get("gatekeeper_confirmation_timeout_seconds", 30.0) or 30.0)
        self._confirmation_bridge = ServiceConfirmationBridge(self, timeout_seconds=cfm_timeout)
        action = compose_action_stack(
            router,
            storage,
            process,
            decision_callback=self._confirmation_bridge.decision_callback,
        )
        provider = compose_provider_stack(router)
        if self._require_credentials:
            provider.credential_resolver.resolve()
        orchestrator = compose_event_loop_stack(router, session, provider, action, data_dir).orchestrator
        await orchestrator.start()
        self._router = router
        self._session_stack = session
        self._orchestrator = orchestrator

    async def _async_teardown(self) -> None:
        if self._orchestrator is not None and hasattr(self._orchestrator, "shutdown"):
            await self._orchestrator.shutdown()

    def _run_coro(self, coro: Any, timeout_sec: float = 60.0) -> Any:
        with self._state_lock:
            if not self._started or self._loop is None or self._loop.is_closed():
                raise AgentError("engine service is not running", E_AGENT_SHUTDOWN_IN_PROGRESS)
            loop = self._loop
        future = asyncio.run_coroutine_threadsafe(coro, loop)
        try:
            return future.result(timeout=timeout_sec)
        except TimeoutError:
            future.cancel()
            raise

    def publish_event(self, event_type: str, payload: Optional[Dict[str, Any]] = None) -> None:
        """Broadcast a structured event dictionary to all active SSE subscribers."""
        envelope = {
            "event_type": event_type,
            "ts_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "payload": dict(payload or {}),
        }
        with self._sub_lock:
            for sub_q in list(self._subscribers):
                try:
                    sub_q.put_nowait(envelope)
                except queue.Full:
                    try:
                        sub_q.get_nowait()
                        sub_q.put_nowait(envelope)
                    except (queue.Empty, queue.Full):
                        pass

    def subscribe_events(self, maxsize: int = 128) -> "queue.Queue[Dict[str, Any]]":
        """Register and return a bounded queue receiving live service events."""
        sub_q: "queue.Queue[Dict[str, Any]]" = queue.Queue(maxsize=maxsize)
        with self._sub_lock:
            self._subscribers.append(sub_q)
        return sub_q

    def unsubscribe_events(self, sub_q: "queue.Queue[Dict[str, Any]]") -> None:
        """Remove a previously registered event subscriber queue."""
        with self._sub_lock:
            if sub_q in self._subscribers:
                self._subscribers.remove(sub_q)

    def _subscriber_count(self) -> int:
        with self._sub_lock:
            return len(self._subscribers)

    def health(self) -> Dict[str, Any]:
        """Return live service health, uptime, version, and active session count."""
        running = self.is_running
        uptime = round(max(0.0, time.monotonic() - self._started_monotonic), 2) if running else 0.0
        sessions_count = len(self.list_sessions()) if running else 0
        hb_state = self._heartbeat.read_state() if self._heartbeat is not None else {}
        return {
            "status": "ok" if running else "stopped",
            "version": self._version_tag,
            "uptime_sec": uptime,
            "active_sessions": sessions_count,
            "subscribers": self._subscriber_count(),
            "heartbeat_status": str(hb_state.get("status", "IDLE")),
            "killswitch_halted": bool((hb_state.get("killswitch") or {}).get("armed", False)),
        }


    def readiness(self) -> Dict[str, Any]:
        """Return deep readiness probe evaluating loop liveness, killswitch, and orchestrator state."""
        running = self.is_running
        orchestrator_ok = self._orchestrator is not None
        hb_state = self._heartbeat.read_state() if self._heartbeat is not None else {}
        killswitch_halted = bool((hb_state.get("killswitch") or {}).get("armed", False))
        unhealthy_engines: List[str] = []
        if self._router is not None and hasattr(self._router, "cached_instances"):
            for key, inst in list(getattr(self._router, "cached_instances", {}).items()):
                if hasattr(inst, "health_check"):
                    try:
                        rep = inst.health_check()
                        if hasattr(rep, "healthy") and not rep.healthy:
                            unhealthy_engines.append(str(key))
                    except Exception as exc:  # noqa: BLE001
                        LOGGER.warning("readiness health_check failed for %s: %s", key, exc)
                        unhealthy_engines.append(str(key))
        ready = running and orchestrator_ok and (not killswitch_halted) and (len(unhealthy_engines) == 0)
        return {
            "ready": ready,
            "status": "ready" if ready else "not_ready",
            "version": self._version_tag,
            "checks": {
                "event_loop_running": running,
                "orchestrator_initialized": orchestrator_ok,
                "killswitch_unarmed": not killswitch_halted,
                "engines_healthy": len(unhealthy_engines) == 0,
            },
            "unhealthy_engines": unhealthy_engines,
        }

    def list_engines(self) -> List[Dict[str, Any]]:
        """Return configured subsystem/component engine slot metadata."""
        if self._config is None:
            return []
        rows: List[Dict[str, Any]] = []
        for sub_name, sub_cfg in self._config.subsystems.items():
            for comp_name, comp_cfg in sub_cfg.components.items():
                rows.append(
                    {
                        "subsystem": sub_name,
                        "component": comp_name,
                        "enabled": bool(sub_cfg.enabled and comp_cfg.enabled),
                        "engine_class": str(comp_cfg.engine_class),
                        "fallbacks": list(comp_cfg.fallback_classes),
                    }
                )
        return rows

    def list_sessions(self) -> List[Dict[str, Any]]:
        """Return active sessions from the orchestrator's session manager."""
        if not self.is_running or self._orchestrator is None:
            return []
        mgr = getattr(self._orchestrator, "session_manager", None)
        if mgr is None or not hasattr(mgr, "list_active_sessions"):
            return []
        result: List[Dict[str, Any]] = []
        for ctx in mgr.list_active_sessions():
            raw_state = str(getattr(ctx, "state_enum", getattr(ctx, "status", "ACTIVE")))
            if raw_state.upper() == "TERMINATED":
                continue
            turn_count = getattr(ctx, "turn_count", None)
            if turn_count is None:
                turn_count = getattr(ctx, "last_turn_sequence_number", 0)
            result.append(
                {
                    "session_uuid": str(getattr(ctx, "session_uuid", "")),
                    "status": raw_state,
                    "turn_count": int(turn_count or 0),
                }
            )
        return result

    def create_session(self) -> Dict[str, Any]:
        """Open a new session on the background orchestrator and return its metadata."""
        async def _open() -> Tuple[str, str]:
            ctx = await self._orchestrator.open_session()
            return str(ctx.session_uuid), str(getattr(ctx, "status", "ACTIVE"))

        session_uuid, status = self._run_coro(_open(), timeout_sec=30.0)
        self.publish_event("SESSION_CREATED", {"session_uuid": session_uuid})
        return {"session_uuid": session_uuid, "status": status}

    def run_turn(self, session_uuid: str, prompt_text: str, timeout_sec: float = 120.0) -> Dict[str, Any]:
        """Execute a single agent turn synchronously against the background orchestrator."""
        cleaned_prompt = (prompt_text or "").strip()
        if not cleaned_prompt:
            raise ValueError("prompt_text must be non-empty")

        self.publish_event("TURN_STARTED", {"session_uuid": session_uuid, "prompt_chars": len(cleaned_prompt)})

        async def _turn() -> Any:
            return await self._orchestrator.run_turn(session_uuid, cleaned_prompt)

        outcome = self._run_coro(_turn(), timeout_sec=timeout_sec)
        payload = {
            "session_uuid": session_uuid,
            "outcome_enum": str(getattr(outcome, "outcome_enum", "")),
            "final_text": str(getattr(outcome, "final_text", "") or ""),
            "error_code": int(getattr(outcome, "error_code", 0) or 0),
        }
        self.publish_event("TURN_COMPLETED", payload)
        return payload

    def list_pending_confirmations(self) -> List[Dict[str, Any]]:
        """Return any pending confirmation prompts when a confirmation bridge is attached."""
        bridge = self._confirmation_bridge
        if bridge is None or not hasattr(bridge, "list_pending"):
            return []
        pending = []
        for item in bridge.list_pending():
            pending.append(asdict(item) if hasattr(item, "__dataclass_fields__") else dict(item))
        return pending

    def resolve_confirmation(self, request_id: str, approved: bool) -> bool:
        """Approve or deny a pending confirmation request by ID."""
        bridge = self._confirmation_bridge
        if bridge is None or not hasattr(bridge, "resolve"):
            return False
        resolved = bool(bridge.resolve(request_id, approved=approved))
        if resolved:
            self.publish_event("CONFIRMATION_RESOLVED", {"request_id": request_id, "approved": approved})
        return resolved

    def run_autonomous_goal(
        self,
        objective: str,
        *,
        session_uuid: Optional[str] = None,
        acceptance_criteria: Optional[List[str]] = None,
        check_commands: Optional[List[str]] = None,
        http_probes: Optional[List[Dict[str, Any]]] = None,
        workspace_root: Optional[Path] = None,
        max_iterations: int = 8,
        max_wall_time_sec: int = 600,
        stagnation_threshold: int = 3,
        turn_timeout_sec: float = 120.0,
    ) -> Dict[str, Any]:
        """Run Modern_Agent's 8-state continuous autonomous FSM loop against a GoalContract."""
        from agent_core.autonomous.lib_bejson_modern_agent_autonomous_fsm import (
            ContinuousAutonomousController,
        )
        from agent_core.autonomous.lib_bejson_modern_agent_autonomous_schemas import GoalContract

        if workspace_root is not None:
            eff_workspace = Path(workspace_root).resolve()
        else:
            ws_tag = (session_uuid or "").strip() or f"autonomous_{int(time.time())}"
            eff_workspace = (self._project_root / "data" / "sessions" / ws_tag / "workspace").resolve()
            eff_workspace.mkdir(parents=True, exist_ok=True)
        contract = GoalContract(
            objective_summary=(objective or "").strip(),
            acceptance_criteria=list(acceptance_criteria or []),
            max_iterations=max(1, int(max_iterations)),
            max_wall_time_sec=max(1, int(max_wall_time_sec)),
            target_repo_path=str(eff_workspace),
        )
        if not contract.objective_summary:
            raise ValueError("objective must be non-empty")

        controller = ContinuousAutonomousController(
            self,
            workspace_root=eff_workspace,
            state_dir=self._project_root / "data" / "autonomous",
            check_commands=list(check_commands or []),
            http_probes=list(http_probes or []),
            stagnation_threshold=stagnation_threshold,
            turn_timeout_sec=turn_timeout_sec,
        )
        return controller.run(contract, session_uuid=session_uuid)
