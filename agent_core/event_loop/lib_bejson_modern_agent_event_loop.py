# Domains: [global, python, bejson105, libraries_105]
"""
lib_bejson_modern_agent_event_loop.py | Multi-session asynchronous event loop orchestrator, tool-cycle coordinator, shielded cancellation, and signal shutdown | 10102 | 2026-11-17 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e335b13d-3a76-41e5-902e-a58586796eb9
"""
import asyncio
import contextlib
import json
import logging
import os
import signal
import uuid
from pathlib import Path
from typing import AsyncIterator, Callable, Sequence, Tuple, Any, Dict, List, Mapping, Optional

from agent_core.action.lib_bejson_modern_agent_gatekeeper import risk_rank
from agent_core.action.lib_bejson_modern_agent_domain_registry import parse_file_domain_header
from agent_core.action.lib_bejson_modern_agent_hook_runner import (
    HOOK_EVENT_ON_STOP,
    HOOK_EVENT_POST_TOOL_USE,
    HOOK_EVENT_PRE_COMPACT,
    HOOK_EVENT_PRE_TOOL_USE,
    BejsonHookRunner,
)
from agent_core.event_loop.lib_bejson_modern_agent_compactor import (
    DEFAULT_CONTEXT_TOKEN_BUDGET,
    CompactionReport,
    ContextCompactor,
)
from agent_core.session.lib_bejson_modern_agent_memory_store import ThreeTierMemoryStore
from agent_core.event_loop.lib_bejson_modern_agent_loop_detector import (
    TURN_EVENT_CANCELLED,
    TURN_EVENT_COMPLETED,
    TURN_EVENT_FAILED,
    TURN_EVENT_LOOP_DETECTED,
    TURN_EVENT_PROVIDER_RESPONSE,
    TURN_EVENT_STARTED,
    TURN_EVENT_TOOL_BATCH_STARTED,
    TURN_EVENT_TOOL_RESULT,
    LoopDetector,
    TurnStepEvent,
    partition_tool_calls_for_scheduling,
)
from agent_core.lib_bejson_modern_agent_errors import (
    E_AGENT_RECONCILE_FAILED, E_AGENT_SESSION_ISOLATION_BREACH, E_AGENT_SHUTDOWN_IN_PROGRESS,
    E_AGENT_TOOL_LOOP_DEPTH_EXCEEDED, E_AGENT_TURN_CANCELLED, E_AGENT_TURN_IN_PROGRESS, AgentError,
)
from agent_core.spi.lib_bejson_modern_agent_interfaces import (
    ACTOR_ROLE_MODEL, ACTOR_ROLE_TOOL, ACTOR_ROLE_USER,
    AGENT_STATE_ANALYZING_ACTION, AGENT_STATE_AWAITING_CONFIRMATION,
    AGENT_STATE_CANCELLING, AGENT_STATE_COMMITTING_TURN_TRANSACTION,
    AGENT_STATE_DISPATCHING_PROVIDER, AGENT_STATE_EXECUTING_SUBPROCESS,
    AGENT_STATE_IDLE, AGENT_STATE_OUTCOME_RECORDED,
    AGENT_STATE_RECORDING_INTENT, AGENT_STATE_RECOVERING_ERROR,
    AGENT_STATE_STREAMING_RESPONSE, AGENT_STATE_TERMINATED,
    AGENT_STATE_TERMINATING, AGENT_STATE_USER_PROMPT_INGESTED,
    AUDIT_PHASE_COMPLETED, ActionRequest, AuditCompletionRequest,
    AuditIntentRequest, GatekeeperInterface, OrchestratorInterface,
    ProviderMessage, ProviderRequest, ProviderTransportInterface,
    ReconcilerInterface, SessionManagerInterface, SessionStateContext,
    TURN_OUTCOME_CANCELLED, TURN_OUTCOME_COMPLETED, TURN_OUTCOME_FAILED,
    ToolExecutorInterface, TurnOutcome, TurnRequest,
)

VERSION = 10110
LOGGER = logging.getLogger("modern_agent.orchestrator")
AUDIT_PHASE_CANCELLED = "CANCELLED"


