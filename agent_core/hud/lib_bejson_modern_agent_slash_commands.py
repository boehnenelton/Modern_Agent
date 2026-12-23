# Domains: [global, python, bejson105, libraries_105]
"""
lib_bejson_modern_agent_slash_commands.py | Unified /slash command parser and operator command handler for Desktop HUD, Textual HUD, and Headless CLI | 10109 | 2026-12-19 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | f099b67c-3133-4479-b3c9-b9c34b04f7c2
"""
from __future__ import annotations

import asyncio
import concurrent.futures
import inspect
import json
import re
import shlex
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from agent_core.action.lib_bejson_modern_agent_bejson_tools import validate_bejson_file
from agent_core.action.lib_bejson_modern_agent_domain_registry import (
    audit_repo_domain_headers,
    parse_file_domain_header,
    write_domain_audit_bejson,
)
from agent_core.action.lib_bejson_modern_agent_hook_runner import (
    BejsonHookRunner,
    count_hook_runs_in_mfdb,
    load_recent_hook_runs_from_mfdb,
    set_hook_enabled_in_mfdb,
)
from agent_core.action.lib_bejson_modern_agent_gatekeeper import (
    ACTIVE_PLAN_REL_PATH,
    DUAL_PATH_FS_TOOLS,
    HIGH_RISK_DUAL_PATH_TOOLS,
    HIGH_RISK_FS_PATH_TOOLS,
    HIGH_RISK_WORKSPACE_STATE_TOOLS,
    MUTATING_FS_PATH_TOOLS,
    MUTATING_WORKSPACE_STATE_TOOLS,
    READ_ONLY_FS_TOOLS,
    resolve_confined_path,
)
from agent_core.action.lib_bejson_modern_agent_session_checklist import checklist_view
from agent_core.action.lib_bejson_modern_agent_tool_executor import (
    BUILTIN_TOOL_DECLARATIONS,
    verify_python_syntax_path,
)
from agent_core.action.lib_bejson_modern_agent_tool_handlers import (
    search_workspace_text,
)
from agent_core.action.lib_bejson_modern_agent_workspace_backup import (
    compute_diff_against_latest_backup,
    create_checkpoint,
    list_backups,
    list_checkpoints,
    restore_backup_or_checkpoint,
)
from agent_core.lib_bejson_modern_agent_errors import AgentError
from agent_core.primitives.lib_bejson_modern_agent_atomic_writer import atomic_replace_file_content
from agent_core.primitives.lib_bejson_modern_agent_core_bootstrap import (
    core_add_record_105,
    core_atomic_write,
    core_create_105a,
    core_define_field,
    core_validate,
    utc_now_iso,
)
from agent_core.spi.lib_bejson_modern_agent_interfaces import (
    AtomicWriterInterface,
    ProviderMessage,
)
from agent_core.spi.lib_bejson_modern_agent_hud_interfaces import (
    HudCommand,
    HudSnapshot,
)

HUD_VIEWPORT_DESKTOP = "desktop"
HUD_VIEWPORT_DESKTOP_TEXTUAL = "desktop-textual"
HUD_VIEWPORT_HEADLESS = "headless"
HUD_VIEWPORT_MOBILE = "mobile"

VERSION = 10109

