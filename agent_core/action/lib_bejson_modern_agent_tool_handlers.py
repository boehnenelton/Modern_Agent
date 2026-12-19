"""
lib_bejson_modern_agent_tool_handlers.py | Cohesive per-tool execution handlers and TOOL_HANDLERS dispatch table for all 34 built-in tools | 10110 | 2026-12-19 | Elton Boehnen - boehnenelton2024@gmail.com - boehnenelton2024.pages.dev - github.com/boehnenelton | 128c8774-7b5b-4b67-858d-8d4ac2941f9b
"""
from dataclasses import dataclass
from collections import deque
from datetime import datetime, timezone
import ast
import difflib
import fnmatch
import hashlib
import math
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Tuple

from agent_core.action.lib_bejson_modern_agent_bejson_tools import (
    add_bejson_field,
    append_bejson_row,
    create_bejson_file,
    delete_bejson_row,
    inspect_bejson_fields,
    project_bejson_columns,
    set_bejson_cell_value,
    validate_bejson_add_field,
    validate_bejson_cell_update,
    validate_bejson_create,
    validate_bejson_delete_row,
    validate_bejson_file,
    validate_bejson_row_append,
)
from agent_core.action.lib_bejson_modern_agent_env_scrub import scrub_environment
from agent_core.action.lib_bejson_modern_agent_gatekeeper import resolve_confined_path
from agent_core.action.lib_bejson_modern_agent_session_checklist import (
    checklist_add,
    checklist_check,
    checklist_create,
    checklist_view,
)
from agent_core.action.lib_bejson_modern_agent_workspace_backup import (
    BACKUP_DIR_NAME,
    compute_diff_against_latest_backup,
    create_checkpoint,
    list_backups,
    restore_backup_or_checkpoint,
    snapshot_before_write,
)
from agent_core.lib_bejson_modern_agent_errors import E_AGENT_UNKNOWN_TOOL, AgentError
from agent_core.spi.lib_bejson_modern_agent_interfaces import (
    ActionRequest, AtomicWriterInterface, AuthorizationDecision,
    ContainmentInterface, GatekeeperInterface, ProcessRequest,
    ProcessSupervisorInterface, ToolDeclaration, ToolExecutionResult,
    ToolExecutorInterface,
)

_SKIP_SEARCH_DIRS = frozenset({".git", "__pycache__", ".pytest_cache", BACKUP_DIR_NAME})
_MAX_SEARCH_OUTPUT_BYTES = 65536
_MAX_FIND_RESULTS = 200
_MAX_FUZZY_SCAN_ENTRIES = 5000
_MAX_FUZZY_RESULTS = 100
_MAX_TREE_DEPTH = 6
_MAX_TREE_ENTRIES = 300
_MAX_READ_FILE_BYTES = 2 * 1024 * 1024
_MAX_WRITE_FILE_BYTES = 5 * 1024 * 1024
_MAX_SEARCH_FILE_BYTES = 2 * 1024 * 1024
_MAX_COPY_FILE_BYTES = 10 * 1024 * 1024
_MAX_INFO_HASH_BYTES = 10 * 1024 * 1024
_MAX_REGEX_LENGTH = 256
_MAX_TAIL_LINES = 500
_MAX_TAIL_OUTPUT_BYTES = 65536
_MAX_COUNT_MATCH_FILES = 1000
_MAX_SYNTAX_FILES = 500

VERSION = 10110


@dataclass(frozen=True)
class ToolExecutionContext:
    action_request: ActionRequest
    decision: AuthorizationDecision
    environment: Mapping[str, str]
    started_monotonic: float
    gatekeeper: GatekeeperInterface
    containment: ContainmentInterface
    process_supervisor: ProcessSupervisorInterface
    atomic_writer: AtomicWriterInterface
    default_command_timeout_seconds: float

    @property
    def args(self) -> Mapping[str, Any]:
        return self.action_request.tool_call.arguments

    @property
    def ws_root(self) -> Path:
        return self.action_request.workspace_root_path

    @property
    def cwd_path(self) -> Path:
        return self.action_request.working_directory_path

    @property
    def is_dry_run(self) -> bool:
        return bool(getattr(self.gatekeeper, "dry_run_mode", False))

    def elapsed_ms(self) -> int:
        return int((time.monotonic() - self.started_monotonic) * 1000)


def _parse_int_arg(args: Mapping[str, Any], key: str, default: Optional[int] = None) -> Tuple[bool, Optional[int], str]:
    raw = args.get(key)
    if raw is None or raw == "":
        return True, default, ""
    if isinstance(raw, bool):
        return False, None, f"error: {key} must be an integer, got boolean"
    try:
        return True, int(raw), ""
    except (TypeError, ValueError):
        return False, None, f"error: invalid integer for {key}: {raw!r}"


def _parse_bool_arg(args: Mapping[str, Any], key: str, default: bool) -> bool:
    raw = args.get(key)
    if raw is None:
        return default
    if isinstance(raw, bool):
        return raw
    s = str(raw).strip().lower()
    if s in ("true", "1", "yes", "on"):
        return True
    if s in ("false", "0", "no", "off", ""):
        return False
    return default


def _raw_candidate_path(cwd_path: Path, raw_arg: str) -> Path:
    p = Path(raw_arg)
    return p if p.is_absolute() else (cwd_path / p)


def _is_ordered_subsequence(needle: str, haystack: str) -> bool:
    it = iter(haystack)
    return all(ch in it for ch in needle)


def _fuzzy_score_path(query: str, rel_path: str, basename: str) -> float:
    """Compute a deterministic relevance score in [0.0, 1.0+] for fuzzy filename matching."""
    q = query.strip().lower()
    if not q:
        return 0.0
    b_low = basename.lower()
    r_low = rel_path.lower()
    if b_low == q or r_low == q:
        return 1.0
    if b_low.startswith(q):
        return 0.95
    if q in b_low:
        return 0.88 + 0.05 * (len(q) / max(1, len(b_low)))
    if q in r_low:
        return 0.80 + 0.05 * (len(q) / max(1, len(r_low)))
    tokens = [t for t in re.split(r"[\s_/\\.\-]+", q) if t]
    if len(tokens) > 1 and all(t in r_low for t in tokens):
        in_base = sum(1 for t in tokens if t in b_low)
        return 0.72 + 0.06 * (in_base / len(tokens))
    q_compact = "".join(tokens)
    if q_compact and _is_ordered_subsequence(q_compact, b_low):
        ratio = difflib.SequenceMatcher(None, q_compact, b_low).ratio()
        return 0.55 + 0.15 * ratio
    if q_compact and _is_ordered_subsequence(q_compact, r_low):
        ratio = difflib.SequenceMatcher(None, q_compact, r_low).ratio()
        return 0.40 + 0.12 * ratio
    ratio_b = difflib.SequenceMatcher(None, q, b_low).ratio()
    if ratio_b >= 0.58:
        return 0.35 * ratio_b
    return 0.0


def verify_python_syntax_path(ws_root: Path, base: Path) -> Tuple[bool, str]:
    """Shared zero-execution ast.parse syntax check for tool_executor and /syntax slash command."""
    if not base.exists():
        return False, f"error: path not found: {base.name}"
    ws_resolved = ws_root.resolve()
    py_files: List[Path] = []
    single_file_mode = base.is_file()
    if single_file_mode:
        py_files = [base]
    else:
        for fp in sorted(base.rglob("*.py")):
            if fp.is_symlink() or not fp.is_file():
                continue
            if any(part in _SKIP_SEARCH_DIRS for part in fp.relative_to(base).parts):
                continue
            py_files.append(fp)
            if len(py_files) >= _MAX_SYNTAX_FILES:
                break
    if not py_files:
        return True, "no Python files found"
    errors_list: List[str] = []
    checked = 0
    skipped_oversized = 0
    for fp in py_files:
        rel = fp.resolve().relative_to(ws_resolved).as_posix()
        try:
            fsize = fp.stat().st_size
            if fsize > _MAX_READ_FILE_BYTES:
                if single_file_mode:
                    return False, f"error: {rel} ({fsize} bytes) exceeds {_MAX_READ_FILE_BYTES} byte syntax check cap"
                skipped_oversized += 1
                continue
            src_text = fp.read_text(encoding="utf-8", errors="replace")
            ast.parse(src_text, filename=fp.name)
            checked += 1
        except SyntaxError as exc:
            checked += 1
            errors_list.append(f"{rel}:{exc.lineno or 0}:{exc.offset or 0}: {exc.msg}")
        except (ValueError, RecursionError) as exc:
            checked += 1
            errors_list.append(f"{rel}: parse error ({type(exc).__name__}): {exc}")
        except OSError as exc:
            errors_list.append(f"{rel}: OSError: {exc}")
    if errors_list:
        return False, f"SYNTAX ERRORS ({len(errors_list)}/{checked} files):\n" + "\n".join(errors_list[:50])
    note = f" ({skipped_oversized} oversized skipped)" if skipped_oversized else ""
    return True, f"OK: {checked} Python file(s) passed syntax check{note}"


