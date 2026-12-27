# Domains: [global, python, hud, bejson105]
"""
lib_bejson_modern_agent_slash_governance.py | Operator slash command handlers for /plan, /hooks, and /domains extracted from slash_commands.py | 10110 | 2026-12-23 | Elton Boehnen - boehnenelton2024@gmail.com - boehnenelton2024.pages.dev - github.com/boehnenelton | 3ea4153a-3205-4358-8a07-1fec43ad8ff5
"""
from __future__ import annotations

import asyncio
import concurrent.futures
import inspect
import os
import stat
from pathlib import Path
from typing import TYPE_CHECKING, Dict, List, Optional, Tuple

from agent_core.action.lib_bejson_modern_agent_domain_registry import (
    audit_repo_domain_headers,
    parse_file_domain_header,
    write_domain_audit_bejson,
)
from agent_core.action.lib_bejson_modern_agent_gatekeeper import (
    ACTIVE_PLAN_REL_PATH,
    resolve_confined_path,
)
from agent_core.action.lib_bejson_modern_agent_hook_runner import (
    BejsonHookRunner,
    count_hook_runs_in_mfdb,
    load_recent_hook_runs_from_mfdb,
    set_hook_enabled_in_mfdb,
)
from agent_core.lib_bejson_modern_agent_errors import AgentError

if TYPE_CHECKING:
    from agent_core.hud.lib_bejson_modern_agent_slash_commands import _SlashContext

VERSION = 10110
_MAX_PLAN_READ_BYTES = 256 * 1024


def _parse_bounded_limit(
    args: List[str], command_name: str, default: int = 20, upper: int = 200
) -> Tuple[Optional[int], Optional[str]]:
    if not args:
        return default, None
    try:
        return max(1, min(upper, int(args[0]))), None
    except ValueError:
        return None, f"{command_name} error: invalid limit {args[0]!r}"


def _read_confined_regular_text(ws_root: Path, rel_path: Path, max_bytes: int) -> tuple[Optional[str], Optional[str]]:
    """Safely read a regular file confined to ws_root using parent confinement + O_NOFOLLOW."""
    raw_target = ws_root / rel_path
    if raw_target.is_symlink():
        return None, "symlink"
    try:
        confined = resolve_confined_path(ws_root, ws_root, rel_path.as_posix())
    except Exception as exc:
        return None, f"confinement violation ({exc})"
    if not confined.exists():
        return None, "missing"
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(str(confined), flags)
    except OSError as exc:
        return None, f"open failed ({exc})"
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            os.close(fd)
            return None, "not a regular file"
        with os.fdopen(fd, "r", encoding="utf-8", errors="replace") as fh:
            return fh.read(max_bytes), None
    except OSError as exc:
        return None, f"read failed ({exc})"


def _cmd_plan(sc: _SlashContext) -> str:
    gk = sc.gatekeeper
    plan_path = sc.ws_root / ACTIVE_PLAN_REL_PATH
    action = sc.args[0].lower().strip() if sc.args else "status"

    if action == "show":
        text, err = _read_confined_regular_text(sc.ws_root, ACTIVE_PLAN_REL_PATH, _MAX_PLAN_READ_BYTES)
        if err == "missing":
            return f"No active plan drafted yet at {ACTIVE_PLAN_REL_PATH.as_posix()}."
        if err is not None:
            return f"plan show denied: {ACTIVE_PLAN_REL_PATH.as_posix()} ({err})"
        assert text is not None
        if len(text) > 16000:
            return text[:16000] + f"\n... [truncated {len(text) - 16000} chars]"
        return text or f"{ACTIVE_PLAN_REL_PATH.as_posix()} is empty."

    if action == "status":
        plan_on = bool(getattr(gk, "plan_mode", False)) if gk is not None else False
        content, err = _read_confined_regular_text(sc.ws_root, ACTIVE_PLAN_REL_PATH, _MAX_PLAN_READ_BYTES)
        if err == "missing":
            plan_info = f"{ACTIVE_PLAN_REL_PATH.as_posix()} (not yet created)"
        elif err is not None:
            plan_info = f"{ACTIVE_PLAN_REL_PATH.as_posix()} (DENIED: {err})"
        else:
            assert content is not None
            plan_info = f"{ACTIVE_PLAN_REL_PATH.as_posix()} ({len(content.splitlines())} lines, {len(content)} chars)"
        return f"plan_mode: {'ON (PLAN_ONLY)' if plan_on else 'OFF'} | plan: {plan_info}"

    if gk is None or not hasattr(gk, "set_plan_mode"):
        return "gatekeeper does not support plan mode"

    if action in ("on", "enable", "start", "1", "true"):
        gk.set_plan_mode(True)
        return (
            f"plan_mode -> ON (PLAN_ONLY): read-only tools and writes exclusively to "
            f"{ACTIVE_PLAN_REL_PATH.as_posix()} are permitted until /plan approve or /plan off."
        )
    if action in ("approve", "accept"):
        gk.set_plan_mode(False)
        exists_note = (
            f"Plan {ACTIVE_PLAN_REL_PATH.as_posix()} approved; "
            if plan_path.is_file()
            else "No active_plan.md present, "
        )
        return f"{exists_note}plan_mode -> OFF (mutations unlocked)."
    if action in ("off", "disable", "exit", "0", "false"):
        gk.set_plan_mode(False)
        return "plan_mode -> OFF (mutations unlocked)."
    return "Usage: /plan [on|off|approve|show|status]"


