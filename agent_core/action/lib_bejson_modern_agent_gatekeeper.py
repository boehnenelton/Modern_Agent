# Domains: [global, python, bejson105, libraries_105]
"""
lib_bejson_modern_agent_gatekeeper.py | Unified security gatekeeper: shlex risk classifier, symlink-resolved path confinement, dual-path confinement, confirmation dispatch, capability token enforcement, live dry-run/gate controls, and single-use bypass guard | 10109 | 2026-12-19 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | 996d49cd-1a52-496f-b633-2e91fae872d0
"""
import asyncio
import hashlib
import json
import re
import secrets
import shlex
import time
from pathlib import Path
from typing import Awaitable, Callable, Dict, Optional, Tuple

from agent_core.lib_bejson_modern_agent_errors import (
    E_AGENT_CONFIRMATION_DECLINED, E_AGENT_DELEGATION_ESCALATION,
    E_AGENT_GATEKEEPER_DENIED, E_AGENT_GATE_BYPASS, E_AGENT_PATH_CONFINEMENT_VIOLATION,
    E_AGENT_UNKNOWN_TOOL, AgentError,
)
from agent_core.spi.lib_bejson_modern_agent_interfaces import (
    ActionRequest, AuthorizationDecision, CapabilityTokenInterface,
    CONFIRMATION_APPROVED, CONFIRMATION_DECLINED, CONFIRMATION_NOT_REQUIRED,
    CONFIRMATION_TIMEOUT, ConfirmationDispatcherInterface, GatekeeperInterface,
    RISK_LEVEL_CRITICAL, RISK_LEVEL_HIGH, RISK_LEVEL_MEDIUM,
    RISK_LEVEL_ORDER, RISK_LEVEL_READ_ONLY, RiskAssessment,
    SIDE_EFFECT_MUTATING, SIDE_EFFECT_READ_ONLY, SURFACE_BASH_SHELL,
    SURFACE_FILE_SYSTEM,
)

VERSION = 10110

from agent_core.action.lib_bejson_modern_agent_confinement_helpers import (  # noqa: E402
    DENIED_COMMAND_SUBSTRINGS, DENIED_SHELL_EXECUTABLES, READ_ONLY_SHELL_COMMANDS,
    SHELL_WRITE_OPERATORS, path_has_symlink_component, resolve_confined_path, risk_rank,
)

READ_ONLY_FS_TOOLS = frozenset({
    "read_file",
    "read_tail",
    "file_info",
    "list_directory",
    "search_text",
    "count_matches",
    "find_files",
    "fuzzy_find",
    "tree_view",
    "diff_file",
    "bejson_fields",
    "bejson_columns",
    "bejson_validate",
    "checklist_view",
    "list_backups",
    "verify_python_syntax",
})

READ_ONLY_NO_PATH_TOOLS = frozenset({
    "checklist_view",
    "list_backups",
})

MUTATING_FS_PATH_TOOLS = frozenset({
    "write_file",
    "append_file",
    "edit_file",
    "make_dir",
    "delete_file",
    "bejson_create",
    "bejson_add_field",
    "bejson_set_value",
    "bejson_add_row",
    "bejson_delete_row",
})

HIGH_RISK_FS_PATH_TOOLS = frozenset({
    "delete_file",
    "bejson_delete_row",
})

DUAL_PATH_FS_TOOLS = frozenset({
    "copy_file",
    "move_file",
})

HIGH_RISK_DUAL_PATH_TOOLS = frozenset({
    "move_file",
})

MUTATING_WORKSPACE_STATE_TOOLS = frozenset({
    "checkpoint",
    "restore_file",
    "checklist_create",
    "checklist_check",
    "checklist_add",
})

HIGH_RISK_WORKSPACE_STATE_TOOLS = frozenset({
    "restore_file",
})

PROTECTED_BACKUP_DIR_NAME = ".modern_agent_backups"
ACTIVE_PLAN_REL_PATH = Path("dev") / "active_plan.md"
PLAN_MODE_WRITABLE_TOOLS = frozenset({"write_file", "append_file", "edit_file"})