class MultiSessionOrchestrator(OrchestratorInterface):
    """Coordinates concurrent multi-session turn execution, tool loops, cancellation, and shutdown."""

    def __init__(self, session_manager: SessionManagerInterface,
                 reconciler: ReconcilerInterface,
                 provider_transport: ProviderTransportInterface,
                 gatekeeper: GatekeeperInterface,
                 tool_executor: ToolExecutorInterface,
                 data_root_path: Path,
                 system_instruction_text: str = "",
                 install_signal_handlers: bool = False,
                 context_token_budget: int = DEFAULT_CONTEXT_TOKEN_BUDGET,
                 compactor: Optional[ContextCompactor] = None,
                 hook_runner: Optional[BejsonHookRunner] = None,
                 loop_detector_enabled: bool = True,
                 concurrent_read_batching_enabled: bool = True,
                 three_tier_memory_enabled: bool = True,
                 tool_loop_bound_enforced: bool = True):
        self.session_manager = session_manager
        self.reconciler = reconciler
        self.provider_transport = provider_transport
        self.gatekeeper = gatekeeper
        self.tool_executor = tool_executor
        self.data_root_path = Path(data_root_path)
        self.system_instruction_text = system_instruction_text
        self.install_signal_handlers = install_signal_handlers
        self.tool_loop_bound_enforced = bool(tool_loop_bound_enforced)
        self.context_token_budget = max(1, int(context_token_budget))
        self.compactor = compactor if compactor is not None else ContextCompactor()
        self.hook_runner = hook_runner if hook_runner is not None else BejsonHookRunner.from_file_or_empty()
        self.loop_detector_enabled = bool(loop_detector_enabled)
        self.concurrent_read_batching_enabled = bool(concurrent_read_batching_enabled)
        self.three_tier_memory_enabled = bool(three_tier_memory_enabled)
        self.memory_store = ThreeTierMemoryStore(self.data_root_path)

        self._active_turn_tasks: Dict[str, asyncio.Task] = {}
        self._last_compaction_reports: Dict[str, CompactionReport] = {}
        self._session_messages: Dict[str, List[ProviderMessage]] = {}
        self._session_domains: Dict[str, frozenset[str]] = {}
        self._session_workspaces: Dict[str, Path] = {}
        self._registered_signals: List[int] = []
        self._signal_loop: Optional[asyncio.AbstractEventLoop] = None
        self._shutdown_task: Optional[asyncio.Task] = None
        self._shutting_down = False
        self._started = False

    def _on_signal_shutdown(self) -> None:
        if self._shutting_down or (self._shutdown_task is not None and not self._shutdown_task.done()):
            return
        try:
            loop = asyncio.get_running_loop()
            self._shutdown_task = loop.create_task(self.shutdown())
            self._shutdown_task.add_done_callback(self._log_shutdown_task_result)
        except RuntimeError:
            LOGGER.debug("signal shutdown ignored: event loop not running")

    @staticmethod
    def _log_shutdown_task_result(task: asyncio.Task) -> None:
        if task.cancelled():
            return
        exc = task.exception()
        if exc is not None:
            LOGGER.warning("signal shutdown task failed: %s", exc, exc_info=exc)

    def _register_signal_handlers(self) -> None:
        if not self.install_signal_handlers:
            return
        try:
            loop = asyncio.get_running_loop()
            self._signal_loop = loop
            for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
                with contextlib.suppress(NotImplementedError, RuntimeError, ValueError):
                    loop.add_signal_handler(sig, self._on_signal_shutdown)
                    if sig not in self._registered_signals:
                        self._registered_signals.append(sig)
        except RuntimeError:
            pass

    def _unregister_signal_handlers(self) -> None:
        loop = self._signal_loop
        if loop is not None and not loop.is_closed():
            for sig in list(self._registered_signals):
                with contextlib.suppress(NotImplementedError, RuntimeError, ValueError):
                    loop.remove_signal_handler(sig)
        self._registered_signals.clear()
        self._signal_loop = None

    def release_session(self, session_uuid: str) -> None:
        """Evict cached in-memory state for a terminated or closed session."""
        self._session_messages.pop(session_uuid, None)
        self._session_workspaces.pop(session_uuid, None)
        self._session_domains.pop(session_uuid, None)
        self._active_turn_tasks.pop(session_uuid, None)
        self._last_compaction_reports.pop(session_uuid, None)
        if hasattr(self.session_manager, "release_session"):
            with contextlib.suppress(Exception):
                self.session_manager.release_session(session_uuid)

    def last_compaction_report(self, session_uuid: str) -> Optional[CompactionReport]:
        """Return the most recent CompactionReport applied to session_uuid, if any."""
        return self._last_compaction_reports.get(session_uuid)

    async def start(self) -> dict:
        self._register_signal_handlers()
        report = await self.reconciler.reconcile_startup()
        self._started = True
        return report

    def workspace_for_session(self, session_uuid: str) -> Path:
        if session_uuid in self._session_workspaces:
            return self._session_workspaces[session_uuid]
        ctx = self.session_manager.get_session(session_uuid)
        workspace = Path(ctx.working_directory_path).resolve()
        self._session_workspaces[session_uuid] = workspace
        return workspace

    def _session_exists_on_disk(self, session_uuid: str) -> bool:
        try:
            self.session_manager.get_session(session_uuid)
            return True
        except Exception as _exc:
            LOGGER.debug("suppressed error in %s:%d: %s", __name__, 166, _exc)
            return False

    def _hydrate_messages_from_turns(self, session_uuid: str) -> List[ProviderMessage]:
        try:
            return list(self.session_manager.hydrate_messages(session_uuid))
        except NotImplementedError:
            pass
        shard_store = getattr(self.session_manager, "shard_store", None)
        if shard_store is None:
            return []
        try:
            shards = shard_store.load_shards(session_uuid, "TURNS")
        except Exception as exc:
            LOGGER.warning("failed to load TURNS shards for session %s: %s", session_uuid, exc)
            return []
        hydrated: List[ProviderMessage] = []
        blob_store = getattr(self.session_manager, "blob_store", None) or getattr(shard_store, "blob_store", None)
        for doc in shards:
            from agent_core.primitives.lib_bejson_modern_agent_core_bootstrap import core_get_field_map
            fields = core_get_field_map(doc)
            r_i = fields.get("turn_actor_role_enum")
            t_i = fields.get("turn_payload_content_text")
            b_i = fields.get("turn_payload_blob_sha256")
            for row in doc.get("Values", []):
                role = str(row[r_i]) if r_i is not None and r_i < len(row) else ACTOR_ROLE_USER
                text = str(row[t_i]) if t_i is not None and t_i < len(row) else ""
                blob_sha = str(row[b_i]) if b_i is not None and b_i < len(row) and row[b_i] else ""
                if blob_sha and blob_store is not None and (not text or len(text) < 200):
                    try:
                        raw_blob = blob_store.read_blob(blob_sha)
                        if isinstance(raw_blob, bytes):
                            text = raw_blob.decode("utf-8", errors="replace")
                        elif isinstance(raw_blob, str) and raw_blob:
                            text = raw_blob
                    except Exception as exc:
                        LOGGER.warning("blob hydration failed for %s: %s", blob_sha, exc)
                hydrated.append(ProviderMessage(actor_role_enum=role, content_text=text))
        return hydrated

    async def resume_session(self, session_uuid: str) -> SessionStateContext:
        if self._shutting_down:
            raise AgentError("orchestrator is shutting down", E_AGENT_SHUTDOWN_IN_PROGRESS)
        ctx = self.session_manager.get_session(session_uuid)
        self._session_workspaces[session_uuid] = self.workspace_for_session(session_uuid)
        self._session_messages[session_uuid] = self._hydrate_messages_from_turns(session_uuid)
        return ctx

    async def open_session(self, session_uuid: Optional[str] = None,
                           environment: Optional[Mapping[str, str]] = None) -> SessionStateContext:
        if self._shutting_down:
            raise AgentError("orchestrator is shutting down", E_AGENT_SHUTDOWN_IN_PROGRESS)
        if session_uuid and self._session_exists_on_disk(session_uuid):
            raise AgentError(
                f"session {session_uuid} exists; use resume_session",
                E_AGENT_SESSION_ISOLATION_BREACH,
            )
        actual_uuid = session_uuid or str(uuid.uuid4())
        workspace_path = (self.data_root_path / "sessions" / actual_uuid / "workspace").resolve()
        workspace_path.mkdir(parents=True, exist_ok=True)
        base_env = {"PATH": os.environ.get("PATH", ""), "HOME": str(workspace_path)}
        if environment:
            base_env.update({str(k): str(v) for k, v in environment.items()})
        ctx = await self.session_manager.create_session(
            working_directory_path=workspace_path,
            environment=base_env,
            session_uuid=actual_uuid,
        )
        self._session_workspaces[actual_uuid] = workspace_path
        self._session_messages.setdefault(actual_uuid, [])
        return ctx

    async def cancel_turn(self, session_uuid: str) -> bool:
        task = self._active_turn_tasks.get(session_uuid)
        if task is None or task.done():
            return False
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await task
        return True

    async def run_turn(self, session_uuid: str, prompt_text: str,
                       capability_token: str = "") -> TurnOutcome:
        if self._shutting_down:
            raise AgentError("orchestrator is shutting down", E_AGENT_SHUTDOWN_IN_PROGRESS)
        existing_task = self._active_turn_tasks.get(session_uuid)
        if existing_task is not None and not existing_task.done():
            raise AgentError(f"session {session_uuid} already has a turn in progress", E_AGENT_TURN_IN_PROGRESS)

        turn_task = asyncio.create_task(
            self._execute_turn_lifecycle(session_uuid, prompt_text, capability_token)
        )
        self._active_turn_tasks[session_uuid] = turn_task
        try:
            return await turn_task
        finally:
            if self._active_turn_tasks.get(session_uuid) is turn_task:
                self._active_turn_tasks.pop(session_uuid, None)

    async def run_turn_stream(
        self,
        session_uuid: str,
        prompt_text: str,
        capability_token: str = "",
        *,
        loop_detector: Optional[LoopDetector] = None,
    ) -> AsyncIterator[TurnStepEvent]:
        """Execute a turn as an async generator yielding typed TurnStepEvent records."""
        if self._shutting_down:
            raise AgentError("orchestrator is shutting down", E_AGENT_SHUTDOWN_IN_PROGRESS)
        existing_task = self._active_turn_tasks.get(session_uuid)
        if existing_task is not None and not existing_task.done():
            raise AgentError(f"session {session_uuid} already has a turn in progress", E_AGENT_TURN_IN_PROGRESS)

        queue: asyncio.Queue[Optional[TurnStepEvent]] = asyncio.Queue()

        async def _runner() -> TurnOutcome:
            try:
                return await self._execute_turn_lifecycle(
                    session_uuid,
                    prompt_text,
                    capability_token,
                    event_sink=queue.put_nowait,
                    loop_detector=loop_detector,
                )
            finally:
                queue.put_nowait(None)

        turn_task = asyncio.create_task(_runner())
        self._active_turn_tasks[session_uuid] = turn_task
        try:
            while True:
                item = await queue.get()
                if item is None:
                    break
                yield item
            await turn_task
        finally:
            if not turn_task.done():
                turn_task.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await turn_task
            if self._active_turn_tasks.get(session_uuid) is turn_task:
                self._active_turn_tasks.pop(session_uuid, None)

    async def _safe_recover_to_idle(self, session_uuid: str, via_state: str) -> None:
        try:
            ctx = self.session_manager.get_session(session_uuid)
            if ctx.state_enum == AGENT_STATE_IDLE:
                return
            if ctx.state_enum != via_state:
                await self.session_manager.transition_state(session_uuid, via_state)
            await self.session_manager.transition_state(session_uuid, AGENT_STATE_IDLE)
        except Exception as exc:
            LOGGER.warning("session %s state recovery fallback: %s", session_uuid, exc)

    def _session_domains_path(self, session_uuid: str) -> Path:
        return self.data_root_path / "sessions" / session_uuid / "session_domains.json"

    def get_session_domains(self, session_uuid: str) -> frozenset[str]:
        if session_uuid not in self._session_domains:
            p = self._session_domains_path(session_uuid)
            if p.is_file():
                try:
                    raw = json.loads(p.read_text(encoding="utf-8"))
                    if isinstance(raw, list) and raw:
                        self._session_domains[session_uuid] = frozenset(str(x) for x in raw)
                except Exception as exc:
                    LOGGER.debug("failed loading session domains for %s: %s", session_uuid, exc)
        return self._session_domains.get(session_uuid, frozenset({"global"}))

    def set_session_domains(self, session_uuid: str, domains: Sequence[str]) -> Tuple[frozenset[str], Tuple[str, ...]]:
        res = self.hook_runner.domain_registry.resolve_domains(domains, include_global=True, check_conflicts=True)
        self._session_domains[session_uuid] = res.canonical_domains
        try:
            from agent_core.primitives.lib_bejson_modern_agent_atomic_writer import atomic_replace_file_content
            p = self._session_domains_path(session_uuid)
            p.parent.mkdir(parents=True, exist_ok=True)
            atomic_replace_file_content(p, (json.dumps(sorted(res.canonical_domains)) + "\n").encode("utf-8"))
        except Exception as exc:
            LOGGER.debug("failed persisting session domains for %s: %s", session_uuid, exc)
        return res.canonical_domains, res.alias_warnings

    def _effective_domains_for_tool(self, session_uuid: str, workspace_root: Path, tool_name: str, target_path_str: str) -> frozenset[str]:
        active = set(self.get_session_domains(session_uuid))
        if tool_name != "bash" and target_path_str:
            candidate = Path(target_path_str)
            full_path = candidate if candidate.is_absolute() else (workspace_root / candidate)
            hdr_tags = parse_file_domain_header(full_path)
            if hdr_tags:
                try:
                    resolved = self.hook_runner.domain_registry.resolve_domains(
                        hdr_tags, include_global=True, check_conflicts=True
                    )
                    active |= resolved.canonical_domains
                except AgentError:
                    pass
        return frozenset(active)

    def get_session_messages(self, session_uuid: str) -> List[ProviderMessage]:
        """Return the live in-memory message history for a session, hydrating from persisted turns if needed."""
        if session_uuid in self._session_messages:
            return self._session_messages[session_uuid]
        msgs = list(self._hydrate_messages_from_turns(session_uuid))
        self._session_messages[session_uuid] = msgs
        return msgs

    async def _apply_pre_call_compaction(
        self, session_uuid: str, workspace_root: Path, messages: List[ProviderMessage]
    ) -> None:
        if self.hook_runner.matching_hooks(HOOK_EVENT_PRE_COMPACT):
            await self.hook_runner.run_event(
                HOOK_EVENT_PRE_COMPACT,
                workspace_root=workspace_root,
                env_extras={"MODERN_AGENT_SESSION_UUID": session_uuid},
                active_domains=self.get_session_domains(session_uuid),
            )
        compacted_messages, compaction_report = await asyncio.to_thread(
            self.compactor.compact_messages,
            messages,
            token_budget=self.context_token_budget,
            blob_dir=self.data_root_path / "blobs",
            system_instruction_text=self.system_instruction_text,
        )
        if compaction_report.stages_applied:
            messages[:] = compacted_messages
            self._last_compaction_reports[session_uuid] = compaction_report
            LOGGER.info(
                "session %s pre-call compaction stages=%s tokens=%d->%d blobs=%d",
                session_uuid,
                ",".join(compaction_report.stages_applied),
                compaction_report.before_tokens,
                compaction_report.after_tokens,
                compaction_report.blobs_spilled,
            )

    async def _commit_final_model_response(
        self,
        session_uuid: str,
        workspace_root: Path,
        messages: List[ProviderMessage],
        response: Any,
        tool_iterations: int,
    ) -> TurnOutcome:
        if self.hook_runner.matching_hooks(HOOK_EVENT_ON_STOP):
            stop_hooks = await self.hook_runner.run_event(
                HOOK_EVENT_ON_STOP,
                workspace_root=workspace_root,
                env_extras={"MODERN_AGENT_SESSION_UUID": session_uuid},
                active_domains=self.get_session_domains(session_uuid),
            )
            if getattr(stop_hooks, "blocked", False):
                from agent_core.lib_bejson_modern_agent_errors import E_AGENT_GATEKEEPER_DENIED
                reason = getattr(stop_hooks, "block_reason", "") or "OnStop hook blocked final response"
                await self._safe_recover_to_idle(session_uuid, AGENT_STATE_RECOVERING_ERROR)
                return TurnOutcome(
                    session_uuid=session_uuid,
                    outcome_enum=TURN_OUTCOME_FAILED,
                    final_text="",
                    tool_iterations=tool_iterations,
                    error_code=E_AGENT_GATEKEEPER_DENIED,
                    error_text=reason,
                )
        await self.session_manager.transition_state(
            session_uuid, AGENT_STATE_COMMITTING_TURN_TRANSACTION
        )
        await self.session_manager.commit_turn(
            session_uuid,
            TurnRequest(
                payload_content_text=response.narrative_text,
                actor_role_enum=ACTOR_ROLE_MODEL,
                token_count_metric=response.token_count_metric,
            ),
        )
        messages.append(ProviderMessage(
            actor_role_enum=ACTOR_ROLE_MODEL,
            content_text=response.narrative_text,
        ))
        await self.session_manager.transition_state(session_uuid, AGENT_STATE_IDLE)
        return TurnOutcome(
            session_uuid=session_uuid,
            outcome_enum=TURN_OUTCOME_COMPLETED,
            final_text=response.narrative_text,
            tool_iterations=tool_iterations,
        )

    async def _execute_single_tool_call(
        self,
        session_uuid: str,
        tool_call: Any,
        workspace_root: Path,
        capability_token: str,
        require_confirm_from: str,
        messages: List[ProviderMessage],
        open_intent_ref: List[str],
    ) -> dict:
        current_ctx = self.session_manager.get_session(session_uuid)
        action_request = ActionRequest(
            session_uuid=session_uuid,
            turn_uuid=current_ctx.head_turn_uuid,
            tool_call=tool_call,
            workspace_root_path=workspace_root,
            working_directory_path=current_ctx.working_directory_path,
            capability_token=capability_token,
        )
        assessment = self.gatekeeper.assess(action_request)
        if not assessment.denied and risk_rank(assessment.risk_level_enum) >= risk_rank(require_confirm_from):
            await self.session_manager.transition_state(
                session_uuid, AGENT_STATE_AWAITING_CONFIRMATION
            )
        decision = await self.gatekeeper.authorize(action_request, assessment)

        await self.session_manager.transition_state(session_uuid, AGENT_STATE_RECORDING_INTENT)
        open_intent_ref[0] = await self.session_manager.record_intent(
            session_uuid,
            AuditIntentRequest(
                turn_uuid=current_ctx.head_turn_uuid,
                tool_name=tool_call.tool_name,
                surface_enum=assessment.surface_enum,
                sanitized_arguments_json=decision.sanitized_arguments_json,
                risk_level_enum=assessment.risk_level_enum,
                confirmation_status_enum=decision.confirmation_status_enum,
                side_effect_class_enum=assessment.side_effect_class_enum,
            ),
        )

        hook_env = {
            "MODERN_AGENT_SESSION_UUID": session_uuid,
            "MODERN_AGENT_TARGET_PATH": str(tool_call.arguments.get("path", "")),
        }
        effective_domains = await asyncio.to_thread(self._effective_domains_for_tool, 
            session_uuid, workspace_root, tool_call.tool_name, hook_env["MODERN_AGENT_TARGET_PATH"]
        )
        pre_hooks = await self.hook_runner.run_event(
            HOOK_EVENT_PRE_TOOL_USE,
            workspace_root=workspace_root,
            tool_name=tool_call.tool_name,
            env_extras=hook_env,
            active_domains=effective_domains,
        )
        if pre_hooks.blocked:
            await self._close_dangling_intent(session_uuid, open_intent_ref[0], AUDIT_PHASE_COMPLETED)
            open_intent_ref[0] = ""
            blocked_text = pre_hooks.block_reason or f"PreToolUse hook blocked {tool_call.tool_name}"
            await self.session_manager.transition_state(session_uuid, AGENT_STATE_OUTCOME_RECORDED)
            messages.append(ProviderMessage(
                actor_role_enum=ACTOR_ROLE_TOOL,
                content_text=blocked_text,
                tool_result_call_identifier=tool_call.call_identifier,
                tool_result_tool_name=tool_call.tool_name,
            ))
            return {
                "call_id": tool_call.call_identifier,
                "tool": tool_call.tool_name,
                "exit_code": 1,
                "output": blocked_text,
            }

        await self.session_manager.transition_state(session_uuid, AGENT_STATE_EXECUTING_SUBPROCESS)
        exec_result = await self.tool_executor.execute(
            action_request, decision, current_ctx.environment_variable_map
        )
        post_hooks = await self.hook_runner.run_event(
            HOOK_EVENT_POST_TOOL_USE,
            workspace_root=workspace_root,
            tool_name=tool_call.tool_name,
            env_extras=hook_env,
            active_domains=effective_domains,
        )
        effective_output_text = exec_result.output_text
        if post_hooks.feedback_lines:
            feedback_block = "\n".join(post_hooks.feedback_lines)
            effective_output_text = (
                f"{effective_output_text}\n\n{feedback_block}"
                if effective_output_text
                else feedback_block
            )

        await asyncio.shield(self.session_manager.record_completion(
            session_uuid,
            AuditCompletionRequest(
                intent_uuid=open_intent_ref[0],
                exit_code=exec_result.exit_code,
                duration_ms=exec_result.duration_ms,
                phase_enum=AUDIT_PHASE_COMPLETED,
            ),
        ))
        open_intent_ref[0] = ""

        if exec_result.new_working_directory_path is not None or exec_result.new_environment is not None:
            latest_ctx = self.session_manager.get_session(session_uuid)
            updates: Dict[str, Any] = {}
            if exec_result.new_working_directory_path is not None:
                updates["working_directory_path"] = exec_result.new_working_directory_path
            if exec_result.new_environment is not None:
                updates["environment_variable_map"] = exec_result.new_environment
            await self.session_manager.swap_context(latest_ctx, latest_ctx.with_updates(**updates))

        await self.session_manager.transition_state(session_uuid, AGENT_STATE_OUTCOME_RECORDED)
        messages.append(ProviderMessage(
            actor_role_enum=ACTOR_ROLE_TOOL,
            content_text=effective_output_text,
            tool_result_call_identifier=tool_call.call_identifier,
            tool_result_tool_name=tool_call.tool_name,
        ))
        return {
            "call_id": tool_call.call_identifier,
            "tool": tool_call.tool_name,
            "exit_code": exec_result.exit_code,
            "output": effective_output_text,
        }

    async def _execute_concurrent_read_batch(
        self,
        session_uuid: str,
        batch_items: Sequence[Tuple[Any, ActionRequest, Any]],
        workspace_root: Path,
        messages: List[ProviderMessage],
        open_intent_ref: List[str],
    ) -> List[dict]:
        """Execute a contiguous batch of read-only tool calls concurrently via asyncio.gather()."""
        current_ctx = self.session_manager.get_session(session_uuid)
        prepared: List[Tuple[Any, ActionRequest, Any, str, Dict[str, str], frozenset[str]]] = []

        await self.session_manager.transition_state(session_uuid, AGENT_STATE_RECORDING_INTENT)
        recorded_intents: List[str] = []
        try:
            for tool_call, action_request, assessment in batch_items:
                decision = await self.gatekeeper.authorize(action_request, assessment)
                intent_uuid = await self.session_manager.record_intent(
                    session_uuid,
                    AuditIntentRequest(
                        turn_uuid=current_ctx.head_turn_uuid,
                        tool_name=tool_call.tool_name,
                        surface_enum=assessment.surface_enum,
                        sanitized_arguments_json=decision.sanitized_arguments_json,
                        risk_level_enum=assessment.risk_level_enum,
                        confirmation_status_enum=decision.confirmation_status_enum,
                        side_effect_class_enum=assessment.side_effect_class_enum,
                    ),
                )
                recorded_intents.append(intent_uuid)
                open_intent_ref[0] = intent_uuid
                hook_env = {
                    "MODERN_AGENT_SESSION_UUID": session_uuid,
                    "MODERN_AGENT_TARGET_PATH": str(tool_call.arguments.get("path", "")),
                }
                effective_domains = await asyncio.to_thread(self._effective_domains_for_tool, 
                    session_uuid, workspace_root, tool_call.tool_name, hook_env["MODERN_AGENT_TARGET_PATH"]
                )
                prepared.append((tool_call, action_request, decision, intent_uuid, hook_env, effective_domains))

            await self.session_manager.transition_state(session_uuid, AGENT_STATE_EXECUTING_SUBPROCESS)
            env_map = current_ctx.environment_variable_map

            async def _run_one(item: Tuple[Any, ActionRequest, Any, str, Dict[str, str], frozenset[str]]) -> Tuple[str, int, int, str, Any]:
                tool_call, action_request, decision, intent_uuid, hook_env, effective_domains = item
                pre_hooks = await self.hook_runner.run_event(
                    HOOK_EVENT_PRE_TOOL_USE,
                    workspace_root=workspace_root,
                    tool_name=tool_call.tool_name,
                    env_extras=hook_env,
                    active_domains=effective_domains,
                )
                if pre_hooks.blocked:
                    blocked_text = pre_hooks.block_reason or f"PreToolUse hook blocked {tool_call.tool_name}"
                    return intent_uuid, 1, 0, blocked_text, tool_call

                exec_result = await self.tool_executor.execute(action_request, decision, env_map)
                post_hooks = await self.hook_runner.run_event(
                    HOOK_EVENT_POST_TOOL_USE,
                    workspace_root=workspace_root,
                    tool_name=tool_call.tool_name,
                    env_extras=hook_env,
                    active_domains=effective_domains,
                )
                effective_output_text = exec_result.output_text
                if post_hooks.feedback_lines:
                    feedback_block = "\n".join(post_hooks.feedback_lines)
                    effective_output_text = (
                        f"{effective_output_text}\n\n{feedback_block}"
                        if effective_output_text
                        else feedback_block
                    )
                return intent_uuid, exec_result.exit_code, exec_result.duration_ms, effective_output_text, tool_call

            raw_results = await asyncio.gather(*(_run_one(item) for item in prepared))
        except BaseException:
            for iu in recorded_intents:
                await self._close_dangling_intent(session_uuid, iu, AUDIT_PHASE_COMPLETED)
            open_intent_ref[0] = ""
            raise

        summaries: List[dict] = []
        for intent_uuid, exit_code, duration_ms, effective_output_text, tool_call in raw_results:
            await asyncio.shield(self.session_manager.record_completion(
                session_uuid,
                AuditCompletionRequest(
                    intent_uuid=intent_uuid,
                    exit_code=exit_code,
                    duration_ms=duration_ms,
                    phase_enum=AUDIT_PHASE_COMPLETED,
                ),
            ))
            messages.append(ProviderMessage(
                actor_role_enum=ACTOR_ROLE_TOOL,
                content_text=effective_output_text,
                tool_result_call_identifier=tool_call.call_identifier,
                tool_result_tool_name=tool_call.tool_name,
            ))
            summaries.append({
                "call_id": tool_call.call_identifier,
                "tool": tool_call.tool_name,
                "exit_code": exit_code,
                "output": effective_output_text,
            })

        open_intent_ref[0] = ""
        await self.session_manager.transition_state(session_uuid, AGENT_STATE_OUTCOME_RECORDED)
        return summaries

    async def _close_dangling_intent(self, session_uuid: str, open_intent_uuid: str, phase_enum: str) -> None:
        if not open_intent_uuid:
            return
        with contextlib.suppress(Exception):
            await asyncio.shield(self.session_manager.record_completion(
                session_uuid,
                AuditCompletionRequest(
                    intent_uuid=open_intent_uuid,
                    exit_code=-1,
                    duration_ms=0,
                    phase_enum=phase_enum,
                ),
            ))

    async def _dispatch_tool_calls_with_batching(
        self,
        session_uuid: str,
        response: Any,
        workspace_root: Path,
        capability_token: str,
        require_confirm_from: str,
        messages: List[ProviderMessage],
        open_intent_ref: List[str],
        detector: LoopDetector,
        tool_iterations: int,
        emit_fn: Callable[..., None],
    ) -> List[dict]:
        if self.loop_detector_enabled:
            for tool_call in response.tool_calls:
                verdict = detector.record_call(tool_call.tool_name, tool_call.arguments)
                if verdict.loop_detected:
                    emit_fn(TURN_EVENT_LOOP_DETECTED, iteration=tool_iterations, payload={
                        "pattern": verdict.pattern, "signature": verdict.signature,
                        "repeat_count": verdict.repeat_count, "diagnostic": verdict.diagnostic,
                    })
                    raise AgentError(verdict.diagnostic, E_AGENT_TOOL_LOOP_DEPTH_EXCEEDED)

        messages.append(ProviderMessage(
            actor_role_enum=ACTOR_ROLE_MODEL,
            content_text=response.narrative_text,
            tool_calls=response.tool_calls,
            wire_passthrough_parts=response.wire_passthrough_parts,
        ))
        current_ctx = self.session_manager.get_session(session_uuid)
        assessed_calls = []
        for tool_call in response.tool_calls:
            action_req = ActionRequest(
                session_uuid=session_uuid, turn_uuid=current_ctx.head_turn_uuid,
                tool_call=tool_call, workspace_root_path=workspace_root,
                working_directory_path=current_ctx.working_directory_path,
                capability_token=capability_token,
            )
            assessed_calls.append((tool_call, action_req, self.gatekeeper.assess(action_req)))

        batches = partition_tool_calls_for_scheduling(assessed_calls, require_confirm_from)
        tool_outputs_summary: List[dict] = []
        for batch_idx, (is_concurrent_ro, batch_items) in enumerate(batches):
            use_concurrent = bool(self.concurrent_read_batching_enabled and is_concurrent_ro and len(batch_items) > 1)
            emit_fn(TURN_EVENT_TOOL_BATCH_STARTED, iteration=tool_iterations, payload={
                "concurrent": use_concurrent,
                "tools": [tc.tool_name for tc, _, _ in batch_items],
            })
            if use_concurrent:
                batch_summaries = await self._execute_concurrent_read_batch(
                    session_uuid, batch_items, workspace_root, messages, open_intent_ref,
                )
            else:
                batch_summaries = []
                for sub_idx, (tool_call, _, _) in enumerate(batch_items):
                    summary = await self._execute_single_tool_call(
                        session_uuid, tool_call, workspace_root, capability_token,
                        require_confirm_from, messages, open_intent_ref,
                    )
                    batch_summaries.append(summary)
                    if sub_idx + 1 < len(batch_items):
                        await self.session_manager.transition_state(session_uuid, AGENT_STATE_ANALYZING_ACTION)

            for summary in batch_summaries:
                tool_outputs_summary.append(summary)
                emit_fn(TURN_EVENT_TOOL_RESULT, iteration=tool_iterations, payload={
                    "call_id": summary.get("call_id", ""), "tool": summary.get("tool", ""),
                    "exit_code": summary.get("exit_code", 0),
                })
                if self.loop_detector_enabled:
                    err_verdict = detector.record_error(
                        str(summary.get("tool", "")), int(summary.get("exit_code", 0)), str(summary.get("output", "")),
                    )
                    if err_verdict.loop_detected:
                        emit_fn(TURN_EVENT_LOOP_DETECTED, iteration=tool_iterations, payload={
                            "pattern": err_verdict.pattern, "signature": err_verdict.signature,
                            "repeat_count": err_verdict.repeat_count, "diagnostic": err_verdict.diagnostic,
                        })
                        raise AgentError(err_verdict.diagnostic, E_AGENT_TOOL_LOOP_DEPTH_EXCEEDED)

            if batch_idx + 1 < len(batches):
                await self.session_manager.transition_state(session_uuid, AGENT_STATE_ANALYZING_ACTION)
        return tool_outputs_summary

    def _effective_system_instruction(self) -> str:
        base = self.system_instruction_text or ""
        if not self.three_tier_memory_enabled:
            return base
        preamble = self.memory_store.build_system_preamble()
        if not preamble:
            return base
        return f"{base}\n\n{preamble}" if base else preamble

    @staticmethod
    def _make_emitter(
        session_uuid: str, event_sink: Optional[Callable[[TurnStepEvent], None]]
    ) -> Callable[..., None]:
        def _emit(event_type: str, iteration: int = 0, payload: Optional[Dict[str, Any]] = None, outcome: Optional[TurnOutcome] = None) -> None:
            if event_sink is not None:
                event_sink(TurnStepEvent(event_type, session_uuid, iteration, payload or {}, outcome))
        return _emit

    async def _execute_turn_lifecycle(
        self, session_uuid: str, prompt_text: str, capability_token: str,
        *, event_sink: Optional[Callable[[TurnStepEvent], None]] = None,
        loop_detector: Optional[LoopDetector] = None,
    ) -> TurnOutcome:
        _emit = self._make_emitter(session_uuid, event_sink)

        tool_iterations = 0
        open_intent_ref = [""]
        detector = loop_detector if loop_detector is not None else LoopDetector()
        workspace_root = self.workspace_for_session(session_uuid)
        messages = self._session_messages.setdefault(session_uuid, [])
        require_confirm_from = getattr(self.gatekeeper, "require_confirmation_from", "HIGH")

        try:
            _emit(TURN_EVENT_STARTED, iteration=0, payload={"prompt_length": len(prompt_text)})
            await self.session_manager.transition_state(session_uuid, AGENT_STATE_USER_PROMPT_INGESTED)
            await self.session_manager.commit_turn(
                session_uuid,
                TurnRequest(payload_content_text=prompt_text, actor_role_enum=ACTOR_ROLE_USER),
            )
            messages.append(ProviderMessage(actor_role_enum=ACTOR_ROLE_USER, content_text=prompt_text))
            await self.session_manager.transition_state(session_uuid, AGENT_STATE_DISPATCHING_PROVIDER)

            while True:
                await self._apply_pre_call_compaction(session_uuid, workspace_root, messages)
                provider_request = ProviderRequest(
                    session_uuid=session_uuid,
                    messages=tuple(messages),
                    tool_declarations=self.tool_executor.tool_declarations(),
                    system_instruction_text=self._effective_system_instruction(),
                )
                await self.session_manager.transition_state(session_uuid, AGENT_STATE_STREAMING_RESPONSE)
                response = await self.provider_transport.complete(provider_request)
                await self.session_manager.transition_state(session_uuid, AGENT_STATE_ANALYZING_ACTION)
                _emit(TURN_EVENT_PROVIDER_RESPONSE, tool_iterations, {
                    "tool_call_count": len(response.tool_calls), "narrative_length": len(response.narrative_text or ""),
                })

                if not response.tool_calls:
                    outcome = await self._commit_final_model_response(
                        session_uuid, workspace_root, messages, response, tool_iterations
                    )
                    _emit(TURN_EVENT_COMPLETED, iteration=tool_iterations, outcome=outcome)
                    return outcome

                try:
                    tool_outputs_summary = await self._dispatch_tool_calls_with_batching(
                        session_uuid, response, workspace_root, capability_token,
                        require_confirm_from, messages, open_intent_ref,
                        detector, tool_iterations, _emit,
                    )
                except (asyncio.CancelledError, AgentError) as _tool_abort_exc:
                    answered_ids = {
                        m.tool_result_call_identifier
                        for m in messages
                        if getattr(m, "actor_role_enum", "") == ACTOR_ROLE_TOOL and getattr(m, "tool_result_call_identifier", "")
                    }
                    for tc in response.tool_calls:
                        cid = getattr(tc, "call_identifier", "")
                        if cid and cid not in answered_ids:
                            messages.append(ProviderMessage(
                                actor_role_enum=ACTOR_ROLE_TOOL,
                                content_text=f"tool call aborted: {type(_tool_abort_exc).__name__}: {_tool_abort_exc}",
                                tool_result_call_identifier=cid,
                                tool_result_tool_name=getattr(tc, "tool_name", ""),
                            ))
                    raise

                await self.session_manager.transition_state(
                    session_uuid, AGENT_STATE_COMMITTING_TURN_TRANSACTION
                )
                await self.session_manager.commit_turn(
                    session_uuid,
                    TurnRequest(
                        payload_content_text=json.dumps(tool_outputs_summary),
                        actor_role_enum=ACTOR_ROLE_TOOL,
                        token_count_metric=response.token_count_metric,
                    ),
                )
                tool_iterations += 1
                await self.session_manager.transition_state(session_uuid, AGENT_STATE_DISPATCHING_PROVIDER)

        except asyncio.CancelledError:
            await self._close_dangling_intent(session_uuid, open_intent_ref[0], AUDIT_PHASE_CANCELLED)
            await asyncio.shield(self._safe_recover_to_idle(session_uuid, AGENT_STATE_CANCELLING))
            outcome = TurnOutcome(session_uuid, TURN_OUTCOME_CANCELLED, tool_iterations=tool_iterations, error_code=E_AGENT_TURN_CANCELLED, error_text="turn cancelled")
            _emit(TURN_EVENT_CANCELLED, tool_iterations, outcome=outcome)
            return outcome
        except AgentError as agent_err:
            await self._close_dangling_intent(session_uuid, open_intent_ref[0], AUDIT_PHASE_COMPLETED)
            await self._safe_recover_to_idle(session_uuid, AGENT_STATE_RECOVERING_ERROR)
            outcome = TurnOutcome(session_uuid, TURN_OUTCOME_FAILED, tool_iterations=tool_iterations, error_code=agent_err.code, error_text=str(agent_err))
            _emit(TURN_EVENT_FAILED, tool_iterations, outcome=outcome)
            return outcome
        except Exception as unexpected_err:
            LOGGER.exception("session %s unexpected turn failure (tool_iterations=%d): %s", session_uuid, tool_iterations, unexpected_err)
            await self._close_dangling_intent(session_uuid, open_intent_ref[0], AUDIT_PHASE_COMPLETED)
            await self._safe_recover_to_idle(session_uuid, AGENT_STATE_RECOVERING_ERROR)
            outcome = TurnOutcome(session_uuid, TURN_OUTCOME_FAILED, tool_iterations=tool_iterations, error_code=E_AGENT_RECONCILE_FAILED, error_text=str(unexpected_err))
            _emit(TURN_EVENT_FAILED, tool_iterations, outcome=outcome)
            return outcome

    async def shutdown(self) -> None:
        self._shutting_down = True
        self._unregister_signal_handlers()
        running_session_uuids = list(self._active_turn_tasks.keys())
        for session_uuid in running_session_uuids:
            await self.cancel_turn(session_uuid)
        for ctx in self.session_manager.list_active_sessions():
            if ctx.state_enum == AGENT_STATE_IDLE:
                with contextlib.suppress(Exception):
                    await self.session_manager.transition_state(ctx.session_uuid, AGENT_STATE_TERMINATING)
                    await self.session_manager.transition_state(ctx.session_uuid, AGENT_STATE_TERMINATED)
                    self.release_session(ctx.session_uuid)
        for sid in list(self._session_messages.keys()):
            self.release_session(sid)
