# Domains: [global, python, bejson105, libraries_105]
"""
lib_bejson_modern_agent_confinement_helpers.py | Shared pure Tier 5 confinement, path-resolution, unified shell policy, and risk-ranking helpers (imported by any gatekeeper, verifier, or tool engine) | 10110 | 2026-12-29 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
"""
import logging
import re
import shlex
from pathlib import Path
from typing import List, Optional, Tuple

from agent_core.lib_bejson_modern_agent_errors import (
    E_AGENT_PATH_CONFINEMENT_VIOLATION, AgentError,
)
from agent_core.spi.lib_bejson_modern_agent_interfaces import RISK_LEVEL_ORDER

VERSION = 10110
_LOGGER = logging.getLogger("modern_agent.confinement")

PROTECTED_BACKUP_DIR_NAME = ".modern_agent_backups"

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

_ENV_ASSIGN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=.*$")
_SUBSHELL_RE = re.compile(r"\$\(([^()]+)\)|`([^`]+)`")
_SHELL_SEPARATORS = frozenset({";", "&&", "||", "|", "&", "\n", "(", ")"})
_SHELL_REDIRECTORS = frozenset({"<", ">", ">>", "<<<", "<<", "<>", ">|"})
_TRANSPARENT_WRAPPERS = frozenset({
    "env", "command", "exec", "nohup", "nice", "timeout", "xargs", "time",
    "stdbuf", "chrt", "ionice", "taskset",
})
_NESTED_SHELL_EXECUTABLES = frozenset({
    "sh", "bash", "zsh", "dash", "ksh", "ash", "csh", "tcsh", "fish",
})
_SCRIPT_INTERPRETER_PREFIXES = (
    "python", "perl", "ruby", "node", "nodejs", "php", "lua",
)
_DANGEROUS_INLINE_SCRIPT_PATTERNS = (
    re.compile(r"\bos\s*\.\s*(system|popen|exec\w*|spawn\w*|remove|unlink|rmdir)\b", re.IGNORECASE),
    re.compile(r"\bsubprocess\b", re.IGNORECASE),
    re.compile(r"\bpty\s*\.\s*spawn\b", re.IGNORECASE),
    re.compile(r"\bshutil\s*\.\s*rmtree\b", re.IGNORECASE),
    re.compile(r"\bctypes\b", re.IGNORECASE),
    re.compile(r"\b__import__\s*\(", re.IGNORECASE),
    re.compile(r"\b(?:eval|exec)\s*\(", re.IGNORECASE),
    re.compile(r"\bchild_process\b", re.IGNORECASE),
    re.compile(r"\b(?:system|exec|passthru|shell_exec|popen)\s*\(", re.IGNORECASE),
    re.compile(r"(?:^|['\"\s])/(?:etc|root|proc|sys|dev/sd|var/log)/", re.IGNORECASE),
    re.compile(r"\.modern_agent_backups\b"),
)
_PER_WRAPPER_VALUE_FLAGS = {
    "env": frozenset({"-u", "--unset", "-C", "--chdir"}),
    "timeout": frozenset({"-k", "--kill-after", "-s", "--signal"}),
    "nice": frozenset({"-n", "--adjustment"}),
    "stdbuf": frozenset({"-i", "-o", "-e"}),
    "xargs": frozenset({"-I", "-L", "-n", "-P", "-d", "-E", "-s", "-a"}),
    "chrt": frozenset({"-p"}),
    "ionice": frozenset({"-c", "-n", "-p"}),
    "taskset": frozenset({"-c", "-p"}),
}
_MAX_SHELL_INSPECT_DEPTH = 6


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


def path_has_symlink_component(workspace_root_path: Path, working_directory_path: Path,
                               raw_target_path: str) -> bool:
    """Return True if raw_target_path or any intermediate directory component beneath workspace is a symlink."""
    resolved_workspace = Path(workspace_root_path).resolve()
    base_dir = Path(working_directory_path).resolve()
    candidate = Path(raw_target_path)
    cur = candidate if candidate.is_absolute() else (base_dir / candidate)
    while True:
        try:
            if cur.is_symlink():
                return True
        except OSError:
            return False
        if cur == resolved_workspace or cur == cur.parent:
            break
        cur = cur.parent
    return False