SLASH_COMMAND_HELP: Tuple[Tuple[str, str], ...] = (
    ("/help", "Show available interactive slash commands"),
    ("/status", "Show session, cwd, model, gate, dry-run, and backup status"),
    ("/cd <path>", "Change session-confined working directory"),
    ("/model [id]", "Show or switch active provider model"),
    ("/engine [subsys comp cls]", "Show active engines or hot-swap an engine when IDLE"),
    ("/dryrun [on|off]", "Toggle mutating-tool dry-run simulation mode"),
    ("/plan [on|off|approve|show]", "Toggle read-only Plan Mode (writes restricted to dev/active_plan.md)"),
    ("/hooks [list|enable|disable|test|runs]", "Manage BEJSON MFDB lifecycle hooks, test-run by ID, or inspect HookRun audit log"),
    ("/domains [list|set|check|propose|audit]", "Manage canonical domains, propose new domains, or run BEJSON 105a header audit"),
    ("/gate [level]", "Show or set Gatekeeper confirmation risk threshold"),
    ("/diff <path>", "Show unified diff against latest pre-write backup"),
    ("/backups [limit]", "List recent pre-write backup snapshots in the workspace"),
    ("/checkpoint <label>", "Create a named rollback checkpoint snapshot in the workspace"),
    ("/checkpoints [limit]", "List named rollback checkpoints in the workspace"),
    ("/rollback [id|label]", "Restore latest backup, backup_id, or named checkpoint"),
    ("/export [md|bejson] [file]", "Export active session transcript to exports/ (Markdown or BEJSON 105a)"),
    ("/compact [keep_turns]", "Compact older session messages into a summary to free context"),
    ("/grep [-F] <pattern> [path]", "Workspace-confined text/regex search without spending LLM tokens"),
    ("/validate <path>", "Validate a BEJSON 105/105a/105SF file in the workspace"),
    ("/syntax [path]", "Run zero-execution ast.parse Python syntax check on a file or directory"),
    ("/tools [filter]", "List registered agent tools and their Gatekeeper risk levels"),
    ("/checklist", "Show active BEJSON 105a session checklist"),
    ("/hud <mode>", "Switch HUD viewport (mobile|desktop|desktop-textual|headless)"),
    ("/engines | /sessions | /slots | /config", "Open corresponding HUD panel slot"),
    ("/thinking | /clear | /exit", "Toggle thinking, clear transcript, or quit"),
)


def _tool_risk_label(tool_name: str) -> str:
    if tool_name == "bash":
        return "DYNAMIC"
    if tool_name in READ_ONLY_FS_TOOLS:
        return "READ_ONLY"
    if tool_name in HIGH_RISK_FS_PATH_TOOLS or tool_name in HIGH_RISK_DUAL_PATH_TOOLS or tool_name in HIGH_RISK_WORKSPACE_STATE_TOOLS:
        return "HIGH"
    if tool_name in MUTATING_FS_PATH_TOOLS or tool_name in DUAL_PATH_FS_TOOLS or tool_name in MUTATING_WORKSPACE_STATE_TOOLS:
        return "MEDIUM"
    return "UNKNOWN"