def is_active_plan_path(workspace_root: Path, resolved_target: Path) -> bool:
    """Return True iff resolved_target is exactly <workspace_root>/dev/active_plan.md."""
    expected = (workspace_root.resolve() / ACTIVE_PLAN_REL_PATH).resolve()
    return resolved_target.resolve() == expected

def is_active_plan_dir(workspace_root: Path, resolved_target: Path) -> bool:
    """Return True iff resolved_target is <workspace_root>/dev (parent dir of active_plan.md)."""
    expected = (workspace_root.resolve() / ACTIVE_PLAN_REL_PATH.parent).resolve()
    return resolved_target.resolve() == expected


def _is_protected_backup_path(workspace_root: Path, resolved_target: Path) -> bool:
    bdir = (workspace_root.resolve() / PROTECTED_BACKUP_DIR_NAME).resolve()
    return resolved_target == bdir or bdir in resolved_target.parents

_ENV_ASSIGN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=.*$")
_SUBSHELL_RE = re.compile(r"\$\(([^()]+)\)|`([^`]+)`")
_SHELL_SEPARATORS = frozenset({";", "&&", "||", "|", "&", "\n", "(", ")"})
_SHELL_REDIRECTORS = frozenset({"<", ">", ">>", "<<<", "<<", "<>", ">|"})
_TRANSPARENT_WRAPPERS = frozenset({"env", "command", "exec", "nohup", "nice", "timeout", "xargs", "time"})
_PENDING_DECISION_TTL_SECONDS = 300.0
_MAX_PENDING_DECISIONS = 1024


def _tokenize_shell_with_operators(command_text: str) -> list:
    """Split shell command into tokens while keeping metacharacters (;, &&, ||, |, &, <, >, \n) separate."""
    lexer = shlex.shlex(command_text, posix=True, punctuation_chars=";&|<>()\n")
    lexer.whitespace_split = False
    lexer.whitespace = " \t\r"
    return list(lexer)


