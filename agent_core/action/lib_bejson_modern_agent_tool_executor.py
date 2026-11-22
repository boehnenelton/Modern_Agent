"""
lib_bejson_modern_agent_tool_executor.py | Unified tool executor: consumes single-use Gatekeeper decision before dispatching bash or confined filesystem actions | 10102 | 2026-11-17 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
"""
import time
from pathlib import Path
from typing import Mapping

from agent_core.action.lib_bejson_modern_agent_gatekeeper import resolve_confined_path
from agent_core.lib_bejson_modern_agent_errors import E_AGENT_UNKNOWN_TOOL, AgentError
from agent_core.spi.lib_bejson_modern_agent_interfaces import (
    ActionRequest, AtomicWriterInterface, AuthorizationDecision,
    ContainmentInterface, GatekeeperInterface, ProcessRequest,
    ProcessSupervisorInterface, ToolDeclaration, ToolExecutionResult,
    ToolExecutorInterface,
)

VERSION = 10102

BUILTIN_TOOL_DECLARATIONS = (
    ToolDeclaration(
        tool_name="bash",
        description_text="Execute a POSIX shell command inside the session workspace.",
        parameters_schema={
            "type": "object",
            "properties": {"command": {"type": "string"}},
            "required": ["command"],
        },
    ),
    ToolDeclaration(
        tool_name="read_file",
        description_text="Read UTF-8 text from a file inside the session workspace.",
        parameters_schema={
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
        },
    ),
    ToolDeclaration(
        tool_name="write_file",
        description_text="Atomically write UTF-8 text to a file inside the session workspace.",
        parameters_schema={
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "content": {"type": "string"},
            },
            "required": ["path", "content"],
        },
    ),
    ToolDeclaration(
        tool_name="list_directory",
        description_text="List entries in a directory inside the session workspace.",
        parameters_schema={
            "type": "object",
            "properties": {"path": {"type": "string"}},
        },
    ),
)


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

    async def execute(self, action_request: ActionRequest, decision: AuthorizationDecision,
                      environment: Mapping[str, str]) -> ToolExecutionResult:
        self.gatekeeper.consume_decision(decision, action_request)
        started_monotonic = time.monotonic()
        tool_name = action_request.tool_call.tool_name
        args = action_request.tool_call.arguments

        if tool_name == "bash":
            command_text = str(args.get("command", ""))
            raw_process_request = ProcessRequest(
                command_text=command_text,
                working_directory_path=action_request.working_directory_path,
                environment=dict(environment),
                timeout_seconds=float(args.get("timeout_seconds", self.default_command_timeout_seconds)),
                session_uuid=action_request.session_uuid,
                intent_uuid=decision.decision_identifier,
            )
            contained_request = self.containment.contain(raw_process_request)
            process_result = await self.process_supervisor.run(contained_request)
            duration_ms = int((time.monotonic() - started_monotonic) * 1000)
            combined_output = process_result.stdout_bytes.decode("utf-8", errors="replace")
            if process_result.stderr_bytes:
                stderr_text = process_result.stderr_bytes.decode("utf-8", errors="replace")
                combined_output = f"{combined_output}\n[stderr]\n{stderr_text}" if combined_output else f"[stderr]\n{stderr_text}"
            new_cwd = None
            new_env = None
            if process_result.probe_state.captured:
                if process_result.probe_state.working_directory_path:
                    try:
                        new_cwd = resolve_confined_path(
                            action_request.workspace_root_path,
                            action_request.working_directory_path,
                            process_result.probe_state.working_directory_path,
                        )
                    except AgentError:
                        new_cwd = action_request.working_directory_path
                new_env = dict(process_result.probe_state.environment)
            return ToolExecutionResult(
                output_text=combined_output,
                exit_code=process_result.exit_code,
                duration_ms=duration_ms,
                new_working_directory_path=new_cwd,
                new_environment=new_env,
                warning_codes=process_result.warning_codes,
            )

        if tool_name == "read_file":
            target = resolve_confined_path(
                action_request.workspace_root_path,
                action_request.working_directory_path,
                str(args.get("path", "")),
            )
            duration_ms = int((time.monotonic() - started_monotonic) * 1000)
            if not target.is_file():
                return ToolExecutionResult(output_text=f"error: file not found: {target.name}", exit_code=1, duration_ms=duration_ms)
            return ToolExecutionResult(output_text=target.read_text(encoding="utf-8", errors="replace"), exit_code=0, duration_ms=duration_ms)

        if tool_name == "write_file":
            target = resolve_confined_path(
                action_request.workspace_root_path,
                action_request.working_directory_path,
                str(args.get("path", "")),
            )
            content_bytes = str(args.get("content", "")).encode("utf-8")
            self.atomic_writer.replace_content(target, content_bytes)
            duration_ms = int((time.monotonic() - started_monotonic) * 1000)
            return ToolExecutionResult(output_text=f"wrote {len(content_bytes)} bytes to {target.name}", exit_code=0, duration_ms=duration_ms)

        if tool_name == "list_directory":
            target = resolve_confined_path(
                action_request.workspace_root_path,
                action_request.working_directory_path,
                str(args.get("path", ".")),
            )
            duration_ms = int((time.monotonic() - started_monotonic) * 1000)
            if not target.is_dir():
                return ToolExecutionResult(output_text=f"error: directory not found: {target.name}", exit_code=1, duration_ms=duration_ms)
            entries = sorted(entry.name for entry in target.iterdir())
            return ToolExecutionResult(output_text="\n".join(entries), exit_code=0, duration_ms=duration_ms)

        raise AgentError(f"unsupported tool {tool_name!r}", E_AGENT_UNKNOWN_TOOL)