def parse_operator_slash_command(raw_line: str, snapshot: Optional[HudSnapshot] = None) -> Optional[HudCommand]:
    """Parse an operator /slash command line into a HudCommand (or None if not a slash command)."""
    text = str(raw_line or "").strip()
    if not text.startswith("/"):
        return None
    try:
        parts = shlex.split(text)
    except ValueError:
        parts = text.split()
    if not parts:
        return None
    cmd = parts[0].lower()
    args = parts[1:]

    if cmd == "/exit":
        return HudCommand("quit", {})
    if cmd == "/thinking":
        return HudCommand("toggle_thinking", {})
    if cmd == "/clear":
        return HudCommand("clear_transcript", {})
    if cmd == "/hud":
        target = args[0].lower() if args else HUD_VIEWPORT_DESKTOP
        if target in (HUD_VIEWPORT_MOBILE, HUD_VIEWPORT_DESKTOP, HUD_VIEWPORT_DESKTOP_TEXTUAL, HUD_VIEWPORT_HEADLESS):
            return HudCommand("switch_viewport", {"target": target})
        return HudCommand("slash_action", {"name": "help", "args": []})
    if cmd == "/engines":
        return HudCommand("select_slot", {"slot_id": "slot.engine_router"})
    if cmd == "/sessions":
        return HudCommand("select_slot", {"slot_id": "slot.sessions"})
    if cmd == "/slots":
        return HudCommand("select_slot", {"slot_id": "slot.conversation"})
    if cmd == "/config":
        return HudCommand("select_slot", {"slot_id": "slot.config_gates"})
    if cmd == "/help":
        return HudCommand("slash_action", {"name": "help", "args": args})
    if cmd == "/status":
        return HudCommand("slash_action", {"name": "status", "args": args})
    if cmd == "/cd":
        return HudCommand("slash_action", {"name": "cd", "args": args})
    if cmd == "/model":
        return HudCommand("slash_action", {"name": "model", "args": args})
    if cmd == "/engine":
        if len(args) >= 3:
            return HudCommand("swap_engine", {"subsystem": args[0], "component": args[1], "class_path": args[2]})
        return HudCommand("slash_action", {"name": "engine", "args": args})
    if cmd == "/dryrun":
        return HudCommand("slash_action", {"name": "dryrun", "args": args})
    if cmd == "/plan":
        return HudCommand("slash_action", {"name": "plan", "args": args})
    if cmd == "/hooks":
        return HudCommand("slash_action", {"name": "hooks", "args": args})
    if cmd == "/domains":
        return HudCommand("slash_action", {"name": "domains", "args": args})
    if cmd == "/gate":
        return HudCommand("slash_action", {"name": "gate", "args": args})
    if cmd == "/diff":
        return HudCommand("slash_action", {"name": "diff", "args": args})
    if cmd == "/backups":
        return HudCommand("slash_action", {"name": "backups", "args": args})
    if cmd == "/checkpoint":
        return HudCommand("slash_action", {"name": "checkpoint", "args": args})
    if cmd == "/checkpoints":
        return HudCommand("slash_action", {"name": "checkpoints", "args": args})
    if cmd == "/export":
        return HudCommand("slash_action", {"name": "export", "args": args})
    if cmd == "/compact":
        return HudCommand("slash_action", {"name": "compact", "args": args})
    if cmd == "/grep":
        return HudCommand("slash_action", {"name": "grep", "args": args})
    if cmd == "/rollback":
        return HudCommand("slash_action", {"name": "rollback", "args": args})
    if cmd == "/validate":
        return HudCommand("slash_action", {"name": "validate", "args": args})
    if cmd == "/syntax":
        return HudCommand("slash_action", {"name": "syntax", "args": args})
    if cmd == "/tools":
        return HudCommand("slash_action", {"name": "tools", "args": args})
    if cmd == "/checklist":
        return HudCommand("slash_action", {"name": "checklist", "args": args})
    return HudCommand("slash_action", {"name": "unknown", "raw": cmd, "args": args})


def _resolve_session_and_workspace(orchestrator: Any, session_uuid: str) -> Tuple[Optional[Any], Path, Path]:
    ws_root = Path(".").resolve()
    cwd_path = ws_root
    ctx = None
    sm = getattr(orchestrator, "session_manager", None) if orchestrator is not None else None
    if sm is not None and session_uuid:
        try:
            ctx = sm.get_session(session_uuid)
            ws_root = Path(ctx.workspace_root_path).resolve()
            cwd_path = Path(ctx.working_directory_path).resolve()
        except Exception:
            ctx = None
    if ctx is None and orchestrator is not None and session_uuid:
        ws_fn = getattr(orchestrator, "workspace_for_session", None)
        if callable(ws_fn):
            try:
                ws_root = Path(ws_fn(session_uuid)).resolve()
                cwd_path = ws_root
            except Exception:
                pass
    return ctx, ws_root, cwd_path


def _resolve_gatekeeper(orchestrator: Any) -> Optional[Any]:
    if orchestrator is None:
        return None
    gk = getattr(orchestrator, "gatekeeper", None)
    if gk is not None:
        return gk
    te = getattr(orchestrator, "tool_executor", None)
    return getattr(te, "gatekeeper", None) if te is not None else None


def _resolve_provider(orchestrator: Any) -> Optional[Any]:
    if orchestrator is None:
        return None
    prov = getattr(orchestrator, "provider_transport", None)
    if prov is not None and hasattr(prov, "inner_transport"):
        return prov.inner_transport
    return prov


_SAFE_EXPORT_FILENAME_RE = re.compile(r"^[A-Za-z0-9._-]+$")