def is_protected_backup_path(workspace_root: Path, resolved_target: Path) -> bool:
    bdir = (Path(workspace_root).resolve() / PROTECTED_BACKUP_DIR_NAME).resolve()
    return resolved_target == bdir or bdir in resolved_target.parents


def _token_targets_protected_backup(workspace_root: Path, simulated_cwd: Path, token: str) -> bool:
    if PROTECTED_BACKUP_DIR_NAME in token:
        return True
    if not token or token.startswith("-"):
        return False
    try:
        candidate = Path(token)
        if not candidate.is_absolute():
            candidate = simulated_cwd / candidate
        return is_protected_backup_path(workspace_root, candidate.resolve(strict=False))
    except OSError:
        return False


def tokenize_shell_with_operators(command_text: str) -> List[str]:
    """Split shell command into tokens while keeping metacharacters (;, &&, ||, |, &, <, >, \\n) separate."""
    lexer = shlex.shlex(command_text, posix=True, punctuation_chars=";&|<>()\n")
    lexer.whitespace_split = False
    lexer.whitespace = " \t\r"
    return list(lexer)


def extract_subshell_fragments(command_text: str) -> List[str]:
    fragments: List[str] = []
    for match in _SUBSHELL_RE.finditer(command_text):
        frag = match.group(1) if match.group(1) is not None else match.group(2)
        if frag and frag.strip():
            fragments.append(frag.strip())
    return fragments


def _is_script_interpreter(executable_name: str) -> bool:
    low = executable_name.lower()
    if low in _SCRIPT_INTERPRETER_PREFIXES:
        return True
    return bool(re.fullmatch(r"python\d+(?:\.\d+)*", low))


def _check_inline_script_payload(executable_name: str, payload: str) -> Optional[str]:
    for forbidden_sub in DENIED_COMMAND_SUBSTRINGS:
        if forbidden_sub in payload:
            return f"inline {executable_name} script contains denied pattern {forbidden_sub!r}"
    for pattern in _DANGEROUS_INLINE_SCRIPT_PATTERNS:
        if pattern.search(payload):
            return f"inline {executable_name} script contains denied execution/escape primitive ({pattern.pattern})"
    for denied_exe in DENIED_SHELL_EXECUTABLES:
        if re.search(rf"(?<![A-Za-z0-9_]){re.escape(denied_exe)}(?![A-Za-z0-9_])", payload):
            return f"inline {executable_name} script references denied executable {denied_exe!r}"
    return None


