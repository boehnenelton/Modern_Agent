# Domains: [global, python, bejson105, libraries_105]
"""
lib_bejson_modern_agent_tool_handlers_bejson.py | BEJSON 105/105a, Python syntax, and session checklist tool handlers extracted from tool_handlers.py | 10110 | 2026-12-23 | Elton Boehnen - boehnenelton2024@gmail.com - boehnenelton2024.pages.dev - github.com/boehnenelton | 2c8f91d4-3b7e-4a92-b614-5e8d1a0c7f23
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional, Tuple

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
from agent_core.action.lib_bejson_modern_agent_gatekeeper import resolve_confined_path
from agent_core.action.lib_bejson_modern_agent_session_checklist import (
    checklist_add,
    checklist_check,
    checklist_create,
    checklist_view,
)
from agent_core.action.lib_bejson_modern_agent_workspace_backup import snapshot_before_write
from agent_core.spi.lib_bejson_modern_agent_interfaces import ToolExecutionResult

if TYPE_CHECKING:
    from agent_core.action.lib_bejson_modern_agent_tool_handlers import ToolExecutionContext

VERSION = 10110


def _parse_int_arg(args: Any, key: str, default: int) -> Tuple[bool, Optional[int], str]:
    from agent_core.action.lib_bejson_modern_agent_tool_handlers import _parse_int_arg as _impl
    return _impl(args, key, default)


def _parse_bool_arg(args: Any, key: str, default: bool) -> bool:
    from agent_core.action.lib_bejson_modern_agent_tool_handlers import _parse_bool_arg as _impl
    return _impl(args, key, default)


def _raw_candidate_path(cwd: Path, raw: str) -> Path:
    from agent_core.action.lib_bejson_modern_agent_tool_handlers import _raw_candidate_path as _impl
    return _impl(cwd, raw)


def verify_python_syntax_path(ws_root: Any, target: Any) -> Tuple[bool, str]:
    from agent_core.action.lib_bejson_modern_agent_tool_handlers import verify_python_syntax_path as _impl
    return _impl(ws_root, target)


def _handle_bejson_create(ctx: ToolExecutionContext) -> ToolExecutionResult:
    args = ctx.args
    ws_root = ctx.ws_root
    cwd_path = ctx.cwd_path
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
    target = resolve_confined_path(ws_root, cwd_path, str(args.get("path", "")))
    ok, msg = inspect_bejson_fields(target)
    return ToolExecutionResult(output_text=msg, exit_code=0 if ok else 1, duration_ms=ctx.elapsed_ms())

def _handle_bejson_validate(ctx: ToolExecutionContext) -> ToolExecutionResult:
    args = ctx.args
    ws_root = ctx.ws_root
    cwd_path = ctx.cwd_path
    target = resolve_confined_path(ws_root, cwd_path, str(args.get("path", "")))
    ok, msg = validate_bejson_file(target)
    return ToolExecutionResult(output_text=msg, exit_code=0 if ok else 1, duration_ms=ctx.elapsed_ms())

def _handle_bejson_columns(ctx: ToolExecutionContext) -> ToolExecutionResult:
    args = ctx.args
    ws_root = ctx.ws_root
    cwd_path = ctx.cwd_path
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
    base = resolve_confined_path(ws_root, cwd_path, str(args.get("path", ".") or "."))
    ok, msg = verify_python_syntax_path(ws_root, base)
    return ToolExecutionResult(output_text=msg, exit_code=0 if ok else 1, duration_ms=ctx.elapsed_ms())

def _handle_checklist_create(ctx: ToolExecutionContext) -> ToolExecutionResult:
    args = ctx.args
    ws_root = ctx.ws_root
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
    task_text = str(args.get("task", ""))
    if ctx.is_dry_run:
        return ToolExecutionResult(output_text=f"[DRY-RUN] checklist_add: {task_text}", exit_code=0, duration_ms=ctx.elapsed_ms())
    ok, msg = checklist_add(ws_root, task_text)
    return ToolExecutionResult(output_text=msg, exit_code=0 if ok else 1, duration_ms=ctx.elapsed_ms())

def _handle_checklist_check(ctx: ToolExecutionContext) -> ToolExecutionResult:
    args = ctx.args
    ws_root = ctx.ws_root
    ok_tid, tid, err_tid = _parse_int_arg(args, "task_id", 0)
    if not ok_tid or tid is None:
        return ToolExecutionResult(output_text=err_tid, exit_code=1, duration_ms=ctx.elapsed_ms())
    done = _parse_bool_arg(args, "done", True)
    if ctx.is_dry_run:
        return ToolExecutionResult(output_text=f"[DRY-RUN] checklist_check: #{tid} done={done}", exit_code=0, duration_ms=ctx.elapsed_ms())
    ok, msg = checklist_check(ws_root, tid, done=done)
    return ToolExecutionResult(output_text=msg, exit_code=0 if ok else 1, duration_ms=ctx.elapsed_ms())

def _handle_checklist_view(ctx: ToolExecutionContext) -> ToolExecutionResult:
    ws_root = ctx.ws_root
    return ToolExecutionResult(output_text=checklist_view(ws_root), exit_code=0, duration_ms=ctx.elapsed_ms())