def _resolve_session_messages(orchestrator: Any, session_uuid: str) -> Optional[List[ProviderMessage]]:
    """Return the live session message list (or hydrated copy) if available."""
    if orchestrator is None or not session_uuid:
        return None
    getter = getattr(orchestrator, "get_session_messages", None)
    if callable(getter):
        try:
            return getter(session_uuid)
        except Exception:
            return None
    sess_map = getattr(orchestrator, "_session_messages", None)
    if isinstance(sess_map, dict) and session_uuid in sess_map:
        return sess_map[session_uuid]
    sm = getattr(orchestrator, "session_manager", None)
    if sm is not None and hasattr(sm, "hydrate_messages"):
        try:
            return list(sm.hydrate_messages(session_uuid))
        except Exception:
            return None
    return None


def _export_session_transcript(
    ws_root: Path,
    session_uuid: str,
    messages: List[ProviderMessage],
    fmt: str,
    requested_filename: str = "",
) -> Tuple[bool, str]:
    """Atomically export active session messages to exports/ as Markdown or strict BEJSON 105a."""
    fmt_norm = fmt.strip().lower()
    if fmt_norm in ("markdown", "md"):
        fmt_norm = "md"
    elif fmt_norm in ("bejson", "105a", "json"):
        fmt_norm = "bejson"
    else:
        return False, f"export error: unsupported format {fmt!r} (use md or bejson)"

    exports_dir = (ws_root / "exports").resolve()
    exports_dir.mkdir(parents=True, exist_ok=True)
    ts_slug = utc_now_iso().replace(":", "").replace("-", "").replace(".", "")[:15]
    sess_slug = re.sub(r"[^A-Za-z0-9_-]", "", (session_uuid or "session")[:12]) or "session"
    default_ext = ".md" if fmt_norm == "md" else ".105a.bejson"

    if requested_filename:
        clean_name = Path(requested_filename).name
        if clean_name != requested_filename or not _SAFE_EXPORT_FILENAME_RE.match(clean_name) or clean_name in (".", ".."):
            return False, f"export denied: filename {requested_filename!r} must be a simple filename inside exports/"
        if fmt_norm == "bejson" and not clean_name.endswith(".bejson"):
            clean_name = f"{clean_name}.105a.bejson"
        elif fmt_norm == "md" and not clean_name.endswith(".md"):
            clean_name = f"{clean_name}.md"
        filename = clean_name
    else:
        filename = f"transcript_{sess_slug}_{ts_slug}{default_ext}"

    dest = (exports_dir / filename).resolve()
    try:
        dest.relative_to(exports_dir)
    except ValueError:
        return False, f"export denied: path escapes exports/ directory"

    exported_at = utc_now_iso()
    if fmt_norm == "md":
        md_lines = [
            f"# Session Transcript ({session_uuid or 'unknown'})",
            f"- Exported UTC: `{exported_at}`",
            f"- Messages: `{len(messages)}`",
            "",
        ]
        for idx, msg in enumerate(messages, start=1):
            role = str(getattr(msg, "actor_role_enum", "unknown") or "unknown")
            tool_name = str(getattr(msg, "tool_result_tool_name", "") or "")
            header = f"## {idx}. {role}" + (f" ({tool_name})" if tool_name else "")
            md_lines.append(header)
            body = str(getattr(msg, "content_text", "") or "").strip()
            if body:
                max_tildes = max((len(m.group(0)) for m in re.finditer(r"~+", body)), default=2)
                fence = "~" * max(3, max_tildes + 1)
                md_lines.append(f"{fence}text")
                md_lines.append(body)
                md_lines.append(fence)
            tool_calls = getattr(msg, "tool_calls", ()) or ()
            if tool_calls:
                for tc in tool_calls:
                    tc_name = re.sub(r"[`\r\n]", "", str(getattr(tc, "tool_name", "tool") or "tool"))
                    tc_id = re.sub(r"[`\r\n]", "", str(getattr(tc, "call_identifier", "") or ""))
                    md_lines.append(f"- tool_call: `{tc_name}` (`{tc_id}`)")
            md_lines.append("")
        atomic_replace_file_content(dest, ("\n".join(md_lines)).encode("utf-8"))
    else:
        doc = core_create_105a("SessionTranscriptExport", [])
        doc["Session_UUID"] = str(session_uuid or "")
        doc["Exported_UTC"] = exported_at
        doc["Message_Count"] = len(messages)
        for fname, ftype in (
            ("message_index", "integer"),
            ("actor_role_enum", "string"),
            ("tool_name", "string"),
            ("tool_call_count", "integer"),
            ("content_text", "string"),
        ):
            core_define_field(doc, fname, ftype)
        for idx, msg in enumerate(messages, start=1):
            role = str(getattr(msg, "actor_role_enum", "unknown") or "unknown")
            tool_name = str(getattr(msg, "tool_result_tool_name", "") or "")
            tool_calls = getattr(msg, "tool_calls", ()) or ()
            body = str(getattr(msg, "content_text", "") or "")
            core_add_record_105(doc, [idx, role, tool_name, len(tool_calls), body])
        core_validate(doc)
        core_atomic_write(str(dest), doc)

    rel_display = dest.relative_to(ws_root.resolve()).as_posix()
    return True, f"Exported {len(messages)} message(s) ({fmt_norm}) -> {rel_display}"


