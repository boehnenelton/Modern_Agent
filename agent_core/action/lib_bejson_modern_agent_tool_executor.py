# Domains: [global, python, bejson105, libraries_105]
"""
lib_bejson_modern_agent_tool_executor.py | Unified tool executor: consumes single-use Gatekeeper decision and dispatches to TOOL_HANDLERS | 10110 | 2026-12-18 | Elton Boehnen - boehnenelton2024@gmail.com - boehnenelton2024.pages.dev - github.com/boehnenelton | 79989598-a9d6-45db-88ad-bb3076004ca4
"""
import asyncio
import inspect
import time
from typing import Mapping

from agent_core.action.lib_bejson_modern_agent_tool_handlers import (
    TOOL_HANDLERS,
    ToolExecutionContext,
    verify_python_syntax_path,
)
from agent_core.action.lib_bejson_modern_agent_tool_schemas import BUILTIN_TOOL_DECLARATIONS
from agent_core.lib_bejson_modern_agent_errors import E_AGENT_UNKNOWN_TOOL, AgentError
from agent_core.spi.lib_bejson_modern_agent_interfaces import (
    ActionRequest,
    AtomicWriterInterface,
    AuthorizationDecision,
    ContainmentInterface,
    GatekeeperInterface,
    ProcessSupervisorInterface,
    ToolExecutionResult,
    ToolExecutorInterface,
)

VERSION = 10110

__all__ = ["BUILTIN_TOOL_DECLARATIONS", "DefaultToolExecutor", "TOOL_HANDLERS", "verify_python_syntax_path"]


class DefaultToolExecutor(ToolExecutorInterface):
    """Executes authorized tool actions; enforces single-use gatekeeper token consumption."""

    def __init__(self, gatekeeper: GatekeeperInterface,
                 containment: ContainmentInterface,
                 process_supervisor: ProcessSupervisorInterface,
                 atomic_writer: AtomicWriterInterface,
                 default_command_timeout_seconds: float = 30.0):
        self.gatekeeper = gatekeeper
        self.containment = containment
        self.process_supervisor = process_supervisor
        self.atomic_writer = atomic_writer
        self.default_command_timeout_seconds = default_command_timeout_seconds

    def tool_declarations(self) -> tuple:
        return BUILTIN_TOOL_DECLARATIONS

    def _is_dry_run(self) -> bool:
        return bool(getattr(self.gatekeeper, "dry_run_mode", False))

    async def execute(self, action_request: ActionRequest, decision: AuthorizationDecision,
                      environment: Mapping[str, str]) -> ToolExecutionResult:
        self.gatekeeper.consume_decision(decision, action_request)
        tool_name = action_request.tool_call.tool_name
        handler = TOOL_HANDLERS.get(tool_name)
        if handler is None:
            raise AgentError(f"unknown tool: {tool_name}", E_AGENT_UNKNOWN_TOOL)
        ctx = ToolExecutionContext(
            action_request=action_request,
            decision=decision,
            environment=environment,
            started_monotonic=time.monotonic(),
            gatekeeper=self.gatekeeper,
            containment=self.containment,
            process_supervisor=self.process_supervisor,
            atomic_writer=self.atomic_writer,
            default_command_timeout_seconds=self.default_command_timeout_seconds,
        )
        if inspect.iscoroutinefunction(handler):
            return await handler(ctx)
        result = await asyncio.to_thread(handler, ctx)
        if inspect.isawaitable(result):
            return await result
        return result