def _cmd_hooks(sc: _SlashContext) -> str:
    runner = getattr(sc.orchestrator, "hook_runner", None) if sc.orchestrator is not None else None
    if runner is None:
        runner = BejsonHookRunner.from_default()
    action = sc.args[0].lower().strip() if sc.args else "list"
    source = getattr(runner, "source_label", "hooks")
    manifest = getattr(runner, "manifest_path", None)

    if action == "list":
        hooks = runner.hooks
        runs_note = f" | HookRun audit records={count_hook_runs_in_mfdb(manifest)}" if manifest is not None else ""
        if not hooks:
            return f"(no lifecycle hooks configured; source={source}{runs_note})"
        lines = [f"Lifecycle hooks ({len(hooks)} total | {source}{runs_note}):"]
        for h in hooks:
            state = "ON " if h.enabled else "OFF"
            lines.append(
                f"  [{state}] {h.hook_id} | {h.event_name} | domains={h.domain_scope} | matcher={h.matcher} | fail={h.fail_mode}"
            )
        return "\n".join(lines)

    if action in ("enable", "disable"):
        if len(sc.args) < 2:
            return f"Usage: /hooks {action} <hook_id>"
        if manifest is None:
            return f"hooks {action} error: active hook source ({source}) is not MFDB-backed"
        hook_id = sc.args[1].strip()
        target_state = action == "enable"
        try:
            updated = set_hook_enabled_in_mfdb(manifest, hook_id, target_state)
            if hasattr(runner, "reload"):
                runner.reload()
        except Exception as exc:  # noqa: BLE001
            return f"hooks {action} error: {exc}"
        return f"hook {updated.hook_id} -> {'ON' if updated.enabled else 'OFF'} (persisted to MFDB)"

    if action == "test":
        if len(sc.args) < 2:
            return "Usage: /hooks test <hook_id> [target_path]"
        hook_id = sc.args[1].strip()
        target_path = ""
        if len(sc.args) >= 3:
            raw_target = sc.args[2].strip()
            try:
                confined = resolve_confined_path(sc.ws_root, sc.cwd_path, raw_target)
            except AgentError as exc:
                return f"hooks test denied: {exc}"
            target_path = confined.relative_to(sc.ws_root.resolve()).as_posix()
        try:
            coro = runner.run_hook_by_id(hook_id, workspace_root=sc.ws_root, target_path=target_path)
            if inspect.iscoroutine(coro):
                try:
                    asyncio.get_running_loop()
                except RuntimeError:
                    res = asyncio.run(coro)
                else:
                    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                        res = pool.submit(asyncio.run, coro).result()
            else:
                res = coro
        except Exception as exc:  # noqa: BLE001
            return f"hooks test error: {exc}"
        status = "BLOCKED" if res.blocked else ("TIMEOUT" if res.timed_out else f"exit={res.exit_code}")
        excerpt = (res.stdout_text or res.stderr_text or "").strip()
        if len(excerpt) > 300:
            excerpt = excerpt[:300] + "..."
        out = f"hook test {res.hook_id} ({res.event_name}): {status} | {res.duration_ms}ms"
        return f"{out}\n{excerpt}" if excerpt else out

    if action == "runs":
        if manifest is None:
            return f"hooks runs error: active hook source ({source}) is not MFDB-backed"
        limit, err = _parse_bounded_limit(sc.args[1:], "hooks runs", default=10, upper=100)
        if err is not None or limit is None:
            return err or "hooks runs error"
        rows = load_recent_hook_runs_from_mfdb(manifest, limit=limit)
        if not rows:
            return "(no HookRun audit records recorded yet)"
        lines = [f"Recent HookRun audit records ({len(rows)} shown):"]
        for r in rows:
            flag = "BLOCKED" if r.get("blocked") else ("TIMEOUT" if r.get("timed_out") else f"exit={r.get('exit_code')}")
            lines.append(
                f"  {r.get('executed_at', '')} | {r.get('hook_id', '')} | {r.get('event_name', '')} | {flag} | {r.get('duration_ms', 0)}ms"
            )
        return "\n".join(lines)

    return "Usage: /hooks [list|enable <hook_id>|disable <hook_id>|test <hook_id> [target_path]|runs [limit]]"