def _compact_session_messages(
    orchestrator: Any,
    session_uuid: str,
    keep_tail: int = 4,
) -> Tuple[bool, str]:
    """Compact older in-memory session messages into a single summary message."""
    messages = _resolve_session_messages(orchestrator, session_uuid)
    if messages is None:
        return False, "compact error: no active session attached"
    keep = max(1, min(50, int(keep_tail)))
    before_count = len(messages)
    if before_count <= keep:
        return True, f"No compaction needed ({before_count} message(s) <= keep_tail={keep})."

    before_chars = sum(len(str(getattr(m, "content_text", "") or "")) for m in messages)
    older = messages[:-keep]
    tail = messages[-keep:]

    role_counts: dict[str, int] = {}
    highlights: List[str] = []
    for msg in older:
        role = str(getattr(msg, "actor_role_enum", "unknown") or "unknown")
        role_counts[role] = role_counts.get(role, 0) + 1
        snippet = " ".join(str(getattr(msg, "content_text", "") or "").split())
        if snippet and len(highlights) < 8:
            highlights.append(f"- [{role}] {snippet[:140]}")

    summary_lines = [
        f"[COMPACTED CONTEXT SUMMARY | {utc_now_iso()}]",
        f"Compacted {len(older)} earlier message(s): "
        + ", ".join(f"{r}={c}" for r, c in sorted(role_counts.items())),
    ]
    if highlights:
        summary_lines.append("Key earlier excerpts:")
        summary_lines.extend(highlights)
    summary_text = "\n".join(summary_lines)

    compacted_list = [
        ProviderMessage(actor_role_enum="USER", content_text=summary_text),
        *tail,
    ]
    sess_map = getattr(orchestrator, "_session_messages", None)
    if isinstance(sess_map, dict):
        sess_map[session_uuid] = compacted_list

    after_chars = sum(len(str(getattr(m, "content_text", "") or "")) for m in compacted_list)
    return (
        True,
        f"Compacted session {session_uuid[:12]}: {before_count} -> {len(compacted_list)} message(s) "
        f"({before_chars} -> {after_chars} chars, kept last {keep}).",
    )


@dataclass(frozen=True)
class _SlashContext:
    args: List[str]
    orchestrator: Any
    session_uuid: str
    config: Any
    raw: str
    session_ctx: Any
    ws_root: Path
    cwd_path: Path
    gatekeeper: Any
    provider: Any


class _AtomicRollbackWriter(AtomicWriterInterface):
    """Module-level atomic writer adapter for /rollback restores."""

    def replace_content(self, destination_file_path: Path, payload_bytes: bytes) -> None:
        atomic_replace_file_content(destination_file_path, payload_bytes)

    def write_document(self, destination_file_path: Path, document: dict) -> None:
        atomic_replace_file_content(destination_file_path, json.dumps(document, indent=2).encode("utf-8"))


def _parse_bounded_limit(
    args: List[str], command_name: str, default: int = 20, upper: int = 200
) -> Tuple[Optional[int], Optional[str]]:
    if not args:
        return default, None
    try:
        return max(1, min(upper, int(args[0]))), None
    except ValueError:
        return None, f"{command_name} error: invalid limit {args[0]!r}"


