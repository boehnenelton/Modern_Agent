"""
lib_bejson_modern_agent_gatekeeper.py | Unified security gatekeeper: shlex risk classifier, symlink-resolved path confinement, confirmation dispatch, capability token enforcement, and single-use bypass guard | 10102 | 2026-11-17 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
"""
import asyncio
import json
import secrets
import shlex
from pathlib import Path
from typing import Awaitable, Callable, Dict, Optional, Tuple

from agent_core.lib_bejson_modern_agent_errors import (
    E_AGENT_CONFIRMATION_DECLINED, E_AGENT_DELEGATION_ESCALATION,
    E_AGENT_GATEKEEPER_DENIED, E_AGENT_GATE_BYPASS,
    E_AGENT_PATH_CONFINEMENT_VIOLATION, E_AGENT_UNKNOWN_TOOL, AgentError,
)
from agent_core.spi.lib_bejson_modern_agent_interfaces import (
    ActionRequest, AuthorizationDecision, CapabilityTokenInterface,
    CONFIRMATION_APPROVED, CONFIRMATION_DECLINED, CONFIRMATION_NOT_REQUIRED,
    CONFIRMATION_TIMEOUT, ConfirmationDispatcherInterface, GatekeeperInterface,
    RISK_LEVEL_CRITICAL, RISK_LEVEL_HIGH, RISK_LEVEL_LOW, RISK_LEVEL_MEDIUM,
    RISK_LEVEL_ORDER, RISK_LEVEL_READ_ONLY, RiskAssessment,
    SIDE_EFFECT_MUTATING, SIDE_EFFECT_READ_ONLY, SURFACE_BASH_SHELL,
    SURFACE_FILE_SYSTEM,
)

VERSION = 10102

READ_ONLY_SHELL_COMMANDS = frozenset({
    "ls", "cat", "head", "tail", "pwd", "echo", "true", "false",
    "stat", "wc", "uname", "whoami", "id", "date", "which",
})
DENIED_SHELL_EXECUTABLES = frozenset({
    "sudo", "su", "mkfs", "fdisk", "parted", "dd", "shutdown", "reboot",
    "halt", "poweroff", "mount", "umount", "insmod", "rmmod", "chroot",
})
DENIED_COMMAND_SUBSTRINGS = (
    "rm -rf /",
    ":(){ :|:& };:",
    "secureenv_file.json",
    "/.env/secure",
)
SHELL_WRITE_OPERATORS = (">", ">>", "| tee")


def risk_rank(risk_level_enum: str) -> int:
    return RISK_LEVEL_ORDER.index(risk_level_enum)


def resolve_confined_path(workspace_root_path: Path, working_directory_path: Path,
                          raw_target_path: str) -> Path:
    """Resolve symlinks and verify that target path stays inside workspace_root_path."""
    resolved_workspace = Path(workspace_root_path).resolve()
    base_dir = Path(working_directory_path).resolve()
    candidate = Path(raw_target_path)
    if not candidate.is_absolute():
        candidate = base_dir / candidate
    resolved_candidate = candidate.resolve(strict=False)
    try:
        resolved_candidate.relative_to(resolved_workspace)
    except ValueError as exc:
        raise AgentError(
            f"path {raw_target_path!r} resolves outside workspace {resolved_workspace}",
            E_AGENT_PATH_CONFINEMENT_VIOLATION,
        ) from exc
    return resolved_candidate


class PolicyConfirmationDispatcher(ConfirmationDispatcherInterface):
    """Confirms actions via risk threshold or async callback with timeout."""

    def __init__(self, auto_approve_up_to: str = RISK_LEVEL_HIGH,
                 decision_callback: Optional[Callable[[ActionRequest, RiskAssessment], Awaitable[str]]] = None,
                 timeout_seconds: float = 10.0):
        self.auto_approve_up_to = auto_approve_up_to
        self.decision_callback = decision_callback
        self.timeout_seconds = timeout_seconds

    async def request_confirmation(self, action_request: ActionRequest, assessment: RiskAssessment) -> str:
        if risk_rank(assessment.risk_level_enum) <= risk_rank(self.auto_approve_up_to):
            return CONFIRMATION_APPROVED
        if self.decision_callback is None:
            return CONFIRMATION_DECLINED
        try:
            verdict = await asyncio.wait_for(
                self.decision_callback(action_request, assessment),
                timeout=self.timeout_seconds,
            )
        except asyncio.TimeoutError:
            return CONFIRMATION_TIMEOUT
        if verdict not in (CONFIRMATION_APPROVED, CONFIRMATION_DECLINED, CONFIRMATION_TIMEOUT):
            return CONFIRMATION_DECLINED
        return verdict