def _cmd_domains(sc: _SlashContext) -> str:
    runner = getattr(sc.orchestrator, "hook_runner", None) if sc.orchestrator is not None else None
    if runner is None:
        runner = BejsonHookRunner.from_default()
    registry = runner.domain_registry
    action = sc.args[0].lower().strip() if sc.args else "list"

    if action == "list":
        return registry.format_summary()

    if action == "set":
        if len(sc.args) < 2:
            return "Usage: /domains set <d1,d2,...>"
        raw_tags = [p.strip() for arg in sc.args[1:] for p in arg.split(",") if p.strip()]
        setter = getattr(sc.orchestrator, "set_session_domains", None) if sc.orchestrator is not None else None
        if callable(setter) and sc.session_uuid:
            try:
                canon, warns = setter(sc.session_uuid, raw_tags)
            except Exception as exc:  # noqa: BLE001
                return f"domains error: {exc}"
        else:
            try:
                res = registry.resolve_domains(raw_tags, include_global=True, check_conflicts=True)
                canon, warns = res.canonical_domains, res.alias_warnings
            except Exception as exc:  # noqa: BLE001
                return f"domains error: {exc}"
        warn_note = f" (warnings: {'; '.join(warns)})" if warns else ""
        return f"active session domains -> {', '.join(sorted(canon))}{warn_note}"

    if action == "check":
        if len(sc.args) < 2:
            return "Usage: /domains check <relative_path>"
        try:
            full = resolve_confined_path(sc.ws_root, sc.cwd_path, sc.args[1])
        except AgentError as exc:
            return f"domains check denied: {exc}"
        if not full.is_file():
            return f"domains check: file not found: {sc.args[1]}"
        raw_tags = parse_file_domain_header(full)
        if not raw_tags:
            return f"domains check: {sc.args[1]} has no Domains header (defaults to global)"
        try:
            res = registry.resolve_domains(raw_tags, include_global=True, check_conflicts=True)
        except Exception as exc:  # noqa: BLE001
            return f"domains check FAILED for {sc.args[1]}: {exc}"
        warn_note = f" | warnings={'; '.join(res.alias_warnings)}" if res.alias_warnings else ""
        return f"domains check OK: {sc.args[1]} -> {', '.join(sorted(res.canonical_domains))}{warn_note}"

    if action == "propose":
        if len(sc.args) < 3:
            return "Usage: /domains propose <domain_id> <description...>"
        proposed_id = sc.args[1].strip()
        description = " ".join(sc.args[2:]).strip()
        decision = registry.propose_new_domain(proposed_id, description)
        if decision.allowed:
            return f"domain proposal ALLOWED: {proposed_id} ({decision.reason})"
        matches = ", ".join(decision.similar_existing) or "existing domain"
        return f"domain proposal BLOCKED: {proposed_id} -> {decision.reason} (similar: {matches})"

    if action == "audit":
        rows = audit_repo_domain_headers(sc.ws_root, registry)
        exports_dir = (sc.ws_root / "exports").resolve()
        exports_dir.mkdir(parents=True, exist_ok=True)
        report_path = exports_dir / "domain_audit_report.105a.bejson"
        if report_path.is_symlink():
            return "domains audit denied: report destination is a symlink"
        try:
            report_path.resolve().relative_to(exports_dir)
        except ValueError:
            return "domains audit denied: report destination escapes exports/"
        write_domain_audit_bejson(report_path, rows)
        status_counts: Dict[str, int] = {}
        for row in rows:
            status_counts[row.status] = status_counts.get(row.status, 0) + 1
        summary = ", ".join(f"{k}={v}" for k, v in sorted(status_counts.items())) or "none"
        rel_report = report_path.relative_to(sc.ws_root.resolve()).as_posix()
        return f"Domain header audit complete: {len(rows)} file(s) scanned ({summary}) -> {rel_report}"

    return "Usage: /domains [list|set <d1,d2>|check <path>|propose <domain_id> <description>|audit]"