def _cmd_help(sc: _SlashContext) -> str:
    return "\n".join(f"{cmd:<38} {desc}" for cmd, desc in SLASH_COMMAND_HELP)


def _cmd_status(sc: _SlashContext) -> str:
    prov, gk = sc.provider, sc.gatekeeper
    model_name = getattr(prov, "model_name", "unknown") if prov is not None else "unknown"
    provider_name = getattr(prov, "provider_name", type(prov).__name__ if prov is not None else "none")
    dry_run = getattr(gk, "dry_run_mode", False) if gk is not None else False
    plan_on = getattr(gk, "plan_mode", False) if gk is not None else False
    gate_lvl = getattr(gk, "require_confirmation_from", "UNKNOWN") if gk is not None else "UNKNOWN"
    backups_cnt = len(list_backups(sc.ws_root))
    return "\n".join([
        f"Session: {sc.session_uuid or 'none'}",
        f"Workspace: {sc.ws_root}",
        f"CWD: {sc.cwd_path}",
        f"Provider/Model: {provider_name} / {model_name}",
        f"Gatekeeper: confirm>={gate_lvl} | dry_run={'ON' if dry_run else 'OFF'} | plan_mode={'ON' if plan_on else 'OFF'}",
        f"Backups recorded: {backups_cnt}",
    ])


def _cmd_cd(sc: _SlashContext) -> str:
    if not sc.args:
        return f"CWD: {sc.cwd_path}"
    try:
        new_cwd = resolve_confined_path(sc.ws_root, sc.cwd_path, sc.args[0])
    except AgentError as exc:
        return f"cd denied: {exc}"
    if not new_cwd.is_dir():
        return f"cd error: directory not found: {new_cwd.name}"
    sm = getattr(sc.orchestrator, "session_manager", None) if sc.orchestrator is not None else None
    if sm is not None and sc.session_ctx is not None and hasattr(sm, "update_context"):
        try:
            sm.update_context(sc.session_uuid, sc.session_ctx.expected_version, new_cwd, dict(sc.session_ctx.environment))
        except Exception as exc:
            return f"cd failed updating session: {exc}"
    return f"CWD -> {new_cwd}"


def _cmd_model(sc: _SlashContext) -> str:
    if sc.provider is None:
        return "no provider transport attached"
    if not sc.args:
        return f"Active model: {getattr(sc.provider, 'model_name', 'unknown')}"
    new_model = str(sc.args[0]).strip()
    if hasattr(sc.provider, "model_name"):
        sc.provider.model_name = new_model
        return f"Active model switched -> {new_model}"
    return f"provider {type(sc.provider).__name__} does not support live model switching"


def _cmd_engine(sc: _SlashContext) -> str:
    if sc.config is None:
        return "Usage: /engine <subsystem> <component> <class_path>"
    rows = [
        f"{key} -> {sc.config.get(key)}"
        for key in sorted(sc.config.all_keys())
        if key.endswith(".implementation")
    ]
    return "\n".join(rows[:20]) if rows else "no engines configured"


def _cmd_dryrun(sc: _SlashContext) -> str:
    gk = sc.gatekeeper
    if gk is None or not hasattr(gk, "set_dry_run"):
        return "gatekeeper does not support dry-run mode"
    if not sc.args:
        new_state = gk.set_dry_run(not getattr(gk, "dry_run_mode", False))
    else:
        new_state = gk.set_dry_run(sc.args[0].lower() in ("on", "true", "1", "yes"))
    return f"dry_run -> {'ON' if new_state else 'OFF'}"


def _cmd_gate(sc: _SlashContext) -> str:
    gk = sc.gatekeeper
    if gk is None or not hasattr(gk, "set_require_confirmation_from"):
        return "gatekeeper does not support live threshold adjustment"
    if not sc.args:
        return f"Gatekeeper confirm threshold: {getattr(gk, 'require_confirmation_from', 'UNKNOWN')}"
    try:
        lvl = gk.set_require_confirmation_from(sc.args[0])
        return f"Gatekeeper confirm threshold -> {lvl}"
    except ValueError as exc:
        return f"gate error: {exc}"