_MIN_BASH_TIMEOUT_SECONDS = 0.1
_MAX_BASH_TIMEOUT_SECONDS = 300.0
_MAX_CAPTURED_ENV_VARS = 256
_MAX_CAPTURED_ENV_VALUE_BYTES = 8192


def _parse_clamped_timeout(raw_value: Any, default_seconds: float) -> Tuple[bool, float, str]:
    if raw_value is None or raw_value == "":
        val = float(default_seconds)
    elif isinstance(raw_value, bool):
        return False, 0.0, "error: timeout_seconds must be a finite number, got boolean"
    else:
        try:
            val = float(raw_value)
        except (TypeError, ValueError):
            return False, 0.0, f"error: invalid timeout_seconds: {raw_value!r}"
    if not math.isfinite(val):
        return False, 0.0, f"error: timeout_seconds must be finite, got {raw_value!r}"
    clamped = max(_MIN_BASH_TIMEOUT_SECONDS, min(_MAX_BASH_TIMEOUT_SECONDS, val))
    return True, clamped, ""


def _sanitize_captured_environment(raw_env: Mapping[str, str]) -> Dict[str, str]:
    scrubbed = scrub_environment(raw_env)
    bounded: Dict[str, str] = {}
    for k, v in scrubbed.items():
        if len(bounded) >= _MAX_CAPTURED_ENV_VARS:
            break
        v_str = str(v)
        if len(v_str.encode("utf-8", errors="replace")) > _MAX_CAPTURED_ENV_VALUE_BYTES:
            continue
        bounded[str(k)] = v_str
    return bounded


async def _handle_bash(ctx: ToolExecutionContext) -> ToolExecutionResult:
    args = ctx.args
    ws_root = ctx.ws_root
    cwd_path = ctx.cwd_path
    action_request = ctx.action_request
    decision = ctx.decision
    environment = ctx.environment
    command_text = str(args.get("command", ""))
    ok_t, timeout_sec, err_t = _parse_clamped_timeout(args.get("timeout_seconds"), ctx.default_command_timeout_seconds)
    if not ok_t:
        return ToolExecutionResult(output_text=err_t, exit_code=1, duration_ms=ctx.elapsed_ms())
    if ctx.is_dry_run:
        return ToolExecutionResult(output_text=f"[DRY-RUN] bash: {command_text}", exit_code=0, duration_ms=ctx.elapsed_ms())
    raw_process_request = ProcessRequest(
        command_text=command_text,
        working_directory_path=cwd_path,
        environment=dict(environment),
        timeout_seconds=timeout_sec,
        session_uuid=action_request.session_uuid,
        intent_uuid=decision.decision_identifier,
    )
    contained_request = ctx.containment.contain(raw_process_request)
    process_result = await ctx.process_supervisor.run(contained_request)
    combined_output = process_result.stdout_bytes.decode("utf-8", errors="replace")
    if process_result.stderr_bytes:
        stderr_text = process_result.stderr_bytes.decode("utf-8", errors="replace")
        combined_output = f"{combined_output}\n[stderr]\n{stderr_text}" if combined_output else f"[stderr]\n{stderr_text}"
    new_cwd = None
    new_env = None
    if process_result.probe_state.captured:
        if process_result.probe_state.working_directory_path:
            try:
                new_cwd = resolve_confined_path(ws_root, cwd_path, process_result.probe_state.working_directory_path)
            except AgentError:
                new_cwd = cwd_path
        new_env = _sanitize_captured_environment(process_result.probe_state.environment)
    return ToolExecutionResult(
        output_text=combined_output,
        exit_code=process_result.exit_code,
        duration_ms=ctx.elapsed_ms(),
        new_working_directory_path=new_cwd,
        new_environment=new_env,
        warning_codes=process_result.warning_codes,
    )

def _handle_read_file(ctx: ToolExecutionContext) -> ToolExecutionResult:
    args = ctx.args
    ws_root = ctx.ws_root
    cwd_path = ctx.cwd_path
    action_request = ctx.action_request
    decision = ctx.decision
    environment = ctx.environment
    target = resolve_confined_path(ws_root, cwd_path, str(args.get("path", "")))
    if not target.is_file():
        return ToolExecutionResult(output_text=f"error: file not found: {target.name}", exit_code=1, duration_ms=ctx.elapsed_ms())
    ok_s, s_val, err_s = _parse_int_arg(args, "start_line", None)
    if not ok_s:
        return ToolExecutionResult(output_text=err_s, exit_code=1, duration_ms=ctx.elapsed_ms())
    ok_e, e_val, err_e = _parse_int_arg(args, "end_line", None)
    if not ok_e:
        return ToolExecutionResult(output_text=err_e, exit_code=1, duration_ms=ctx.elapsed_ms())
    try:
        file_size = target.stat().st_size
    except OSError as exc:
        return ToolExecutionResult(output_text=f"error: cannot stat {target.name}: {exc}", exit_code=1, duration_ms=ctx.elapsed_ms())
    if s_val is not None or e_val is not None:
        s_idx = max(1, s_val) if s_val is not None else 1
        e_idx = e_val if e_val is not None else (s_idx + 500)
        if e_idx < s_idx:
            return ToolExecutionResult(output_text="", exit_code=0, duration_ms=ctx.elapsed_ms())
        sliced: List[str] = []
        out_bytes = 0
        with target.open("r", encoding="utf-8", errors="replace") as fh:
            for ln, raw_line in enumerate(fh, start=1):
                if ln < s_idx:
                    continue
                if ln > e_idx:
                    break
                entry = f"{ln}: {raw_line.rstrip(chr(10)).rstrip(chr(13))}"
                out_bytes += len(entry.encode("utf-8")) + 1
                if out_bytes > _MAX_READ_FILE_BYTES:
                    sliced.append("... (output capped)")
                    break
                sliced.append(entry)
        return ToolExecutionResult(output_text="\n".join(sliced), exit_code=0, duration_ms=ctx.elapsed_ms())
    if file_size > _MAX_READ_FILE_BYTES:
        return ToolExecutionResult(
            output_text=f"error: file {target.name} ({file_size} bytes) exceeds {_MAX_READ_FILE_BYTES} byte cap; pass start_line/end_line",
            exit_code=1,
            duration_ms=ctx.elapsed_ms(),
        )
    text = target.read_text(encoding="utf-8", errors="replace")
    return ToolExecutionResult(output_text=text, exit_code=0, duration_ms=ctx.elapsed_ms())