def _canonical_args_digest(arguments: dict) -> str:
    canonical = json.dumps(dict(arguments), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _extract_subshell_fragments(command_text: str) -> list:
    fragments = []
    for m in _SUBSHELL_RE.finditer(command_text):
        frag = m.group(1) if m.group(1) is not None else m.group(2)
        if frag and frag.strip():
            fragments.append(frag.strip())
    return fragments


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
                 require_confirmation_from: str = RISK_LEVEL_HIGH,
                 dry_run_mode: bool = False,
                 plan_mode: bool = False):
        self.confirmation_dispatcher = confirmation_dispatcher
        self.capability_tokens = capability_tokens
        self.require_confirmation_from = require_confirmation_from
        self.dry_run_mode = bool(dry_run_mode)
        self.plan_mode = bool(plan_mode)
        self._pending_decisions: Dict[str, Tuple[Tuple[str, str, str, str, str, str, str], float]] = {}

    def set_dry_run(self, enabled: bool) -> bool:
        self.dry_run_mode = bool(enabled)
        return self.dry_run_mode

    def set_plan_mode(self, enabled: bool) -> bool:
        """Enable or disable read-only PLAN_ONLY mode (writes restricted to dev/active_plan.md)."""
        self.plan_mode = bool(enabled)
        return self.plan_mode

    def set_require_confirmation_from(self, risk_level: str) -> str:
        normalized = str(risk_level or "").strip().upper()
        if normalized not in RISK_LEVEL_ORDER:
            raise ValueError(f"invalid risk level {risk_level!r}; expected one of {RISK_LEVEL_ORDER}")
        self.require_confirmation_from = normalized
        return self.require_confirmation_from

    def _assess_bash_fragment(self, command_text: str, action_request: ActionRequest,
                              simulated_cwd: Path) -> Tuple[Optional[RiskAssessment], Path, str]:
        """Inspect one shell command fragment; returns (denied_assessment_or_None, updated_cwd, first_exec)."""
        for forbidden_sub in DENIED_COMMAND_SUBSTRINGS:
            if forbidden_sub in command_text:
                return (
                    RiskAssessment(
                        surface_enum=SURFACE_BASH_SHELL,
                        risk_level_enum=RISK_LEVEL_CRITICAL,
                        side_effect_class_enum=SIDE_EFFECT_MUTATING,
                        denied=True,
                        reason_text=f"command contains denied pattern {forbidden_sub!r}",
                    ),
                    simulated_cwd,
                    "",
                )
        try:
            tokens = _tokenize_shell_with_operators(command_text)
        except ValueError as exc:
            return (
                RiskAssessment(
                    surface_enum=SURFACE_BASH_SHELL,
                    risk_level_enum=RISK_LEVEL_CRITICAL,
                    side_effect_class_enum=SIDE_EFFECT_MUTATING,
                    denied=True,
                    reason_text=f"unparseable shell syntax: {exc}",
                ),
                simulated_cwd,
                "",
            )
        if not tokens:
            return (
                RiskAssessment(
                    surface_enum=SURFACE_BASH_SHELL,
                    risk_level_enum=RISK_LEVEL_CRITICAL,
                    side_effect_class_enum=SIDE_EFFECT_MUTATING,
                    denied=True,
                    reason_text="no command tokens",
                ),
                simulated_cwd,
                "",
            )

        first_executable = ""
        idx = 0
        is_cmd_head = True
        expect_redirect_target = False
        while idx < len(tokens):
            token = tokens[idx]
            if token in _SHELL_SEPARATORS:
                is_cmd_head = True
                expect_redirect_target = False
                idx += 1
                continue
            if token in _SHELL_REDIRECTORS or (token.endswith((">", "<")) and token[:-1].isdigit()):
                expect_redirect_target = True
                idx += 1
                continue
            if expect_redirect_target:
                expect_redirect_target = False
                if token.startswith("~"):
                    raise AgentError(
                        f"home-directory path {token!r} resolves outside workspace",
                        E_AGENT_PATH_CONFINEMENT_VIOLATION,
                    )
                if token != "/dev/null":
                    resolve_confined_path(action_request.workspace_root_path, simulated_cwd, token)
                idx += 1
                continue
            if is_cmd_head:
                # Skip leading VAR=val environment assignments while still checking their values for path escapes
                if _ENV_ASSIGN_RE.match(token):
                    _, _, rhs = token.partition("=")
                    if rhs.startswith("~"):
                        raise AgentError(
                            f"home-directory path {rhs!r} resolves outside workspace",
                            E_AGENT_PATH_CONFINEMENT_VIOLATION,
                        )
                    if rhs.startswith("/") or ".." in Path(rhs).parts:
                        resolve_confined_path(action_request.workspace_root_path, simulated_cwd, rhs)
                    idx += 1
                    continue
                executable_name = Path(token).name
                if not first_executable:
                    first_executable = executable_name
                if executable_name in DENIED_SHELL_EXECUTABLES:
                    return (
                        RiskAssessment(
                            surface_enum=SURFACE_BASH_SHELL,
                            risk_level_enum=RISK_LEVEL_CRITICAL,
                            side_effect_class_enum=SIDE_EFFECT_MUTATING,
                            denied=True,
                            reason_text=f"executable {executable_name!r} is on the deny-list",
                        ),
                        simulated_cwd,
                        first_executable,
                    )
                # Transparent wrappers pass execution to the next non-flag command token
                if executable_name in _TRANSPARENT_WRAPPERS:
                    idx += 1
                    _per_wrapper_value_flags = {
                        "env": frozenset({"-u", "--unset", "-C", "--chdir"}),
                        "timeout": frozenset({"-k", "--kill-after", "-s", "--signal"}),
                        "nice": frozenset({"-n", "--adjustment"}),
                        "stdbuf": frozenset({"-i", "-o", "-e"}),
                        "xargs": frozenset({"-I", "-L", "-n", "-P", "-d", "-E", "-s", "-a"}),
                        "chrt": frozenset({"-p"}),
                        "ionice": frozenset({"-c", "-n", "-p"}),
                        "taskset": frozenset({"-c", "-p"}),
                    }
                    value_flags = _per_wrapper_value_flags.get(executable_name, frozenset())
                    while idx < len(tokens) and tokens[idx] not in _SHELL_SEPARATORS:
                        nxt = tokens[idx]
                        if nxt == "--":
                            idx += 1
                            break
                        if executable_name == "env" and nxt in ("-S", "--split-string"):
                            if idx + 1 < len(tokens):
                                split_arg = tokens[idx + 1]
                                sub_denied, simulated_cwd, sub_exe = self._assess_bash_fragment(
                                    split_arg, action_request, simulated_cwd
                                )
                                if sub_denied is not None:
                                    return sub_denied, simulated_cwd, first_executable or sub_exe
                                idx += 2
                            else:
                                idx += 1
                            continue
                        if nxt in value_flags:
                            idx += 2
                            continue
                        if nxt.startswith("-") or _ENV_ASSIGN_RE.match(nxt) or (
                            executable_name == "timeout"
                            and re.fullmatch(r"\d+(?:\.\d+)?[smhd]?", nxt) is not None
                        ):
                            idx += 1
                            continue
                        break
                    is_cmd_head = True
                    continue
                is_cmd_head = False
                if executable_name == "cd":
                    if idx + 1 >= len(tokens) or tokens[idx + 1] in _SHELL_SEPARATORS:
                        raise AgentError("bare 'cd' escapes workspace to HOME", E_AGENT_PATH_CONFINEMENT_VIOLATION)
                    target_dir = tokens[idx + 1]
                    if target_dir == "-" or target_dir.startswith("~"):
                        raise AgentError(
                            f"cd target {target_dir!r} escapes workspace confinement",
                            E_AGENT_PATH_CONFINEMENT_VIOLATION,
                        )
                    simulated_cwd = resolve_confined_path(
                        action_request.workspace_root_path,
                        simulated_cwd,
                        target_dir,
                    )
                    idx += 2
                    continue
                idx += 1
                continue

            if token.startswith("~"):
                raise AgentError(
                    f"home-directory path {token!r} resolves outside workspace",
                    E_AGENT_PATH_CONFINEMENT_VIOLATION,
                )
            if token.startswith("/") or ".." in Path(token).parts:
                resolve_confined_path(
                    action_request.workspace_root_path,
                    simulated_cwd,
                    token,
                )
            elif not token.startswith("-"):
                try:
                    if path_has_symlink_component(
                        action_request.workspace_root_path,
                        simulated_cwd,
                        token,
                    ):
                        resolve_confined_path(
                            action_request.workspace_root_path,
                            simulated_cwd,
                            token,
                        )
                except OSError as exc:
                    import logging
                    logging.getLogger("modern_agent.gatekeeper").debug("relative symlink check skipped for %r: %s", token, exc)
            idx += 1
        return None, simulated_cwd, first_executable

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
        simulated_cwd = action_request.working_directory_path
        denied_assessment, simulated_cwd, first_executable = self._assess_bash_fragment(
            command_text, action_request, simulated_cwd
        )
        if denied_assessment is not None:
            return denied_assessment

        # Also inspect command substitution subshell fragments $(...) and `...`
        for fragment in _extract_subshell_fragments(command_text):
            sub_denied, _, _ = self._assess_bash_fragment(fragment, action_request, simulated_cwd)
            if sub_denied is not None:
                return sub_denied

        has_compound = any(sep in command_text for sep in (";", "&&", "||", "|", "&", "\n", "\r", "`", "$(", "(", ")"))
        has_redirection = any(op in command_text for op in SHELL_WRITE_OPERATORS) or ("<" in command_text)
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
            bash_assessment = self._assess_bash(action_request)
            if self.plan_mode and not bash_assessment.denied and bash_assessment.side_effect_class_enum != SIDE_EFFECT_READ_ONLY:
                return RiskAssessment(
                    surface_enum=SURFACE_BASH_SHELL,
                    risk_level_enum=RISK_LEVEL_HIGH,
                    side_effect_class_enum=SIDE_EFFECT_MUTATING,
                    denied=True,
                    reason_text="PLAN_ONLY mode denies mutating bash commands (only read-only exploration and writes to dev/active_plan.md are permitted; run /plan approve or /plan off to unlock)",
                )
            return bash_assessment
        if tool_name in READ_ONLY_FS_TOOLS:
            if tool_name not in READ_ONLY_NO_PATH_TOOLS:
                target_path = str(args.get("path", ".") or ".")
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
        if tool_name in MUTATING_FS_PATH_TOOLS:
            target_path = str(args.get("path", ""))
            if not target_path:
                return RiskAssessment(
                    surface_enum=SURFACE_FILE_SYSTEM,
                    risk_level_enum=RISK_LEVEL_CRITICAL,
                    side_effect_class_enum=SIDE_EFFECT_MUTATING,
                    denied=True,
                    reason_text=f"{tool_name} missing path",
                )
            resolved = resolve_confined_path(
                action_request.workspace_root_path,
                action_request.working_directory_path,
                target_path,
            )
            if _is_protected_backup_path(action_request.workspace_root_path, resolved):
                return RiskAssessment(
                    surface_enum=SURFACE_FILE_SYSTEM,
                    risk_level_enum=RISK_LEVEL_CRITICAL,
                    side_effect_class_enum=SIDE_EFFECT_MUTATING,
                    denied=True,
                    reason_text=f"direct mutation of {PROTECTED_BACKUP_DIR_NAME} is denied",
                )
            if self.plan_mode:
                allowed_plan_write = (
                    (tool_name in PLAN_MODE_WRITABLE_TOOLS and is_active_plan_path(action_request.workspace_root_path, resolved))
                    or (tool_name == "make_dir" and is_active_plan_dir(action_request.workspace_root_path, resolved))
                )
                if not allowed_plan_write:
                    return RiskAssessment(
                        surface_enum=SURFACE_FILE_SYSTEM,
                        risk_level_enum=RISK_LEVEL_HIGH,
                        side_effect_class_enum=SIDE_EFFECT_MUTATING,
                        denied=True,
                        reason_text="PLAN_ONLY mode denies mutations outside dev/active_plan.md (run /plan approve or /plan off to unlock)",
                    )
            risk_lvl = RISK_LEVEL_HIGH if tool_name in HIGH_RISK_FS_PATH_TOOLS else RISK_LEVEL_MEDIUM
            return RiskAssessment(
                surface_enum=SURFACE_FILE_SYSTEM,
                risk_level_enum=risk_lvl,
                side_effect_class_enum=SIDE_EFFECT_MUTATING,
                denied=False,
            )
        if tool_name in DUAL_PATH_FS_TOOLS:
            src_path = str(args.get("source", ""))
            dst_path = str(args.get("destination", ""))
            if not src_path or not dst_path:
                return RiskAssessment(
                    surface_enum=SURFACE_FILE_SYSTEM,
                    risk_level_enum=RISK_LEVEL_CRITICAL,
                    side_effect_class_enum=SIDE_EFFECT_MUTATING,
                    denied=True,
                    reason_text=f"{tool_name} missing source or destination",
                )
            resolved_src = resolve_confined_path(
                action_request.workspace_root_path,
                action_request.working_directory_path,
                src_path,
            )
            resolved_dst = resolve_confined_path(
                action_request.workspace_root_path,
                action_request.working_directory_path,
                dst_path,
            )
            if _is_protected_backup_path(action_request.workspace_root_path, resolved_src) or _is_protected_backup_path(
                action_request.workspace_root_path, resolved_dst
            ):
                return RiskAssessment(
                    surface_enum=SURFACE_FILE_SYSTEM,
                    risk_level_enum=RISK_LEVEL_CRITICAL,
                    side_effect_class_enum=SIDE_EFFECT_MUTATING,
                    denied=True,
                    reason_text=f"direct access/mutation of {PROTECTED_BACKUP_DIR_NAME} is denied",
                )
            if self.plan_mode:
                return RiskAssessment(
                    surface_enum=SURFACE_FILE_SYSTEM,
                    risk_level_enum=RISK_LEVEL_HIGH,
                    side_effect_class_enum=SIDE_EFFECT_MUTATING,
                    denied=True,
                    reason_text=f"PLAN_ONLY mode denies mutating tool {tool_name!r} (only read-only exploration and writes to dev/active_plan.md are permitted; run /plan approve or /plan off to unlock)",
                )
            risk_lvl = RISK_LEVEL_HIGH if tool_name in HIGH_RISK_DUAL_PATH_TOOLS else RISK_LEVEL_MEDIUM
            return RiskAssessment(
                surface_enum=SURFACE_FILE_SYSTEM,
                risk_level_enum=risk_lvl,
                side_effect_class_enum=SIDE_EFFECT_MUTATING,
                denied=False,
            )
        if tool_name in MUTATING_WORKSPACE_STATE_TOOLS:
            if self.plan_mode:
                return RiskAssessment(
                    surface_enum=SURFACE_FILE_SYSTEM,
                    risk_level_enum=RISK_LEVEL_HIGH,
                    side_effect_class_enum=SIDE_EFFECT_MUTATING,
                    denied=True,
                    reason_text=f"PLAN_ONLY mode denies mutating tool {tool_name!r} (only read-only exploration and writes to dev/active_plan.md are permitted; run /plan approve or /plan off to unlock)",
                )
            risk_lvl = RISK_LEVEL_HIGH if tool_name in HIGH_RISK_WORKSPACE_STATE_TOOLS else RISK_LEVEL_MEDIUM
            return RiskAssessment(
                surface_enum=SURFACE_FILE_SYSTEM,
                risk_level_enum=risk_lvl,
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

        now_mono = time.monotonic()
        self._prune_pending_decisions(now_mono)
        decision_id = f"dec_{secrets.token_hex(12)}"
        binding_tuple = (
            action_request.session_uuid,
            action_request.turn_uuid,
            action_request.tool_call.call_identifier,
            action_request.tool_call.tool_name,
            _canonical_args_digest(action_request.tool_call.arguments),
            str(Path(action_request.workspace_root_path).resolve()),
            str(Path(action_request.working_directory_path).resolve()),
        )
        self._pending_decisions[decision_id] = (binding_tuple, now_mono + _PENDING_DECISION_TTL_SECONDS)
        return AuthorizationDecision(
            decision_identifier=decision_id,
            allowed=True,
            assessment=assessment,
            confirmation_status_enum=confirmation_status,
            sanitized_arguments_json=sanitized_args,
        )

    def _prune_pending_decisions(self, now_mono: float) -> None:
        expired = [did for did, (_, exp) in self._pending_decisions.items() if exp <= now_mono]
        for did in expired:
            self._pending_decisions.pop(did, None)
        if len(self._pending_decisions) >= _MAX_PENDING_DECISIONS:
            overflow = len(self._pending_decisions) - _MAX_PENDING_DECISIONS + 1
            for did in list(self._pending_decisions.keys())[:overflow]:
                self._pending_decisions.pop(did, None)

    def consume_decision(self, decision: AuthorizationDecision, action_request: ActionRequest) -> None:
        if decision is None or not decision.allowed or not decision.decision_identifier:
            raise AgentError("execution attempted without valid AuthorizationDecision", E_AGENT_GATE_BYPASS)
        entry = self._pending_decisions.pop(decision.decision_identifier, None)
        if entry is None:
            raise AgentError("authorization decision missing, already consumed, or mismatched", E_AGENT_GATE_BYPASS)
        bound, expires_at = entry
        if time.monotonic() > expires_at:
            raise AgentError("authorization decision expired", E_AGENT_GATE_BYPASS)
        expected = (
            action_request.session_uuid,
            action_request.turn_uuid,
            action_request.tool_call.call_identifier,
            action_request.tool_call.tool_name,
            _canonical_args_digest(action_request.tool_call.arguments),
            str(Path(action_request.workspace_root_path).resolve()),
            str(Path(action_request.working_directory_path).resolve()),
        )
        if bound != expected:
            raise AgentError("authorization decision arguments or workspace mismatch", E_AGENT_GATE_BYPASS)