def _cmd_diff(sc: _SlashContext) -> str:
    if not sc.args:
        return "Usage: /diff <path>"
    try:
        target = resolve_confined_path(sc.ws_root, sc.cwd_path, sc.args[0])
    except AgentError as exc:
        return f"diff denied: {exc}"
    _, diff_text = compute_diff_against_latest_backup(sc.ws_root, target)
    return diff_text


def _cmd_backups(sc: _SlashContext) -> str:
    limit, err = _parse_bounded_limit(sc.args, "backups")
    if err is not None or limit is None:
        return err or "backups error"
    items = list_backups(sc.ws_root)
    if not items:
        return "(no backups recorded)"
    recent = list(reversed(items[-limit:]))
    return "\n".join(
        f"{b['backup_id']} | {b['timestamp_utc']} | {b['tool_name']} | {b['relative_path']} | sha256={b['sha256_before'][:12]}"
        for b in recent
    )


def _cmd_checkpoint(sc: _SlashContext) -> str:
    if not sc.args:
        return "Usage: /checkpoint <label>"
    _, msg = create_checkpoint(sc.ws_root, " ".join(sc.args).strip())
    return msg


def _cmd_export(sc: _SlashContext) -> str:
    messages = _resolve_session_messages(sc.orchestrator, sc.session_uuid)
    if messages is None:
        return "export error: no active session attached"
    fmt = sc.args[0] if sc.args else "md"
    filename = sc.args[1] if len(sc.args) >= 2 else ""
    _, msg = _export_session_transcript(sc.ws_root, sc.session_uuid, messages, fmt, filename)
    return msg


def _cmd_compact(sc: _SlashContext) -> str:
    keep_tail = 4
    if sc.args:
        try:
            keep_tail = int(sc.args[0])
        except ValueError:
            return f"compact error: invalid keep_turns {sc.args[0]!r}"
    _, msg = _compact_session_messages(sc.orchestrator, sc.session_uuid, keep_tail=keep_tail)
    return msg


def _cmd_grep(sc: _SlashContext) -> str:
    if not sc.args:
        return "Usage: /grep [-F] <pattern> [path]"
    use_regex = True
    grep_args = list(sc.args)
    if grep_args and grep_args[0] == "-F":
        use_regex = False
        grep_args = grep_args[1:]
    if not grep_args:
        return "Usage: /grep [-F] <pattern> [path]"
    pattern = grep_args[0]
    rel_path = grep_args[1] if len(grep_args) >= 2 else "."
    try:
        _, output = search_workspace_text(
            sc.ws_root, sc.cwd_path, pattern, rel_path, use_regex=use_regex, max_matches=50
        )
        return output
    except AgentError as exc:
        return f"grep denied: {exc}"


def _cmd_checkpoints(sc: _SlashContext) -> str:
    limit, err = _parse_bounded_limit(sc.args, "checkpoints")
    if err is not None or limit is None:
        return err or "checkpoints error"
    items = list_checkpoints(sc.ws_root)
    if not items:
        return "(no checkpoints recorded)"
    recent = list(reversed(items[-limit:]))
    return "\n".join(
        f"{cp['label']} | {cp['timestamp_utc']} | {cp['file_count']} file(s)"
        for cp in recent
    )


def _cmd_validate(sc: _SlashContext) -> str:
    if not sc.args:
        return "Usage: /validate <path>"
    try:
        target = resolve_confined_path(sc.ws_root, sc.cwd_path, sc.args[0])
    except AgentError as exc:
        return f"validate denied: {exc}"
    _, msg = validate_bejson_file(target)
    return msg


def _cmd_syntax(sc: _SlashContext) -> str:
    raw_target = sc.args[0] if sc.args else "."
    try:
        target = resolve_confined_path(sc.ws_root, sc.cwd_path, raw_target)
    except AgentError as exc:
        return f"syntax denied: {exc}"
    _, msg = verify_python_syntax_path(sc.ws_root, target)
    return msg