class DefaultGatekeeper(GatekeeperInterface):
    """Enforces unified risk classification, path confinement, capability tokens, and single-use decisions."""

    def __init__(self, confirmation_dispatcher: ConfirmationDispatcherInterface,
                 capability_tokens: Optional[CapabilityTokenInterface] = None,
                 require_confirmation_from: str = RISK_LEVEL_HIGH):
        self.confirmation_dispatcher = confirmation_dispatcher
        self.capability_tokens = capability_tokens
        self.require_confirmation_from = require_confirmation_from
        self._pending_decisions: Dict[str, Tuple[str, str, str, str]] = {}

    def _assess_bash(self, action_request: ActionRequest) -> RiskAssessment:
        command_text = str(action_request.tool_call.arguments.get("command", "")).strip()
        if not command_text:
            return RiskAssessment(
                surface_enum=SURFACE_BASH_SHELL,
                risk_level_enum=RISK_LEVEL_CRITICAL,
                side_effect_class_enum=SIDE_EFFECT_MUTATING,
                denied=True,
                reason_text="empty bash command",
            )
        for forbidden_sub in DENIED_COMMAND_SUBSTRINGS:
            if forbidden_sub in command_text:
                return RiskAssessment(
                    surface_enum=SURFACE_BASH_SHELL,
                    risk_level_enum=RISK_LEVEL_CRITICAL,
                    side_effect_class_enum=SIDE_EFFECT_MUTATING,
                    denied=True,
                    reason_text=f"command contains denied pattern {forbidden_sub!r}",
                )
        try:
            tokens = shlex.split(command_text, posix=True)
        except ValueError as exc:
            return RiskAssessment(
                surface_enum=SURFACE_BASH_SHELL,
                risk_level_enum=RISK_LEVEL_CRITICAL,
                side_effect_class_enum=SIDE_EFFECT_MUTATING,
                denied=True,
                reason_text=f"unparseable shell syntax: {exc}",
            )
        if not tokens:
            return RiskAssessment(
                surface_enum=SURFACE_BASH_SHELL,
                risk_level_enum=RISK_LEVEL_CRITICAL,
                side_effect_class_enum=SIDE_EFFECT_MUTATING,
                denied=True,
                reason_text="no command tokens",
            )
        simulated_cwd = action_request.working_directory_path
        first_executable = Path(tokens[0]).name
        idx = 0
        is_cmd_head = True
        while idx < len(tokens):
            token = tokens[idx]
            if token in (";", "&&", "||", "|", "&"):
                is_cmd_head = True
                idx += 1
                continue
            if is_cmd_head:
                is_cmd_head = False
                executable_name = Path(token).name
                if executable_name in DENIED_SHELL_EXECUTABLES:
                    return RiskAssessment(
                        surface_enum=SURFACE_BASH_SHELL,
                        risk_level_enum=RISK_LEVEL_CRITICAL,
                        side_effect_class_enum=SIDE_EFFECT_MUTATING,
                        denied=True,
                        reason_text=f"executable {executable_name!r} is on the deny-list",
                    )
                if executable_name == "cd":
                    if idx + 1 < len(tokens) and tokens[idx + 1] not in (";", "&&", "||", "|", "&"):
                        target_dir = tokens[idx + 1]
                        simulated_cwd = resolve_confined_path(
                            action_request.workspace_root_path,
                            simulated_cwd,
                            target_dir,
                        )
                        idx += 2
                        continue
                idx += 1
                continue

            if token.startswith("/") or ".." in Path(token).parts:
                resolve_confined_path(
                    action_request.workspace_root_path,
                    simulated_cwd,
                    token,
                )
            idx += 1

        has_compound = any(sep in command_text for sep in (";", "&&", "||", "|", "`", "$("))
        has_redirection = any(op in command_text for op in SHELL_WRITE_OPERATORS)
        if first_executable in READ_ONLY_SHELL_COMMANDS and not has_compound and not has_redirection:
            return RiskAssessment(
                surface_enum=SURFACE_BASH_SHELL,
                risk_level_enum=RISK_LEVEL_READ_ONLY,
                side_effect_class_enum=SIDE_EFFECT_READ_ONLY,
                denied=False,
            )
        return RiskAssessment(
            surface_enum=SURFACE_BASH_SHELL,
            risk_level_enum=RISK_LEVEL_HIGH,
            side_effect_class_enum=SIDE_EFFECT_MUTATING,
            denied=False,
        )

    def assess(self, action_request: ActionRequest) -> RiskAssessment:
        resolve_confined_path(
            action_request.workspace_root_path,
            action_request.working_directory_path,
            str(action_request.working_directory_path),
        )
        tool_name = action_request.tool_call.tool_name
        args = action_request.tool_call.arguments
        if tool_name == "bash":
            return self._assess_bash(action_request)
        if tool_name in ("read_file", "list_directory"):
            target_path = str(args.get("path", "."))
            resolve_confined_path(
                action_request.workspace_root_path,
                action_request.working_directory_path,
                target_path,
            )
            return RiskAssessment(
                surface_enum=SURFACE_FILE_SYSTEM,
                risk_level_enum=RISK_LEVEL_READ_ONLY,
                side_effect_class_enum=SIDE_EFFECT_READ_ONLY,
                denied=False,
            )
        if tool_name == "write_file":
            target_path = str(args.get("path", ""))
            if not target_path:
                return RiskAssessment(
                    surface_enum=SURFACE_FILE_SYSTEM,
                    risk_level_enum=RISK_LEVEL_CRITICAL,
                    side_effect_class_enum=SIDE_EFFECT_MUTATING,
                    denied=True,
                    reason_text="write_file missing path",
                )
            resolve_confined_path(
                action_request.workspace_root_path,
                action_request.working_directory_path,
                target_path,
            )
            return RiskAssessment(
                surface_enum=SURFACE_FILE_SYSTEM,
                risk_level_enum=RISK_LEVEL_MEDIUM,
                side_effect_class_enum=SIDE_EFFECT_MUTATING,
                denied=False,
            )
        raise AgentError(f"unknown tool {tool_name!r}", E_AGENT_UNKNOWN_TOOL)

    def _verify_capability_token(self, action_request: ActionRequest, assessment: RiskAssessment) -> None:
        if not action_request.capability_token:
            return
        if self.capability_tokens is None:
            raise AgentError("capability token provided but no token verifier configured", E_AGENT_GATEKEEPER_DENIED)
        claims = self.capability_tokens.verify(action_request.capability_token)
        if claims.get("session_uuid") != action_request.session_uuid:
            raise AgentError("capability token session_uuid mismatch", E_AGENT_DELEGATION_ESCALATION)
        if action_request.tool_call.tool_name not in set(claims.get("allowed_tools", [])):
            raise AgentError(
                f"tool {action_request.tool_call.tool_name!r} not permitted by capability token",
                E_AGENT_DELEGATION_ESCALATION,
            )
        if assessment.surface_enum not in set(claims.get("allowed_surfaces", [])):
            raise AgentError(
                f"surface {assessment.surface_enum!r} not permitted by capability token",
                E_AGENT_DELEGATION_ESCALATION,
            )
        if risk_rank(assessment.risk_level_enum) > risk_rank(str(claims.get("maximum_risk_level"))):
            raise AgentError(
                f"action risk {assessment.risk_level_enum} exceeds token maximum {claims.get('maximum_risk_level')}",
                E_AGENT_DELEGATION_ESCALATION,
            )

    async def authorize(self, action_request: ActionRequest, assessment: RiskAssessment) -> AuthorizationDecision:
        self._verify_capability_token(action_request, assessment)
        sanitized_args = json.dumps(dict(action_request.tool_call.arguments), sort_keys=True)
        if assessment.denied:
            raise AgentError(
                f"gatekeeper denied {action_request.tool_call.tool_name}: {assessment.reason_text}",
                E_AGENT_GATEKEEPER_DENIED,
            )

        confirmation_status = CONFIRMATION_NOT_REQUIRED
        if risk_rank(assessment.risk_level_enum) >= risk_rank(self.require_confirmation_from):
            confirmation_status = await self.confirmation_dispatcher.request_confirmation(action_request, assessment)
            if confirmation_status != CONFIRMATION_APPROVED:
                raise AgentError(
                    f"confirmation {confirmation_status} for {action_request.tool_call.tool_name}",
                    E_AGENT_CONFIRMATION_DECLINED,
                )

        decision_id = f"dec_{secrets.token_hex(12)}"
        self._pending_decisions[decision_id] = (
            action_request.session_uuid,
            action_request.turn_uuid,
            action_request.tool_call.call_identifier,
            action_request.tool_call.tool_name,
        )
        return AuthorizationDecision(
            decision_identifier=decision_id,
            allowed=True,
            assessment=assessment,
            confirmation_status_enum=confirmation_status,
            sanitized_arguments_json=sanitized_args,
        )

    def consume_decision(self, decision: AuthorizationDecision, action_request: ActionRequest) -> None:
        if decision is None or not decision.allowed or not decision.decision_identifier:
            raise AgentError("execution attempted without valid AuthorizationDecision", E_AGENT_GATE_BYPASS)
        bound = self._pending_decisions.pop(decision.decision_identifier, None)
        expected = (
            action_request.session_uuid,
            action_request.turn_uuid,
            action_request.tool_call.call_identifier,
            action_request.tool_call.tool_name,
        )
        if bound is None or bound != expected:
            raise AgentError("authorization decision missing, already consumed, or mismatched", E_AGENT_GATE_BYPASS)