def _handle_read_tail(ctx: ToolExecutionContext) -> ToolExecutionResult:
    args = ctx.args
    ws_root = ctx.ws_root
    cwd_path = ctx.cwd_path
    action_request = ctx.action_request
    decision = ctx.decision
    environment = ctx.environment
    target = resolve_confined_path(ws_root, cwd_path, str(args.get("path", "")))
    if not target.is_file():
        return ToolExecutionResult(output_text=f"error: file not found: {target.name}", exit_code=1, duration_ms=ctx.elapsed_ms())
    ok_n, n_val, err_n = _parse_int_arg(args, "lines", 40)
    if not ok_n or n_val is None:
        return ToolExecutionResult(output_text=err_n, exit_code=1, duration_ms=ctx.elapsed_ms())
    count = max(1, min(_MAX_TAIL_LINES, n_val))
    try:
        file_size = target.stat().st_size
    except OSError as exc:
        return ToolExecutionResult(output_text=f"error: cannot stat {target.name}: {exc}", exit_code=1, duration_ms=ctx.elapsed_ms())
    out_lines: List[str] = []
    if file_size <= _MAX_READ_FILE_BYTES:
        buf: deque[Tuple[int, str]] = deque(maxlen=count)
        with target.open("r", encoding="utf-8", errors="replace") as fh:
            for ln, raw_line in enumerate(fh, start=1):
                buf.append((ln, raw_line.rstrip("\r\n")))
        out_lines = [f"{ln}: {text}" for ln, text in buf]
    else:
        with target.open("rb") as fh:
            fh.seek(max(0, file_size - _MAX_READ_FILE_BYTES))
            chunk = fh.read(_MAX_READ_FILE_BYTES)
        decoded = chunk.decode("utf-8", errors="replace").splitlines()
        tail_slice = decoded[-count:]
        out_lines = [f"tail[{idx + 1}]: {text}" for idx, text in enumerate(tail_slice)]
    capped: List[str] = []
    total_b = 0
    for entry in out_lines:
        b_len = len(entry.encode("utf-8")) + 1
        if total_b + b_len > _MAX_TAIL_OUTPUT_BYTES:
            remaining = max(0, _MAX_TAIL_OUTPUT_BYTES - total_b)
            if remaining > 32:
                capped.append(entry[: remaining - 20] + "... (output capped)")
            else:
                capped.append("... (output capped)")
            break
        capped.append(entry)
        total_b += b_len
    return ToolExecutionResult(output_text="\n".join(capped), exit_code=0, duration_ms=ctx.elapsed_ms())