def inspect_shell_command_fragment(
    command_text: str,
    workspace_root_path: Path,
    simulated_cwd: Path,
    *,
    path_confinement_enabled: bool = True,
    denied_commands_guard_enabled: bool = True,
    _depth: int = 0,
) -> Tuple[Optional[str], Path, str]:
    """Unified shell policy inspector shared by Gatekeeper and StaticVerificationGate (SEC-03/04/09, BND-01).

    Returns (denial_reason_or_None, updated_cwd, first_executable).
    Raises AgentError(E_AGENT_PATH_CONFINEMENT_VIOLATION) on path escapes when path_confinement_enabled is True.
    """
    if _depth > _MAX_SHELL_INSPECT_DEPTH:
        return "nested shell/eval recursion depth exceeded", simulated_cwd, ""

    if denied_commands_guard_enabled:
        for forbidden_sub in DENIED_COMMAND_SUBSTRINGS:
            if forbidden_sub in command_text:
                return f"command contains denied pattern {forbidden_sub!r}", simulated_cwd, ""

    try:
        tokens = tokenize_shell_with_operators(command_text)
    except ValueError as exc:
        return f"unparseable shell syntax: {exc}", simulated_cwd, ""

    if not tokens:
        return "no command tokens", simulated_cwd, ""

    first_executable = ""
    current_executable = ""
    idx = 0
    is_cmd_head = True
    expect_redirect_target = False
    while idx < len(tokens):
        token = tokens[idx]
        if token in _SHELL_SEPARATORS:
            is_cmd_head = True
            current_executable = ""
            expect_redirect_target = False
            idx += 1
            continue
        if token in _SHELL_REDIRECTORS or (token.endswith((">", "<")) and token[:-1].isdigit()):
            expect_redirect_target = True
            idx += 1
            continue
        if expect_redirect_target:
            expect_redirect_target = False
            if denied_commands_guard_enabled and _token_targets_protected_backup(workspace_root_path, simulated_cwd, token):
                return f"direct mutation of {PROTECTED_BACKUP_DIR_NAME} is denied", simulated_cwd, first_executable
            if path_confinement_enabled:
                if token.startswith("~"):
                    raise AgentError(
                        f"home-directory path {token!r} resolves outside workspace",
                        E_AGENT_PATH_CONFINEMENT_VIOLATION,
                    )
                if token != "/dev/null":
                    resolve_confined_path(workspace_root_path, simulated_cwd, token)
            idx += 1
            continue
        if is_cmd_head:
            if _ENV_ASSIGN_RE.match(token):
                _, _, rhs = token.partition("=")
                if path_confinement_enabled:
                    if rhs.startswith("~"):
                        raise AgentError(
                            f"home-directory path {rhs!r} resolves outside workspace",
                            E_AGENT_PATH_CONFINEMENT_VIOLATION,
                        )
                    if rhs.startswith("/") or ".." in Path(rhs).parts:
                        resolve_confined_path(workspace_root_path, simulated_cwd, rhs)
                idx += 1
                continue
            executable_name = Path(token).name
            current_executable = executable_name
            if not first_executable:
                first_executable = executable_name
            if denied_commands_guard_enabled and executable_name in DENIED_SHELL_EXECUTABLES:
                return f"executable {executable_name!r} is on the deny-list", simulated_cwd, first_executable
            if executable_name == "eval" and denied_commands_guard_enabled:
                # Collect remaining tokens until separator and recursively inspect
                eval_parts: List[str] = []
                j = idx + 1
                while j < len(tokens) and tokens[j] not in _SHELL_SEPARATORS:
                    eval_parts.append(tokens[j])
                    j += 1
                if eval_parts:
                    sub_reason, simulated_cwd, _ = inspect_shell_command_fragment(
                        " ".join(eval_parts),
                        workspace_root_path,
                        simulated_cwd,
                        path_confinement_enabled=path_confinement_enabled,
                        denied_commands_guard_enabled=denied_commands_guard_enabled,
                        _depth=_depth + 1,
                    )
                    if sub_reason is not None:
                        return f"nested eval denied: {sub_reason}", simulated_cwd, first_executable
                idx = j
                continue
            if executable_name in _TRANSPARENT_WRAPPERS:
                idx += 1
                value_flags = _PER_WRAPPER_VALUE_FLAGS.get(executable_name, frozenset())
                while idx < len(tokens) and tokens[idx] not in _SHELL_SEPARATORS:
                    nxt = tokens[idx]
                    if nxt == "--":
                        idx += 1
                        break
                    if executable_name == "env" and nxt in ("-S", "--split-string"):
                        if idx + 1 < len(tokens):
                            split_arg = tokens[idx + 1]
                            sub_reason, simulated_cwd, sub_exe = inspect_shell_command_fragment(
                                split_arg,
                                workspace_root_path,
                                simulated_cwd,
                                path_confinement_enabled=path_confinement_enabled,
                                denied_commands_guard_enabled=denied_commands_guard_enabled,
                                _depth=_depth + 1,
                            )
                            if sub_reason is not None:
                                return sub_reason, simulated_cwd, first_executable or sub_exe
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
                if path_confinement_enabled:
                    if idx + 1 >= len(tokens) or tokens[idx + 1] in _SHELL_SEPARATORS:
                        raise AgentError("bare 'cd' escapes workspace to HOME", E_AGENT_PATH_CONFINEMENT_VIOLATION)
                    target_dir = tokens[idx + 1]
                    if target_dir == "-" or target_dir.startswith("~"):
                        raise AgentError(
                            f"cd target {target_dir!r} escapes workspace confinement",
                            E_AGENT_PATH_CONFINEMENT_VIOLATION,
                        )
                    simulated_cwd = resolve_confined_path(workspace_root_path, simulated_cwd, target_dir)
                idx += 2
                continue
            idx += 1
            continue

        # Nested shell interpreter payload check: e.g. bash -c 'sudo ...', sh -lc 'dd ...'
        if (
            denied_commands_guard_enabled
            and current_executable in _NESTED_SHELL_EXECUTABLES
            and token.startswith("-")
            and not token.startswith("--")
            and "c" in token[1:]
        ):
            if idx + 1 < len(tokens) and tokens[idx + 1] not in _SHELL_SEPARATORS:
                nested_payload = tokens[idx + 1]
                sub_reason, simulated_cwd, _ = inspect_shell_command_fragment(
                    nested_payload,
                    workspace_root_path,
                    simulated_cwd,
                    path_confinement_enabled=path_confinement_enabled,
                    denied_commands_guard_enabled=denied_commands_guard_enabled,
                    _depth=_depth + 1,
                )
                if sub_reason is not None:
                    return f"nested {current_executable} -c denied: {sub_reason}", simulated_cwd, first_executable
                for sub_frag in extract_subshell_fragments(nested_payload):
                    frag_reason, _, _ = inspect_shell_command_fragment(
                        sub_frag,
                        workspace_root_path,
                        simulated_cwd,
                        path_confinement_enabled=path_confinement_enabled,
                        denied_commands_guard_enabled=denied_commands_guard_enabled,
                        _depth=_depth + 1,
                    )
                    if frag_reason is not None:
                        return f"nested {current_executable} subshell denied: {frag_reason}", simulated_cwd, first_executable
                idx += 2
                continue

        # Inline script interpreter payload check: e.g. python3 -c 'import os; os.system(...)'
        if (
            denied_commands_guard_enabled
            and _is_script_interpreter(current_executable)
            and token in ("-c", "-e", "--eval", "-r")
        ):
            if idx + 1 < len(tokens) and tokens[idx + 1] not in _SHELL_SEPARATORS:
                script_payload = tokens[idx + 1]
                script_reason = _check_inline_script_payload(current_executable, script_payload)
                if script_reason is not None:
                    return script_reason, simulated_cwd, first_executable
                idx += 2
                continue

        # Protected backup directory check for non-read-only commands (SEC-09)
        if (
            denied_commands_guard_enabled
            and current_executable not in READ_ONLY_SHELL_COMMANDS
            and _token_targets_protected_backup(workspace_root_path, simulated_cwd, token)
        ):
            return f"direct mutation of {PROTECTED_BACKUP_DIR_NAME} is denied", simulated_cwd, first_executable

        if path_confinement_enabled:
            check_tokens = [token]
            if "=" in token and not token.startswith("-"):
                _, _, rhs = token.partition("=")
                if rhs:
                    check_tokens.append(rhs)
            for ctok in check_tokens:
                if ctok.startswith("~"):
                    raise AgentError(
                        f"home-directory path {ctok!r} resolves outside workspace",
                        E_AGENT_PATH_CONFINEMENT_VIOLATION,
                    )
                if ctok.startswith("/") or ".." in Path(ctok).parts:
                    resolve_confined_path(workspace_root_path, simulated_cwd, ctok)
                elif not ctok.startswith("-"):
                    try:
                        if path_has_symlink_component(workspace_root_path, simulated_cwd, ctok):
                            resolve_confined_path(workspace_root_path, simulated_cwd, ctok)
                    except OSError as exc:
                        _LOGGER.debug("relative symlink check skipped for %r: %s", ctok, exc)
            idx += 1
            continue
        if False:
            if token.startswith("~"):
                raise AgentError(
                    f"home-directory path {token!r} resolves outside workspace",
                    E_AGENT_PATH_CONFINEMENT_VIOLATION,
                )
            if token.startswith("/") or ".." in Path(token).parts:
                resolve_confined_path(workspace_root_path, simulated_cwd, token)
            elif not token.startswith("-"):
                try:
                    if path_has_symlink_component(workspace_root_path, simulated_cwd, token):
                        resolve_confined_path(workspace_root_path, simulated_cwd, token)
                except OSError as exc:
                    _LOGGER.debug("relative symlink check skipped for %r: %s", token, exc)
        idx += 1

    return None, simulated_cwd, first_executable
