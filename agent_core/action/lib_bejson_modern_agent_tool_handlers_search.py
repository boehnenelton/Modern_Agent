# Domains: [global, python, bejson105, agent_harness]
"""
lib_bejson_modern_agent_tool_handlers_search.py | Workspace file discovery, fuzzy find, text search, and match counting tool handlers extracted from tool_handlers.py | 10110 | 2026-12-23 | Elton Boehnen - boehnenelton2024@gmail.com - boehnenelton2024.pages.dev - github.com/boehnenelton | 6f3336b9-c2ef-49a4-be20-a7445441db85
"""
from __future__ import annotations

import difflib
import fnmatch
import os
import re
from pathlib import Path
from typing import TYPE_CHECKING, Any, List, Optional, Tuple

from agent_core.action.lib_bejson_modern_agent_gatekeeper import resolve_confined_path
from agent_core.action.lib_bejson_modern_agent_workspace_backup import BACKUP_DIR_NAME
from agent_core.spi.lib_bejson_modern_agent_interfaces import ToolExecutionResult

if TYPE_CHECKING:
    from agent_core.action.lib_bejson_modern_agent_tool_handlers import ToolExecutionContext

VERSION = 10110

_SKIP_SEARCH_DIRS = frozenset({".git", "__pycache__", ".pytest_cache", BACKUP_DIR_NAME})
_MAX_SEARCH_OUTPUT_BYTES = 65536
_MAX_FIND_RESULTS = 200
_MAX_FUZZY_SCAN_ENTRIES = 5000
_MAX_FUZZY_RESULTS = 100
_MAX_SEARCH_FILE_BYTES = 2 * 1024 * 1024
_MAX_REGEX_LENGTH = 256
_MAX_COUNT_MATCH_FILES = 1000


def _parse_int_arg(args: Any, key: str, default: int) -> Tuple[bool, Optional[int], str]:
    from agent_core.action.lib_bejson_modern_agent_tool_handlers import _parse_int_arg as _impl
    return _impl(args, key, default)


def _parse_bool_arg(args: Any, key: str, default: bool) -> bool:
    from agent_core.action.lib_bejson_modern_agent_tool_handlers import _parse_bool_arg as _impl
    return _impl(args, key, default)


def _raw_candidate_path(cwd: Path, raw: str) -> Path:
    from agent_core.action.lib_bejson_modern_agent_tool_handlers import _raw_candidate_path as _impl
    return _impl(cwd, raw)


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


def _handle_find_files(ctx: ToolExecutionContext) -> ToolExecutionResult:
    args = ctx.args
    ws_root = ctx.ws_root
    cwd_path = ctx.cwd_path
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
    for dirpath, dirnames, filenames in os.walk(base, followlinks=False):
        dirnames[:] = sorted(d for d in dirnames if d not in _SKIP_SEARCH_DIRS)
        for name in sorted(dirnames + filenames):
            p = Path(dirpath) / name
            if p.is_symlink():
                continue
            rel = p.relative_to(ws_resolved).as_posix()
            if fnmatch.fnmatch(p.name, pattern) or fnmatch.fnmatch(rel, pattern):
                matches.append(rel)
                if len(matches) >= limit:
                    break
        if len(matches) >= limit:
            break
    return ToolExecutionResult(output_text="\n".join(matches) if matches else "(no matches)", exit_code=0, duration_ms=ctx.elapsed_ms())

def _handle_fuzzy_find(ctx: ToolExecutionContext) -> ToolExecutionResult:
    args = ctx.args
    ws_root = ctx.ws_root
    cwd_path = ctx.cwd_path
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
    for dirpath, dirnames, filenames in os.walk(base, followlinks=False):
        dirnames[:] = sorted(d for d in dirnames if d not in _SKIP_SEARCH_DIRS)
        for fname in sorted(filenames):
            p = Path(dirpath) / fname
            if p.is_symlink() or not p.is_file():
                continue
            scanned += 1
            if scanned > _MAX_FUZZY_SCAN_ENTRIES:
                break
            rel = p.relative_to(ws_resolved).as_posix()
            sc = _fuzzy_score_path(query, rel, p.name)
            if sc > 0.0:
                scored.append((sc, rel))
        if scanned > _MAX_FUZZY_SCAN_ENTRIES:
            break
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
    files: List[Path] = []
    if base.is_file():
        files = [base]
    elif base.is_dir():
        for dirpath, dirnames, filenames in os.walk(base, followlinks=False):
            dirnames[:] = sorted(d for d in dirnames if d not in _SKIP_SEARCH_DIRS)
            for fname in sorted(filenames):
                files.append(Path(dirpath) / fname)
                if len(files) > _MAX_COUNT_MATCH_FILES:
                    break
            if len(files) > _MAX_COUNT_MATCH_FILES:
                break
    ws_resolved = ws_root.resolve()
    hits: List[str] = []
    total_bytes = 0
    scanned_files = 0
    for fp in files:
        if not fp.is_file() or fp.is_symlink():
            continue
        if scanned_files >= _MAX_COUNT_MATCH_FILES:
            hits.append(f"... (scan capped at {_MAX_COUNT_MATCH_FILES} files)")
            return True, "\n".join(hits)
        scanned_files += 1
        try:
            if fp.stat().st_size > _MAX_SEARCH_FILE_BYTES:
                continue
        except OSError:
            continue
        try:
            with fp.open("rb") as fh:
                head = fh.read(4096)
                if b"\x00" in head:
                    continue
                raw = head + fh.read(_MAX_SEARCH_FILE_BYTES)
        except OSError:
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
    files_cm: List[Path] = []
    if base.is_file():
        files_cm = [base]
    elif base.is_dir():
        for dirpath, dirnames, filenames in os.walk(base, followlinks=False):
            dirnames[:] = sorted(d for d in dirnames if d not in _SKIP_SEARCH_DIRS)
            for fname in sorted(filenames):
                files_cm.append(Path(dirpath) / fname)
    ws_resolved = ws_root.resolve()
    per_file: List[str] = []
    total_matches = 0
    matched_files = 0
    scanned_files = 0
    truncated = False
    for fp in files_cm:
        if not fp.is_file() or fp.is_symlink():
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
        try:
            with fp.open("rb") as fh:
                head = fh.read(4096)
                if b"\x00" in head:
                    continue
                raw = head + fh.read(_MAX_SEARCH_FILE_BYTES)
        except OSError:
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