def _handle_file_info(ctx: ToolExecutionContext) -> ToolExecutionResult:
    args = ctx.args
    ws_root = ctx.ws_root
    cwd_path = ctx.cwd_path
    action_request = ctx.action_request
    decision = ctx.decision
    environment = ctx.environment
    raw_path_arg = str(args.get("path", "."))
    raw_cand = _raw_candidate_path(cwd_path, raw_path_arg)
    is_sym = raw_cand.is_symlink()
    target = resolve_confined_path(ws_root, cwd_path, raw_path_arg)
    if not target.exists():
        return ToolExecutionResult(output_text=f"error: path not found: {target.name}", exit_code=1, duration_ms=ctx.elapsed_ms())
    try:
        st = target.stat()
    except OSError as exc:
        return ToolExecutionResult(output_text=f"error: cannot stat {target.name}: {exc}", exit_code=1, duration_ms=ctx.elapsed_ms())
    mtime_utc = datetime.fromtimestamp(st.st_mtime, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    rel = target.relative_to(ws_root.resolve()).as_posix()
    kind = "symlink" if is_sym else ("directory" if target.is_dir() else "file")
    lines_info = [
        f"Path: {rel}",
        f"Kind: {kind}",
        f"Bytes: {st.st_size}",
        f"Modified_UTC: {mtime_utc}",
    ]
    if target.is_file() and st.st_size <= _MAX_INFO_HASH_BYTES:
        try:
            raw_bytes = target.read_bytes()
            sha = hashlib.sha256(raw_bytes).hexdigest()
            line_count = raw_bytes.count(b"\n") + (1 if raw_bytes and not raw_bytes.endswith(b"\n") else 0)
            lines_info.append(f"Lines: {line_count}")
            lines_info.append(f"SHA256: {sha}")
        except OSError as exc:
            lines_info.append(f"ReadError: {exc}")
    return ToolExecutionResult(output_text="\n".join(lines_info), exit_code=0, duration_ms=ctx.elapsed_ms())

def _handle_write_file(ctx: ToolExecutionContext) -> ToolExecutionResult:
    args = ctx.args
    ws_root = ctx.ws_root
    cwd_path = ctx.cwd_path
    action_request = ctx.action_request
    decision = ctx.decision
    environment = ctx.environment
    raw_path_arg = str(args.get("path", ""))
    if _raw_candidate_path(cwd_path, raw_path_arg).is_symlink():
        return ToolExecutionResult(output_text="error: refusing to write to symlink target directly", exit_code=1, duration_ms=ctx.elapsed_ms())
    target = resolve_confined_path(ws_root, cwd_path, raw_path_arg)
    content_bytes = str(args.get("content", "")).encode("utf-8")
    if len(content_bytes) > _MAX_WRITE_FILE_BYTES:
        return ToolExecutionResult(
            output_text=f"error: write_file payload ({len(content_bytes)} bytes) exceeds {_MAX_WRITE_FILE_BYTES} byte cap",
            exit_code=1,
            duration_ms=ctx.elapsed_ms(),
        )
    if ctx.is_dry_run:
        return ToolExecutionResult(output_text=f"[DRY-RUN] write_file: {len(content_bytes)} bytes -> {target.name}", exit_code=0, duration_ms=ctx.elapsed_ms())
    backup_id = snapshot_before_write(ws_root, target, "write_file", ctx.atomic_writer)
    ctx.atomic_writer.replace_content(target, content_bytes)
    suffix = f" (backup={backup_id})" if backup_id else ""
    return ToolExecutionResult(output_text=f"wrote {len(content_bytes)} bytes to {target.name}{suffix}", exit_code=0, duration_ms=ctx.elapsed_ms())

def _handle_append_file(ctx: ToolExecutionContext) -> ToolExecutionResult:
    args = ctx.args
    ws_root = ctx.ws_root
    cwd_path = ctx.cwd_path
    action_request = ctx.action_request
    decision = ctx.decision
    environment = ctx.environment
    raw_path_arg = str(args.get("path", ""))
    if _raw_candidate_path(cwd_path, raw_path_arg).is_symlink():
        return ToolExecutionResult(output_text="error: refusing to append to symlink target directly", exit_code=1, duration_ms=ctx.elapsed_ms())
    target = resolve_confined_path(ws_root, cwd_path, raw_path_arg)
    if target.exists() and target.is_dir():
        return ToolExecutionResult(output_text=f"error: target is a directory: {target.name}", exit_code=1, duration_ms=ctx.elapsed_ms())
    append_bytes = str(args.get("content", "")).encode("utf-8")
    if len(append_bytes) > _MAX_READ_FILE_BYTES:
        return ToolExecutionResult(
            output_text=f"error: append_file payload ({len(append_bytes)} bytes) exceeds {_MAX_READ_FILE_BYTES} byte append cap",
            exit_code=1,
            duration_ms=ctx.elapsed_ms(),
        )
    existing_bytes = b""
    if target.is_file():
        try:
            cur_size = target.stat().st_size
        except OSError as exc:
            return ToolExecutionResult(output_text=f"error: cannot stat {target.name}: {exc}", exit_code=1, duration_ms=ctx.elapsed_ms())
        if cur_size + len(append_bytes) > _MAX_WRITE_FILE_BYTES:
            return ToolExecutionResult(
                output_text=f"error: combined file size ({cur_size + len(append_bytes)} bytes) exceeds {_MAX_WRITE_FILE_BYTES} byte cap",
                exit_code=1,
                duration_ms=ctx.elapsed_ms(),
            )
        existing_bytes = target.read_bytes()
    if ctx.is_dry_run:
        return ToolExecutionResult(
            output_text=f"[DRY-RUN] append_file: +{len(append_bytes)} bytes -> {target.name}",
            exit_code=0,
            duration_ms=ctx.elapsed_ms(),
        )
    backup_id = snapshot_before_write(ws_root, target, "append_file", ctx.atomic_writer) if target.is_file() else None
    target.parent.mkdir(parents=True, exist_ok=True)
    ctx.atomic_writer.replace_content(target, existing_bytes + append_bytes)
    suffix = f" (backup={backup_id})" if backup_id else ""
    return ToolExecutionResult(
        output_text=f"appended {len(append_bytes)} bytes to {target.name}{suffix}",
        exit_code=0,
        duration_ms=ctx.elapsed_ms(),
    )

def _handle_edit_file(ctx: ToolExecutionContext) -> ToolExecutionResult:
    args = ctx.args
    ws_root = ctx.ws_root
    cwd_path = ctx.cwd_path
    action_request = ctx.action_request
    decision = ctx.decision
    environment = ctx.environment
    raw_path_arg = str(args.get("path", ""))
    if _raw_candidate_path(cwd_path, raw_path_arg).is_symlink():
        return ToolExecutionResult(output_text="error: refusing to edit symlink target directly", exit_code=1, duration_ms=ctx.elapsed_ms())
    target = resolve_confined_path(ws_root, cwd_path, raw_path_arg)
    if not target.is_file():
        return ToolExecutionResult(output_text=f"error: file not found: {target.name}", exit_code=1, duration_ms=ctx.elapsed_ms())
    try:
        if target.stat().st_size > _MAX_READ_FILE_BYTES:
            return ToolExecutionResult(
                output_text=f"error: file {target.name} exceeds {_MAX_READ_FILE_BYTES} byte edit cap",
                exit_code=1,
                duration_ms=ctx.elapsed_ms(),
            )
    except OSError as exc:
        return ToolExecutionResult(output_text=f"error: cannot stat {target.name}: {exc}", exit_code=1, duration_ms=ctx.elapsed_ms())
    old_text = str(args.get("old_text", ""))
    new_text = str(args.get("new_text", ""))
    replace_all = _parse_bool_arg(args, "replace_all", False)
    if not old_text:
        return ToolExecutionResult(output_text="error: old_text cannot be empty", exit_code=1, duration_ms=ctx.elapsed_ms())
    original = target.read_text(encoding="utf-8", errors="replace")
    occurrences = original.count(old_text)
    if occurrences == 0:
        return ToolExecutionResult(output_text=f"error: old_text not found in {target.name}", exit_code=1, duration_ms=ctx.elapsed_ms())
    if occurrences > 1 and not replace_all:
        return ToolExecutionResult(
            output_text=f"error: old_text matched {occurrences} times in {target.name}; narrow context or set replace_all=true",
            exit_code=1,
            duration_ms=ctx.elapsed_ms(),
        )
    if ctx.is_dry_run:
        return ToolExecutionResult(output_text=f"[DRY-RUN] edit_file: {occurrences} replacement(s) in {target.name}", exit_code=0, duration_ms=ctx.elapsed_ms())
    backup_id = snapshot_before_write(ws_root, target, "edit_file", ctx.atomic_writer)
    updated = original.replace(old_text, new_text) if replace_all else original.replace(old_text, new_text, 1)
    ctx.atomic_writer.replace_content(target, updated.encode("utf-8"))
    count_applied = occurrences if replace_all else 1
    return ToolExecutionResult(
        output_text=f"edited {target.name} ({count_applied} replacement(s), backup={backup_id})",
        exit_code=0,
        duration_ms=ctx.elapsed_ms(),
    )

def _handle_copy_file(ctx: ToolExecutionContext) -> ToolExecutionResult:
    args = ctx.args
    ws_root = ctx.ws_root
    cwd_path = ctx.cwd_path
    action_request = ctx.action_request
    decision = ctx.decision
    environment = ctx.environment
    raw_src = str(args.get("source", ""))
    raw_dst = str(args.get("destination", ""))
    if _raw_candidate_path(cwd_path, raw_src).is_symlink() or _raw_candidate_path(cwd_path, raw_dst).is_symlink():
        return ToolExecutionResult(output_text="error: refusing to copy symlink source or destination directly", exit_code=1, duration_ms=ctx.elapsed_ms())
    src = resolve_confined_path(ws_root, cwd_path, raw_src)
    dst = resolve_confined_path(ws_root, cwd_path, raw_dst)
    if not src.is_file():
        return ToolExecutionResult(output_text=f"error: source file not found: {src.name}", exit_code=1, duration_ms=ctx.elapsed_ms())
    if src == dst:
        return ToolExecutionResult(output_text="error: source and destination are the same path", exit_code=1, duration_ms=ctx.elapsed_ms())
    if dst.exists() and dst.is_dir():
        return ToolExecutionResult(output_text=f"error: destination is a directory: {dst.name}", exit_code=1, duration_ms=ctx.elapsed_ms())
    overwrite = _parse_bool_arg(args, "overwrite", False)
    if dst.exists() and not overwrite:
        return ToolExecutionResult(output_text=f"error: destination already exists: {dst.name}; set overwrite=true", exit_code=1, duration_ms=ctx.elapsed_ms())
    try:
        src_size = src.stat().st_size
    except OSError as exc:
        return ToolExecutionResult(output_text=f"error: cannot stat {src.name}: {exc}", exit_code=1, duration_ms=ctx.elapsed_ms())
    if src_size > _MAX_COPY_FILE_BYTES:
        return ToolExecutionResult(
            output_text=f"error: source file {src.name} ({src_size} bytes) exceeds {_MAX_COPY_FILE_BYTES} byte copy cap",
            exit_code=1,
            duration_ms=ctx.elapsed_ms(),
        )
    if ctx.is_dry_run:
        return ToolExecutionResult(output_text=f"[DRY-RUN] copy_file: {src.name} -> {dst.name}", exit_code=0, duration_ms=ctx.elapsed_ms())
    backup_id = snapshot_before_write(ws_root, dst, "copy_file", ctx.atomic_writer) if dst.is_file() else None
    dst.parent.mkdir(parents=True, exist_ok=True)
    ctx.atomic_writer.replace_content(dst, src.read_bytes())
    suffix = f" (backup={backup_id})" if backup_id else ""
    return ToolExecutionResult(output_text=f"copied {src.name} -> {dst.name} ({src_size} bytes){suffix}", exit_code=0, duration_ms=ctx.elapsed_ms())

def _handle_move_file(ctx: ToolExecutionContext) -> ToolExecutionResult:
    args = ctx.args
    ws_root = ctx.ws_root
    cwd_path = ctx.cwd_path
    action_request = ctx.action_request
    decision = ctx.decision
    environment = ctx.environment
    raw_src = str(args.get("source", ""))
    raw_dst = str(args.get("destination", ""))
    if _raw_candidate_path(cwd_path, raw_src).is_symlink() or _raw_candidate_path(cwd_path, raw_dst).is_symlink():
        return ToolExecutionResult(output_text="error: refusing to move symlink source or destination directly", exit_code=1, duration_ms=ctx.elapsed_ms())
    src = resolve_confined_path(ws_root, cwd_path, raw_src)
    dst = resolve_confined_path(ws_root, cwd_path, raw_dst)
    if not src.is_file():
        return ToolExecutionResult(output_text=f"error: source file not found: {src.name}", exit_code=1, duration_ms=ctx.elapsed_ms())
    if src == dst:
        return ToolExecutionResult(output_text="error: source and destination are the same path", exit_code=1, duration_ms=ctx.elapsed_ms())
    if dst.exists() and dst.is_dir():
        return ToolExecutionResult(output_text=f"error: destination is a directory: {dst.name}", exit_code=1, duration_ms=ctx.elapsed_ms())
    overwrite = _parse_bool_arg(args, "overwrite", False)
    if dst.exists() and not overwrite:
        return ToolExecutionResult(output_text=f"error: destination already exists: {dst.name}; set overwrite=true", exit_code=1, duration_ms=ctx.elapsed_ms())
    if ctx.is_dry_run:
        return ToolExecutionResult(output_text=f"[DRY-RUN] move_file: {src.name} -> {dst.name}", exit_code=0, duration_ms=ctx.elapsed_ms())
    src_bak = snapshot_before_write(ws_root, src, "move_file", ctx.atomic_writer)
    dst_bak = snapshot_before_write(ws_root, dst, "move_file", ctx.atomic_writer) if dst.is_file() else None
    try:
        dst.parent.mkdir(parents=True, exist_ok=True)
        src.replace(dst)
    except OSError as exc:
        return ToolExecutionResult(output_text=f"error: move_file failed: {exc}", exit_code=1, duration_ms=ctx.elapsed_ms())
    baks = [b for b in (src_bak, dst_bak) if b]
    suffix = f" (backup={','.join(baks)})" if baks else ""
    return ToolExecutionResult(output_text=f"moved {src.name} -> {dst.name}{suffix}", exit_code=0, duration_ms=ctx.elapsed_ms())

def _handle_list_directory(ctx: ToolExecutionContext) -> ToolExecutionResult:
    args = ctx.args
    ws_root = ctx.ws_root
    cwd_path = ctx.cwd_path
    action_request = ctx.action_request
    decision = ctx.decision
    environment = ctx.environment
    target = resolve_confined_path(ws_root, cwd_path, str(args.get("path", ".") or "."))
    if not target.is_dir():
        return ToolExecutionResult(output_text=f"error: directory not found: {target.name}", exit_code=1, duration_ms=ctx.elapsed_ms())
    entries = sorted(entry.name for entry in target.iterdir())
    return ToolExecutionResult(output_text="\n".join(entries), exit_code=0, duration_ms=ctx.elapsed_ms())

def _handle_tree_view(ctx: ToolExecutionContext) -> ToolExecutionResult:
    args = ctx.args
    ws_root = ctx.ws_root
    cwd_path = ctx.cwd_path
    action_request = ctx.action_request
    decision = ctx.decision
    environment = ctx.environment
    target = resolve_confined_path(ws_root, cwd_path, str(args.get("path", ".") or "."))
    if not target.is_dir():
        return ToolExecutionResult(output_text=f"error: directory not found: {target.name}", exit_code=1, duration_ms=ctx.elapsed_ms())
    ok_d, d_val, err_d = _parse_int_arg(args, "depth", 3)
    if not ok_d or d_val is None:
        return ToolExecutionResult(output_text=err_d, exit_code=1, duration_ms=ctx.elapsed_ms())
    depth = max(1, min(_MAX_TREE_DEPTH, d_val))
    lines: List[str] = [target.name + "/"]
    def _walk(cur: Path, prefix: str, cur_depth: int) -> None:
        if cur_depth > depth or len(lines) >= _MAX_TREE_ENTRIES:
            return
        children = sorted(
            (c for c in cur.iterdir() if c.name not in _SKIP_SEARCH_DIRS),
            key=lambda p: (not p.is_dir(), p.name.lower()),
        )
        for idx, child in enumerate(children):
            if len(lines) >= _MAX_TREE_ENTRIES:
                lines.append(f"{prefix}... (truncated at {_MAX_TREE_ENTRIES} entries)")
                return
            is_last = idx == len(children) - 1
            branch = "`-- " if is_last else "|-- "
            label = child.name + ("/" if child.is_dir() else "")
            lines.append(f"{prefix}{branch}{label}")
            if child.is_dir() and not child.is_symlink():
                _walk(child, prefix + ("    " if is_last else "|   "), cur_depth + 1)
    _walk(target, "", 1)
    return ToolExecutionResult(output_text="\n".join(lines), exit_code=0, duration_ms=ctx.elapsed_ms())

def _handle_find_files(ctx: ToolExecutionContext) -> ToolExecutionResult:
    args = ctx.args
    ws_root = ctx.ws_root
    cwd_path = ctx.cwd_path
    action_request = ctx.action_request
    decision = ctx.decision
    environment = ctx.environment
    pattern = str(args.get("pattern", "*")).strip() or "*"
    base = resolve_confined_path(ws_root, cwd_path, str(args.get("path", ".") or "."))
    if not base.is_dir():
        return ToolExecutionResult(output_text=f"error: directory not found: {base.name}", exit_code=1, duration_ms=ctx.elapsed_ms())
    ok_l, l_val, err_l = _parse_int_arg(args, "max_results", 100)
    if not ok_l or l_val is None:
        return ToolExecutionResult(output_text=err_l, exit_code=1, duration_ms=ctx.elapsed_ms())
    limit = max(1, min(_MAX_FIND_RESULTS, l_val))
    matches: List[str] = []
    ws_resolved = ws_root.resolve()
    for p in sorted(base.rglob("*")):
        if any(part in _SKIP_SEARCH_DIRS for part in p.relative_to(base).parts):
            continue
        if p.is_symlink():
            continue
        rel = p.relative_to(ws_resolved).as_posix()
        if fnmatch.fnmatch(p.name, pattern) or fnmatch.fnmatch(rel, pattern):
            matches.append(rel)
            if len(matches) >= limit:
                break
    return ToolExecutionResult(output_text="\n".join(matches) if matches else "(no matches)", exit_code=0, duration_ms=ctx.elapsed_ms())

def _handle_fuzzy_find(ctx: ToolExecutionContext) -> ToolExecutionResult:
    args = ctx.args
    ws_root = ctx.ws_root
    cwd_path = ctx.cwd_path
    action_request = ctx.action_request
    decision = ctx.decision
    environment = ctx.environment
    query = str(args.get("query", "")).strip()
    if not query:
        return ToolExecutionResult(output_text="error: fuzzy_find query cannot be empty", exit_code=1, duration_ms=ctx.elapsed_ms())
    if len(query) > _MAX_REGEX_LENGTH:
        return ToolExecutionResult(output_text=f"error: fuzzy_find query exceeds {_MAX_REGEX_LENGTH} chars", exit_code=1, duration_ms=ctx.elapsed_ms())
    base = resolve_confined_path(ws_root, cwd_path, str(args.get("path", ".") or "."))
    if not base.is_dir():
        return ToolExecutionResult(output_text=f"error: directory not found: {base.name}", exit_code=1, duration_ms=ctx.elapsed_ms())
    ok_l, l_val, err_l = _parse_int_arg(args, "max_results", 20)
    if not ok_l or l_val is None:
        return ToolExecutionResult(output_text=err_l, exit_code=1, duration_ms=ctx.elapsed_ms())
    limit = max(1, min(_MAX_FUZZY_RESULTS, l_val))
    ws_resolved = ws_root.resolve()
    scored: List[Tuple[float, str]] = []
    scanned = 0
    for p in sorted(base.rglob("*")):
        if p.is_symlink() or not p.is_file():
            continue
        if any(part in _SKIP_SEARCH_DIRS for part in p.relative_to(base).parts):
            continue
        scanned += 1
        if scanned > _MAX_FUZZY_SCAN_ENTRIES:
            break
        rel = p.relative_to(ws_resolved).as_posix()
        sc = _fuzzy_score_path(query, rel, p.name)
        if sc > 0.0:
            scored.append((sc, rel))
    scored.sort(key=lambda item: (-item[0], len(item[1]), item[1]))
    top = [f"{rel} (score={sc:.2f})" for sc, rel in scored[:limit]]
    return ToolExecutionResult(output_text="\n".join(top) if top else "(no matches)", exit_code=0, duration_ms=ctx.elapsed_ms())

def search_workspace_text(
    ws_root: Path,
    cwd_path: Path,
    pattern: str,
    rel_path: str = ".",
    *,
    use_regex: bool = True,
    max_matches: int = 50,
) -> Tuple[bool, str]:
    """Workspace-confined text/regex search shared by search_text tool and /grep slash command."""
    if not pattern:
        return False, "error: search_text pattern cannot be empty"
    if len(pattern) > _MAX_REGEX_LENGTH:
        return False, f"error: search_text pattern exceeds {_MAX_REGEX_LENGTH} chars"
    base = resolve_confined_path(ws_root, cwd_path, str(rel_path or "."))
    clamped_max = max(1, min(200, int(max_matches)))
    try:
        rx = re.compile(pattern) if use_regex else re.compile(re.escape(pattern))
    except re.error as exc:
        return False, f"error: invalid regex: {exc}"
    files = [base] if base.is_file() else sorted(base.rglob("*")) if base.is_dir() else []
    ws_resolved = ws_root.resolve()
    hits: List[str] = []
    total_bytes = 0
    for fp in files:
        if not fp.is_file() or fp.is_symlink():
            continue
        if base.is_dir() and any(part in _SKIP_SEARCH_DIRS for part in fp.relative_to(base).parts):
            continue
        try:
            if fp.stat().st_size > _MAX_SEARCH_FILE_BYTES:
                continue
        except OSError:
            continue
        raw = fp.read_bytes()
        if b"\x00" in raw[:4096]:
            continue
        rel = fp.resolve().relative_to(ws_resolved).as_posix()
        for lineno, line in enumerate(raw.decode("utf-8", errors="replace").splitlines(), start=1):
            if rx.search(line):
                entry = f"{rel}:{lineno}: {line[:240]}"
                total_bytes += len(entry.encode("utf-8")) + 1
                if total_bytes > _MAX_SEARCH_OUTPUT_BYTES:
                    hits.append("... (output capped)")
                    return True, "\n".join(hits)
                hits.append(entry)
                if len(hits) >= clamped_max:
                    return True, "\n".join(hits)
    return True, "\n".join(hits) if hits else "(no matches)"


def _handle_search_text(ctx: ToolExecutionContext) -> ToolExecutionResult:
    args = ctx.args
    pattern = str(args.get("pattern", ""))
    use_regex = _parse_bool_arg(args, "regex", True)
    ok_m, m_val, err_m = _parse_int_arg(args, "max_matches", 50)
    if not ok_m or m_val is None:
        return ToolExecutionResult(output_text=err_m, exit_code=1, duration_ms=ctx.elapsed_ms())
    ok, output = search_workspace_text(
        ctx.ws_root,
        ctx.cwd_path,
        pattern,
        str(args.get("path", ".") or "."),
        use_regex=use_regex,
        max_matches=m_val,
    )
    return ToolExecutionResult(output_text=output, exit_code=0 if ok else 1, duration_ms=ctx.elapsed_ms())

def _handle_count_matches(ctx: ToolExecutionContext) -> ToolExecutionResult:
    args = ctx.args
    ws_root = ctx.ws_root
    cwd_path = ctx.cwd_path
    action_request = ctx.action_request
    decision = ctx.decision
    environment = ctx.environment
    pattern = str(args.get("pattern", ""))
    if not pattern:
        return ToolExecutionResult(output_text="error: count_matches pattern cannot be empty", exit_code=1, duration_ms=ctx.elapsed_ms())
    if len(pattern) > _MAX_REGEX_LENGTH:
        return ToolExecutionResult(output_text=f"error: count_matches pattern exceeds {_MAX_REGEX_LENGTH} chars", exit_code=1, duration_ms=ctx.elapsed_ms())
    base = resolve_confined_path(ws_root, cwd_path, str(args.get("path", ".") or "."))
    use_regex = _parse_bool_arg(args, "regex", True)
    try:
        rx = re.compile(pattern) if use_regex else re.compile(re.escape(pattern))
    except re.error as exc:
        return ToolExecutionResult(output_text=f"error: invalid regex: {exc}", exit_code=1, duration_ms=ctx.elapsed_ms())
    files = [base] if base.is_file() else sorted(base.rglob("*")) if base.is_dir() else []
    ws_resolved = ws_root.resolve()
    per_file: List[str] = []
    total_matches = 0
    matched_files = 0
    scanned_files = 0
    truncated = False
    for fp in files:
        if not fp.is_file() or fp.is_symlink():
            continue
        if base.is_dir() and any(part in _SKIP_SEARCH_DIRS for part in fp.relative_to(base).parts):
            continue
        if scanned_files >= _MAX_COUNT_MATCH_FILES:
            truncated = True
            break
        scanned_files += 1
        try:
            if fp.stat().st_size > _MAX_SEARCH_FILE_BYTES:
                continue
        except OSError:
            continue
        raw = fp.read_bytes()
        if b"\x00" in raw[:4096]:
            continue
        cnt = sum(1 for _ in rx.finditer(raw.decode("utf-8", errors="replace")))
        if cnt > 0:
            matched_files += 1
            total_matches += cnt
            if len(per_file) < 100:
                rel = fp.resolve().relative_to(ws_resolved).as_posix()
                per_file.append(f"{rel}: {cnt}")
    summary = f"Total: {total_matches} match(es) across {matched_files} file(s)"
    if truncated:
        summary += f" (scan capped at {_MAX_COUNT_MATCH_FILES} files)"
    out = "\n".join(per_file + [summary]) if per_file else summary
    return ToolExecutionResult(output_text=out, exit_code=0, duration_ms=ctx.elapsed_ms())

def _handle_make_dir(ctx: ToolExecutionContext) -> ToolExecutionResult:
    args = ctx.args
    ws_root = ctx.ws_root
    cwd_path = ctx.cwd_path
    action_request = ctx.action_request
    decision = ctx.decision
    environment = ctx.environment
    target = resolve_confined_path(ws_root, cwd_path, str(args.get("path", "")))
    if ctx.is_dry_run:
        return ToolExecutionResult(output_text=f"[DRY-RUN] make_dir: {target.name}", exit_code=0, duration_ms=ctx.elapsed_ms())
    target.mkdir(parents=True, exist_ok=True)
    return ToolExecutionResult(output_text=f"created directory {target.name}", exit_code=0, duration_ms=ctx.elapsed_ms())

def _handle_delete_file(ctx: ToolExecutionContext) -> ToolExecutionResult:
    args = ctx.args
    ws_root = ctx.ws_root
    cwd_path = ctx.cwd_path
    action_request = ctx.action_request
    decision = ctx.decision
    environment = ctx.environment
    raw_path_arg = str(args.get("path", ""))
    raw_candidate = _raw_candidate_path(cwd_path, raw_path_arg)
    if raw_candidate.is_symlink():
        return ToolExecutionResult(output_text="error: refusing to delete symlink target directly", exit_code=1, duration_ms=ctx.elapsed_ms())
    target = resolve_confined_path(ws_root, cwd_path, raw_path_arg)
    if not target.is_file():
        return ToolExecutionResult(output_text=f"error: file not found: {target.name}", exit_code=1, duration_ms=ctx.elapsed_ms())
    if ctx.is_dry_run:
        return ToolExecutionResult(output_text=f"[DRY-RUN] delete_file: {target.name}", exit_code=0, duration_ms=ctx.elapsed_ms())
    backup_id = snapshot_before_write(ws_root, target, "delete_file", ctx.atomic_writer)
    target.unlink()
    return ToolExecutionResult(output_text=f"deleted {target.name} (backup={backup_id})", exit_code=0, duration_ms=ctx.elapsed_ms())

def _handle_diff_file(ctx: ToolExecutionContext) -> ToolExecutionResult:
    args = ctx.args
    ws_root = ctx.ws_root
    cwd_path = ctx.cwd_path
    action_request = ctx.action_request
    decision = ctx.decision
    environment = ctx.environment
    target = resolve_confined_path(ws_root, cwd_path, str(args.get("path", "")))
    ok, diff_text = compute_diff_against_latest_backup(ws_root, target)
    return ToolExecutionResult(output_text=diff_text, exit_code=0 if ok else 1, duration_ms=ctx.elapsed_ms())

def _handle_list_backups(ctx: ToolExecutionContext) -> ToolExecutionResult:
    args = ctx.args
    ws_root = ctx.ws_root
    cwd_path = ctx.cwd_path
    action_request = ctx.action_request
    decision = ctx.decision
    environment = ctx.environment
    ok_l, l_val, err_l = _parse_int_arg(args, "limit", 20)
    if not ok_l or l_val is None:
        return ToolExecutionResult(output_text=err_l, exit_code=1, duration_ms=ctx.elapsed_ms())
    limit = max(1, min(200, l_val))
    items = list_backups(ws_root)
    if not items:
        return ToolExecutionResult(output_text="(no backups recorded)", exit_code=0, duration_ms=ctx.elapsed_ms())
    recent = list(reversed(items[-limit:]))
    lines_b = [
        f"{b['backup_id']} | {b['timestamp_utc']} | {b['tool_name']} | {b['relative_path']} | sha256={b['sha256_before'][:12]}"
        for b in recent
    ]
    return ToolExecutionResult(output_text="\n".join(lines_b), exit_code=0, duration_ms=ctx.elapsed_ms())

def _handle_checkpoint(ctx: ToolExecutionContext) -> ToolExecutionResult:
    args = ctx.args
    ws_root = ctx.ws_root
    cwd_path = ctx.cwd_path
    action_request = ctx.action_request
    decision = ctx.decision
    environment = ctx.environment
    label = str(args.get("label", ""))
    if ctx.is_dry_run:
        return ToolExecutionResult(output_text=f"[DRY-RUN] checkpoint: {label}", exit_code=0, duration_ms=ctx.elapsed_ms())
    ok, msg = create_checkpoint(ws_root, label)
    return ToolExecutionResult(output_text=msg, exit_code=0 if ok else 1, duration_ms=ctx.elapsed_ms())

def _handle_restore_file(ctx: ToolExecutionContext) -> ToolExecutionResult:
    args = ctx.args
    ws_root = ctx.ws_root
    cwd_path = ctx.cwd_path
    action_request = ctx.action_request
    decision = ctx.decision
    environment = ctx.environment
    target_id = str(args.get("target", ""))
    if ctx.is_dry_run:
        return ToolExecutionResult(output_text=f"[DRY-RUN] restore_file: {target_id or 'latest'}", exit_code=0, duration_ms=ctx.elapsed_ms())
    ok, msg = restore_backup_or_checkpoint(ws_root, target_id, ctx.atomic_writer)
    return ToolExecutionResult(output_text=msg, exit_code=0 if ok else 1, duration_ms=ctx.elapsed_ms())

def _handle_bejson_create(ctx: ToolExecutionContext) -> ToolExecutionResult:
    args = ctx.args
    ws_root = ctx.ws_root
    cwd_path = ctx.cwd_path
    action_request = ctx.action_request
    decision = ctx.decision
    environment = ctx.environment
    raw_path_arg = str(args.get("path", ""))
    if _raw_candidate_path(cwd_path, raw_path_arg).is_symlink():
        return ToolExecutionResult(output_text="error: refusing to create BEJSON at symlink target", exit_code=1, duration_ms=ctx.elapsed_ms())
    target = resolve_confined_path(ws_root, cwd_path, raw_path_arg)
    rec_type = str(args.get("records_type", ""))
    raw_fields = args.get("fields_json")
    v_ok, _, v_err = validate_bejson_create(target, rec_type, raw_fields)
    if not v_ok:
        return ToolExecutionResult(output_text=v_err, exit_code=1, duration_ms=ctx.elapsed_ms())
    if ctx.is_dry_run:
        return ToolExecutionResult(
            output_text=f"[DRY-RUN] bejson_create: {target.name} (Records_Type={rec_type})",
            exit_code=0,
            duration_ms=ctx.elapsed_ms(),
        )
    ok, msg = create_bejson_file(target, rec_type, raw_fields)
    return ToolExecutionResult(output_text=msg, exit_code=0 if ok else 1, duration_ms=ctx.elapsed_ms())

def _handle_bejson_fields(ctx: ToolExecutionContext) -> ToolExecutionResult:
    args = ctx.args
    ws_root = ctx.ws_root
    cwd_path = ctx.cwd_path
    action_request = ctx.action_request
    decision = ctx.decision
    environment = ctx.environment
    target = resolve_confined_path(ws_root, cwd_path, str(args.get("path", "")))
    ok, msg = inspect_bejson_fields(target)
    return ToolExecutionResult(output_text=msg, exit_code=0 if ok else 1, duration_ms=ctx.elapsed_ms())

def _handle_bejson_validate(ctx: ToolExecutionContext) -> ToolExecutionResult:
    args = ctx.args
    ws_root = ctx.ws_root
    cwd_path = ctx.cwd_path
    action_request = ctx.action_request
    decision = ctx.decision
    environment = ctx.environment
    target = resolve_confined_path(ws_root, cwd_path, str(args.get("path", "")))
    ok, msg = validate_bejson_file(target)
    return ToolExecutionResult(output_text=msg, exit_code=0 if ok else 1, duration_ms=ctx.elapsed_ms())

def _handle_bejson_columns(ctx: ToolExecutionContext) -> ToolExecutionResult:
    args = ctx.args
    ws_root = ctx.ws_root
    cwd_path = ctx.cwd_path
    action_request = ctx.action_request
    decision = ctx.decision
    environment = ctx.environment
    target = resolve_confined_path(ws_root, cwd_path, str(args.get("path", "")))
    raw_cols = str(args.get("columns", ""))
    cols = [c.strip() for c in raw_cols.split(",") if c.strip()] if raw_cols else []
    ok_sr, sr_val, err_sr = _parse_int_arg(args, "start_row", 0)
    if not ok_sr or sr_val is None:
        return ToolExecutionResult(output_text=err_sr, exit_code=1, duration_ms=ctx.elapsed_ms())
    ok_mr, mr_val, err_mr = _parse_int_arg(args, "max_rows", 50)
    if not ok_mr or mr_val is None:
        return ToolExecutionResult(output_text=err_mr, exit_code=1, duration_ms=ctx.elapsed_ms())
    ok, msg = project_bejson_columns(
        target,
        cols,
        start_row=sr_val,
        max_rows=mr_val,
    )
    return ToolExecutionResult(output_text=msg, exit_code=0 if ok else 1, duration_ms=ctx.elapsed_ms())

def _handle_bejson_add_field(ctx: ToolExecutionContext) -> ToolExecutionResult:
    args = ctx.args
    ws_root = ctx.ws_root
    cwd_path = ctx.cwd_path
    action_request = ctx.action_request
    decision = ctx.decision
    environment = ctx.environment
    raw_path_arg = str(args.get("path", ""))
    if _raw_candidate_path(cwd_path, raw_path_arg).is_symlink():
        return ToolExecutionResult(output_text="error: refusing to mutate symlink BEJSON target directly", exit_code=1, duration_ms=ctx.elapsed_ms())
    target = resolve_confined_path(ws_root, cwd_path, raw_path_arg)
    fname_arg = str(args.get("field_name", ""))
    ftype_arg = str(args.get("field_type", ""))
    v_ok, _, _, _, v_err = validate_bejson_add_field(target, fname_arg, ftype_arg)
    if not v_ok:
        return ToolExecutionResult(output_text=v_err, exit_code=1, duration_ms=ctx.elapsed_ms())
    if ctx.is_dry_run:
        return ToolExecutionResult(
            output_text=f"[DRY-RUN] bejson_add_field: {fname_arg} ({ftype_arg}) -> {target.name}",
            exit_code=0,
            duration_ms=ctx.elapsed_ms(),
        )
    backup_id = snapshot_before_write(ws_root, target, "bejson_add_field", ctx.atomic_writer)
    ok, msg = add_bejson_field(target, fname_arg, ftype_arg)
    suffix = f" (backup={backup_id})" if ok and backup_id else ""
    return ToolExecutionResult(output_text=msg + suffix, exit_code=0 if ok else 1, duration_ms=ctx.elapsed_ms())

def _handle_bejson_set_value(ctx: ToolExecutionContext) -> ToolExecutionResult:
    args = ctx.args
    ws_root = ctx.ws_root
    cwd_path = ctx.cwd_path
    action_request = ctx.action_request
    decision = ctx.decision
    environment = ctx.environment
    raw_path_arg = str(args.get("path", ""))
    if _raw_candidate_path(cwd_path, raw_path_arg).is_symlink():
        return ToolExecutionResult(output_text="error: refusing to mutate symlink BEJSON target directly", exit_code=1, duration_ms=ctx.elapsed_ms())
    target = resolve_confined_path(ws_root, cwd_path, raw_path_arg)
    ok_ri, ri_val, err_ri = _parse_int_arg(args, "row_index", 0)
    if not ok_ri or ri_val is None:
        return ToolExecutionResult(output_text=err_ri, exit_code=1, duration_ms=ctx.elapsed_ms())
    field_name_arg = str(args.get("field_name", ""))
    v_ok, _, _, _, _, v_err = validate_bejson_cell_update(target, ri_val, field_name_arg, args.get("value"))
    if not v_ok:
        return ToolExecutionResult(output_text=v_err, exit_code=1, duration_ms=ctx.elapsed_ms())
    if ctx.is_dry_run:
        return ToolExecutionResult(
            output_text=f"[DRY-RUN] bejson_set_value: {target.name}[{ri_val}].{field_name_arg}={args.get('value')!r}",
            exit_code=0,
            duration_ms=ctx.elapsed_ms(),
        )
    backup_id = snapshot_before_write(ws_root, target, "bejson_set_value", ctx.atomic_writer)
    ok, msg = set_bejson_cell_value(target, ri_val, field_name_arg, args.get("value"))
    suffix = f" (backup={backup_id})" if ok and backup_id else ""
    return ToolExecutionResult(output_text=msg + suffix, exit_code=0 if ok else 1, duration_ms=ctx.elapsed_ms())

def _handle_bejson_add_row(ctx: ToolExecutionContext) -> ToolExecutionResult:
    args = ctx.args
    ws_root = ctx.ws_root
    cwd_path = ctx.cwd_path
    action_request = ctx.action_request
    decision = ctx.decision
    environment = ctx.environment
    raw_path_arg = str(args.get("path", ""))
    if _raw_candidate_path(cwd_path, raw_path_arg).is_symlink():
        return ToolExecutionResult(output_text="error: refusing to mutate symlink BEJSON target directly", exit_code=1, duration_ms=ctx.elapsed_ms())
    target = resolve_confined_path(ws_root, cwd_path, raw_path_arg)
    raw_row = args.get("row_json")
    v_ok, _, _, v_err = validate_bejson_row_append(target, raw_row)
    if not v_ok:
        return ToolExecutionResult(output_text=v_err, exit_code=1, duration_ms=ctx.elapsed_ms())
    if ctx.is_dry_run:
        return ToolExecutionResult(
            output_text=f"[DRY-RUN] bejson_add_row: append 1 row -> {target.name}",
            exit_code=0,
            duration_ms=ctx.elapsed_ms(),
        )
    backup_id = snapshot_before_write(ws_root, target, "bejson_add_row", ctx.atomic_writer)
    ok, msg = append_bejson_row(target, raw_row)
    suffix = f" (backup={backup_id})" if ok and backup_id else ""
    return ToolExecutionResult(output_text=msg + suffix, exit_code=0 if ok else 1, duration_ms=ctx.elapsed_ms())

def _handle_bejson_delete_row(ctx: ToolExecutionContext) -> ToolExecutionResult:
    args = ctx.args
    ws_root = ctx.ws_root
    cwd_path = ctx.cwd_path
    action_request = ctx.action_request
    decision = ctx.decision
    environment = ctx.environment
    raw_path_arg = str(args.get("path", ""))
    if _raw_candidate_path(cwd_path, raw_path_arg).is_symlink():
        return ToolExecutionResult(output_text="error: refusing to mutate symlink BEJSON target directly", exit_code=1, duration_ms=ctx.elapsed_ms())
    target = resolve_confined_path(ws_root, cwd_path, raw_path_arg)
    ok_ri, ri_val, err_ri = _parse_int_arg(args, "row_index", None)
    if not ok_ri or ri_val is None:
        return ToolExecutionResult(output_text=err_ri or "error: row_index is required", exit_code=1, duration_ms=ctx.elapsed_ms())
    v_ok, _, _, v_err = validate_bejson_delete_row(target, ri_val)
    if not v_ok:
        return ToolExecutionResult(output_text=v_err, exit_code=1, duration_ms=ctx.elapsed_ms())
    if ctx.is_dry_run:
        return ToolExecutionResult(
            output_text=f"[DRY-RUN] bejson_delete_row: {target.name}[{ri_val}]",
            exit_code=0,
            duration_ms=ctx.elapsed_ms(),
        )
    backup_id = snapshot_before_write(ws_root, target, "bejson_delete_row", ctx.atomic_writer)
    ok, msg = delete_bejson_row(target, ri_val)
    suffix = f" (backup={backup_id})" if ok and backup_id else ""
    return ToolExecutionResult(output_text=msg + suffix, exit_code=0 if ok else 1, duration_ms=ctx.elapsed_ms())

def _handle_verify_python_syntax(ctx: ToolExecutionContext) -> ToolExecutionResult:
    args = ctx.args
    ws_root = ctx.ws_root
    cwd_path = ctx.cwd_path
    action_request = ctx.action_request
    decision = ctx.decision
    environment = ctx.environment
    base = resolve_confined_path(ws_root, cwd_path, str(args.get("path", ".") or "."))
    ok, msg = verify_python_syntax_path(ws_root, base)
    return ToolExecutionResult(output_text=msg, exit_code=0 if ok else 1, duration_ms=ctx.elapsed_ms())

def _handle_checklist_create(ctx: ToolExecutionContext) -> ToolExecutionResult:
    args = ctx.args
    ws_root = ctx.ws_root
    cwd_path = ctx.cwd_path
    action_request = ctx.action_request
    decision = ctx.decision
    environment = ctx.environment
    title = str(args.get("title", "Session Checklist"))
    raw_tasks = str(args.get("tasks", ""))
    parts = [p.strip() for p in re.split(r"[;\n]+", raw_tasks) if p.strip()]
    if ctx.is_dry_run:
        return ToolExecutionResult(output_text=f"[DRY-RUN] checklist_create: {title} ({len(parts)} tasks)", exit_code=0, duration_ms=ctx.elapsed_ms())
    ok, msg = checklist_create(ws_root, title, parts)
    return ToolExecutionResult(output_text=msg, exit_code=0 if ok else 1, duration_ms=ctx.elapsed_ms())

def _handle_checklist_add(ctx: ToolExecutionContext) -> ToolExecutionResult:
    args = ctx.args
    ws_root = ctx.ws_root
    cwd_path = ctx.cwd_path
    action_request = ctx.action_request
    decision = ctx.decision
    environment = ctx.environment
    task_text = str(args.get("task", ""))
    if ctx.is_dry_run:
        return ToolExecutionResult(output_text=f"[DRY-RUN] checklist_add: {task_text}", exit_code=0, duration_ms=ctx.elapsed_ms())
    ok, msg = checklist_add(ws_root, task_text)
    return ToolExecutionResult(output_text=msg, exit_code=0 if ok else 1, duration_ms=ctx.elapsed_ms())

def _handle_checklist_check(ctx: ToolExecutionContext) -> ToolExecutionResult:
    args = ctx.args
    ws_root = ctx.ws_root
    cwd_path = ctx.cwd_path
    action_request = ctx.action_request
    decision = ctx.decision
    environment = ctx.environment
    ok_tid, tid, err_tid = _parse_int_arg(args, "task_id", 0)
    if not ok_tid or tid is None:
        return ToolExecutionResult(output_text=err_tid, exit_code=1, duration_ms=ctx.elapsed_ms())
    done = _parse_bool_arg(args, "done", True)
    if ctx.is_dry_run:
        return ToolExecutionResult(output_text=f"[DRY-RUN] checklist_check: #{tid} done={done}", exit_code=0, duration_ms=ctx.elapsed_ms())
    ok, msg = checklist_check(ws_root, tid, done=done)
    return ToolExecutionResult(output_text=msg, exit_code=0 if ok else 1, duration_ms=ctx.elapsed_ms())

def _handle_checklist_view(ctx: ToolExecutionContext) -> ToolExecutionResult:
    args = ctx.args
    ws_root = ctx.ws_root
    cwd_path = ctx.cwd_path
    action_request = ctx.action_request
    decision = ctx.decision
    environment = ctx.environment
    return ToolExecutionResult(output_text=checklist_view(ws_root), exit_code=0, duration_ms=ctx.elapsed_ms())



TOOL_HANDLERS = {
    "bash": _handle_bash,
    "read_file": _handle_read_file,
    "read_tail": _handle_read_tail,
    "file_info": _handle_file_info,
    "write_file": _handle_write_file,
    "append_file": _handle_append_file,
    "edit_file": _handle_edit_file,
    "copy_file": _handle_copy_file,
    "move_file": _handle_move_file,
    "list_directory": _handle_list_directory,
    "tree_view": _handle_tree_view,
    "find_files": _handle_find_files,
    "fuzzy_find": _handle_fuzzy_find,
    "search_text": _handle_search_text,
    "count_matches": _handle_count_matches,
    "make_dir": _handle_make_dir,
    "delete_file": _handle_delete_file,
    "diff_file": _handle_diff_file,
    "list_backups": _handle_list_backups,
    "checkpoint": _handle_checkpoint,
    "restore_file": _handle_restore_file,
    "bejson_create": _handle_bejson_create,
    "bejson_fields": _handle_bejson_fields,
    "bejson_validate": _handle_bejson_validate,
    "bejson_columns": _handle_bejson_columns,
    "bejson_add_field": _handle_bejson_add_field,
    "bejson_set_value": _handle_bejson_set_value,
    "bejson_add_row": _handle_bejson_add_row,
    "bejson_delete_row": _handle_bejson_delete_row,
    "verify_python_syntax": _handle_verify_python_syntax,
    "checklist_create": _handle_checklist_create,
    "checklist_add": _handle_checklist_add,
    "checklist_check": _handle_checklist_check,
    "checklist_view": _handle_checklist_view,
}