def _cmd_tools(sc: _SlashContext) -> str:
    flt = str(sc.args[0]).strip().lower() if sc.args else ""
    matched = []
    for td in BUILTIN_TOOL_DECLARATIONS:
        if flt and flt not in td.tool_name.lower() and flt not in td.description_text.lower():
            continue
        risk = _tool_risk_label(td.tool_name)
        matched.append(f"{td.tool_name:<22} [{risk:<9}] {td.description_text}")
    if not matched:
        return f"(no tools matching {flt!r})"
    return f"Registered tools ({len(matched)}/{len(BUILTIN_TOOL_DECLARATIONS)}):\n" + "\n".join(matched)


def _cmd_rollback(sc: _SlashContext) -> str:
    target_id = sc.args[0] if sc.args else ""
    _, msg = restore_backup_or_checkpoint(sc.ws_root, target_id, _AtomicRollbackWriter())
    return msg


def _cmd_checklist(sc: _SlashContext) -> str:
    return checklist_view(sc.ws_root)


def _cmd_plan(sc: _SlashContext) -> str:
    gk = sc.gatekeeper
    plan_path = sc.ws_root / ACTIVE_PLAN_REL_PATH
    action = sc.args[0].lower().strip() if sc.args else "status"

    if action == "show":
        if not plan_path.is_file():
            return f"No active plan drafted yet at {ACTIVE_PLAN_REL_PATH.as_posix()}."
        text = plan_path.read_text(encoding="utf-8", errors="replace")
        if len(text) > 16000:
            return text[:16000] + f"\n... [truncated {len(text) - 16000} chars]"
        return text or f"{ACTIVE_PLAN_REL_PATH.as_posix()} is empty."

    if action == "status":
        plan_on = bool(getattr(gk, "plan_mode", False)) if gk is not None else False
        if plan_path.is_file():
            content = plan_path.read_text(encoding="utf-8", errors="replace")
            plan_info = f"{ACTIVE_PLAN_REL_PATH.as_posix()} ({len(content.splitlines())} lines, {len(content)} chars)"
        else:
            plan_info = f"{ACTIVE_PLAN_REL_PATH.as_posix()} (not yet created)"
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


SLASH_ACTION_HANDLERS: Dict[str, Callable[[_SlashContext], str]] = {
    "help": _cmd_help,
    "status": _cmd_status,
    "cd": _cmd_cd,
    "model": _cmd_model,
    "engine": _cmd_engine,
    "dryrun": _cmd_dryrun,
    "plan": _cmd_plan,
    "hooks": _cmd_hooks,
    "domains": _cmd_domains,
    "gate": _cmd_gate,
    "diff": _cmd_diff,
    "backups": _cmd_backups,
    "checkpoint": _cmd_checkpoint,
    "export": _cmd_export,
    "compact": _cmd_compact,
    "grep": _cmd_grep,
    "checkpoints": _cmd_checkpoints,
    "validate": _cmd_validate,
    "syntax": _cmd_syntax,
    "tools": _cmd_tools,
    "rollback": _cmd_rollback,
    "checklist": _cmd_checklist,
}


def execute_operator_slash_action(
    name: str,
    args: List[str],
    *,
    orchestrator: Any = None,
    session_uuid: str = "",
    config: Any = None,
    raw: str = "",
) -> str:
    """Execute an operator slash action via O(1) handler dispatch."""
    handler = SLASH_ACTION_HANDLERS.get(name)
    if handler is None:
        return f"Unknown command: {raw or name}. Type /help for available commands."
    ctx, ws_root, cwd_path = _resolve_session_and_workspace(orchestrator, session_uuid)
    slash_ctx = _SlashContext(
        args=args,
        orchestrator=orchestrator,
        session_uuid=session_uuid,
        config=config,
        raw=raw,
        session_ctx=ctx,
        ws_root=ws_root,
        cwd_path=cwd_path,
        gatekeeper=_resolve_gatekeeper(orchestrator),
        provider=_resolve_provider(orchestrator),
    )
    return handler(slash_ctx)
