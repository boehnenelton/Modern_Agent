# Domains: [global, python, data_bejson, libraries_105]
"""
lib_bejson_modern_agent_event_loop.py | Multi-session asynchronous event loop orchestrator, tool-cycle coordinator, shielded cancellation, and signal shutdown | 10102 | 2026-11-17 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | 2672f2c8-99da-4417-a995-d389037bb0af
"""
import asyncio
import contextlib
import json
import logging
import os
import signal
import uuid
from pathlib import Path
from typing import Dict, List, Mapping, Optional

from agent_core.action.lib_bejson_modern_agent_gatekeeper import risk_rank
from agent_core.lib_bejson_modern_agent_errors import (
    E_AGENT_RECONCILE_FAILED, E_AGENT_SESSION_ISOLATION_BREACH, E_AGENT_SHUTDOWN_IN_PROGRESS,
    E_AGENT_TURN_CANCELLED, E_AGENT_TURN_IN_PROGRESS, AgentError,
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

VERSION = 10102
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
                 install_signal_handlers: bool = False):
        self.session_manager = session_manager
        self.reconciler = reconciler
        self.provider_transport = provider_transport
        self.gatekeeper = gatekeeper
        self.tool_executor = tool_executor
        self.data_root_path = Path(data_root_path)
        self.system_instruction_text = system_instruction_text
        self.install_signal_handlers = install_signal_handlers

        self._active_turn_tasks: Dict[str, asyncio.Task] = {}
        self._session_messages: Dict[str, List[ProviderMessage]] = {}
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
        except RuntimeError:
            pass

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
        self._active_turn_tasks.pop(session_uuid, None)
        if hasattr(self.session_manager, "release_session"):
            with contextlib.suppress(Exception):
                self.session_manager.release_session(session_uuid)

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
        except Exception:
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
        for doc in shards:
            from agent_core.primitives.lib_bejson_modern_agent_core_bootstrap import core_get_field_map
            fields = core_get_field_map(doc)
            r_i = fields.get("turn_actor_role_enum")
            t_i = fields.get("turn_payload_content_text")
            for row in doc.get("Values", []):
                role = str(row[r_i]) if r_i is not None and r_i < len(row) else ACTOR_ROLE_USER
                text = str(row[t_i]) if t_i is not None and t_i < len(row) else ""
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

    async def _execute_turn_lifecycle(self, session_uuid: str, prompt_text: str,
                                      capability_token: str) -> TurnOutcome:
        tool_iterations = 0
        open_intent_uuid = ""
        workspace_root = self.workspace_for_session(session_uuid)
        messages = self._session_messages.setdefault(session_uuid, [])
        require_confirm_from = getattr(self.gatekeeper, "require_confirmation_from", "HIGH")

        try:
            await self.session_manager.transition_state(session_uuid, AGENT_STATE_USER_PROMPT_INGESTED)
            await self.session_manager.commit_turn(
                session_uuid,
                TurnRequest(payload_content_text=prompt_text, actor_role_enum=ACTOR_ROLE_USER),
            )
            messages.append(ProviderMessage(actor_role_enum=ACTOR_ROLE_USER, content_text=prompt_text))

            await self.session_manager.transition_state(session_uuid, AGENT_STATE_DISPATCHING_PROVIDER)

            while True:
                provider_request = ProviderRequest(
                    session_uuid=session_uuid,
                    messages=tuple(messages),
                    tool_declarations=self.tool_executor.tool_declarations(),
                    system_instruction_text=self.system_instruction_text,
                )
                await self.session_manager.transition_state(session_uuid, AGENT_STATE_STREAMING_RESPONSE)
                response = await self.provider_transport.complete(provider_request)
                await self.session_manager.transition_state(session_uuid, AGENT_STATE_ANALYZING_ACTION)

                if not response.tool_calls:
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

                messages.append(ProviderMessage(
                    actor_role_enum=ACTOR_ROLE_MODEL,
                    content_text=response.narrative_text,
                    tool_calls=response.tool_calls,
                    wire_passthrough_parts=response.wire_passthrough_parts,
                ))

                tool_outputs_summary: List[dict] = []
                total_calls = len(response.tool_calls)
                for call_index, tool_call in enumerate(response.tool_calls):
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
                    open_intent_uuid = await self.session_manager.record_intent(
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

                    await self.session_manager.transition_state(session_uuid, AGENT_STATE_EXECUTING_SUBPROCESS)
                    exec_result = await self.tool_executor.execute(
                        action_request, decision, current_ctx.environment_variable_map
                    )

                    await asyncio.shield(self.session_manager.record_completion(
                        session_uuid,
                        AuditCompletionRequest(
                            intent_uuid=open_intent_uuid,
                            exit_code=exec_result.exit_code,
                            duration_ms=exec_result.duration_ms,
                            phase_enum=AUDIT_PHASE_COMPLETED,
                        ),
                    ))
                    open_intent_uuid = ""

                    if exec_result.new_working_directory_path is not None or exec_result.new_environment is not None:
                        latest_ctx = self.session_manager.get_session(session_uuid)
                        updates = {}
                        if exec_result.new_working_directory_path is not None:
                            updates["working_directory_path"] = exec_result.new_working_directory_path
                        if exec_result.new_environment is not None:
                            updates["environment_variable_map"] = exec_result.new_environment
                        await self.session_manager.swap_context(latest_ctx, latest_ctx.with_updates(**updates))

                    await self.session_manager.transition_state(session_uuid, AGENT_STATE_OUTCOME_RECORDED)
                    messages.append(ProviderMessage(
                        actor_role_enum=ACTOR_ROLE_TOOL,
                        content_text=exec_result.output_text,
                        tool_result_call_identifier=tool_call.call_identifier,
                        tool_result_tool_name=tool_call.tool_name,
                    ))
                    tool_outputs_summary.append({
                        "call_id": tool_call.call_identifier,
                        "tool": tool_call.tool_name,
                        "exit_code": exec_result.exit_code,
                        "output": exec_result.output_text,
                    })
                    if call_index + 1 < total_calls:
                        await self.session_manager.transition_state(session_uuid, AGENT_STATE_ANALYZING_ACTION)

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
            if open_intent_uuid:
                with contextlib.suppress(Exception):
                    await asyncio.shield(self.session_manager.record_completion(
                        session_uuid,
                        AuditCompletionRequest(
                            intent_uuid=open_intent_uuid,
                            exit_code=-1,
                            duration_ms=0,
                            phase_enum=AUDIT_PHASE_CANCELLED,
                        ),
                    ))
            await asyncio.shield(self._safe_recover_to_idle(session_uuid, AGENT_STATE_CANCELLING))
            return TurnOutcome(
                session_uuid=session_uuid,
                outcome_enum=TURN_OUTCOME_CANCELLED,
                tool_iterations=tool_iterations,
                error_code=E_AGENT_TURN_CANCELLED,
                error_text="turn cancelled",
            )
        except AgentError as agent_err:
            if open_intent_uuid:
                with contextlib.suppress(Exception):
                    await asyncio.shield(self.session_manager.record_completion(
                        session_uuid,
                        AuditCompletionRequest(
                            intent_uuid=open_intent_uuid,
                            exit_code=-1,
                            duration_ms=0,
                            phase_enum=AUDIT_PHASE_COMPLETED,
                        ),
                    ))
            await self._safe_recover_to_idle(session_uuid, AGENT_STATE_RECOVERING_ERROR)
            return TurnOutcome(
                session_uuid=session_uuid,
                outcome_enum=TURN_OUTCOME_FAILED,
                tool_iterations=tool_iterations,
                error_code=agent_err.code,
                error_text=str(agent_err),
            )
        except Exception as unexpected_err:
            if open_intent_uuid:
                with contextlib.suppress(Exception):
                    await asyncio.shield(self.session_manager.record_completion(
                        session_uuid,
                        AuditCompletionRequest(
                            intent_uuid=open_intent_uuid,
                            exit_code=-1,
                            duration_ms=0,
                            phase_enum=AUDIT_PHASE_COMPLETED,
                        ),
                    ))
            await self._safe_recover_to_idle(session_uuid, AGENT_STATE_RECOVERING_ERROR)
            return TurnOutcome(
                session_uuid=session_uuid,
                outcome_enum=TURN_OUTCOME_FAILED,
                tool_iterations=tool_iterations,
                error_code=E_AGENT_RECONCILE_FAILED,
                error_text=str(unexpected_err),
            )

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
