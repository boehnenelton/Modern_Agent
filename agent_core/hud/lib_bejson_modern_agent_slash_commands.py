# Domains: [global, python, bejson105, libraries_105]
"""
lib_bejson_modern_agent_slash_commands.py | Unified /slash command parser and operator command handler for Desktop HUD, Textual HUD, and Headless CLI | 10109 | 2026-12-19 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | 3a9b7431-62ae-4c87-bc01-8de707f7cad5
"""
from __future__ import annotations
import logging
_AST_AUDIT_LOG = logging.getLogger(__name__)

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
    ("/help [cmd] [--domain|--flag|--file|--search|--examples]", "Show help for slash commands with domain, flag, file, and search filters"),
    ("/commands [--domain <d>] [--flat]", "List all available slash commands grouped by domain"),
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
    ("/memory [list|show|write|dream]", "Inspect, write, or consolidate Three-Tier Skeptical Memory"),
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
    if cmd == "/commands":
        return HudCommand("slash_action", {"name": "commands", "args": args})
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
    if cmd == "/memory":
        return HudCommand("slash_action", {"name": "memory", "args": args})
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
            except Exception as _exc:
                _AST_AUDIT_LOG.debug("suppressed error in %s:%d: %s", __name__, 225, _exc)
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
        except Exception as _exc:
            _AST_AUDIT_LOG.debug("suppressed error in %s:%d: %s", __name__, 260, _exc)
            return None
    sess_map = getattr(orchestrator, "_session_messages", None)
    if isinstance(sess_map, dict) and session_uuid in sess_map:
        return sess_map[session_uuid]
    sm = getattr(orchestrator, "session_manager", None)
    if sm is not None and hasattr(sm, "hydrate_messages"):
        try:
            return list(sm.hydrate_messages(session_uuid))
        except Exception as _exc:
            _AST_AUDIT_LOG.debug("suppressed error in %s:%d: %s", __name__, 269, _exc)
            return None
    return None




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




def _cmd_help(sc: _SlashContext) -> str:
    from agent_core.hud.lib_bejson_modern_agent_slash_help import render_help_output
    return render_help_output(sc)


def _cmd_commands(sc: _SlashContext) -> str:
    from agent_core.hud.lib_bejson_modern_agent_slash_help import render_commands_output
    return render_commands_output(sc)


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
    updated_any = False
    if hasattr(sc.provider, "model_name"):
        sc.provider.model_name = new_model
        updated_any = True
    if hasattr(sc.provider, "model_id"):
        sc.provider.model_id = new_model
        updated_any = True
    if updated_any:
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


def _cmd_memory(sc: _SlashContext) -> str:
    from agent_core.session.lib_bejson_modern_agent_memory_store import ThreeTierMemoryStore

    if sc.config is not None and hasattr(sc.config, "gate_enabled"):
        if not sc.config.gate_enabled("gate.storage.three_tier_memory_enabled", default=True):
            return "Three-Tier Memory is config-gated off (gate.storage.three_tier_memory_enabled=false)."
    data_root = getattr(sc.orchestrator, "data_root_path", None) if sc.orchestrator is not None else None
    store = ThreeTierMemoryStore(Path(data_root) if data_root is not None else (sc.ws_root / "data"))
    sub = sc.args[0].lower() if sc.args else "list"
    if sub == "list":
        entries = store.list_entries()
        if not entries:
            return "Memory index is empty. Use /memory write <topic_key> <summary> :: <content>."
        lines = [f"Memory Topics ({len(entries)}):"]
        for e in entries:
            flag = " [STALE]" if e.stale_flag else ""
            lines.append(f"- {e.topic_key}{flag}: {e.pointer_summary}")
        return "\n".join(lines)
    if sub == "show":
        if len(sc.args) < 2:
            return "Usage: /memory show <topic_key>"
        res = store.read_topic(sc.args[1])
        if res is None:
            return f"Memory topic not found: {sc.args[1]}"
        status = "VERIFIED" if res.sha256_verified else "SHA256_MISMATCH"
        return f"[{res.entry.topic_key}] ({status})\n{res.content_text}"
    if sub == "write":
        if len(sc.args) < 3:
            return "Usage: /memory write <topic_key> <summary> :: <content>"
        topic = sc.args[1]
        rest = " ".join(sc.args[2:])
        if "::" in rest:
            summary, content = rest.split("::", 1)
        else:
            summary, content = rest, rest
        entry = store.write_topic(topic, summary.strip(), content.strip())
        return f"Saved memory topic '{entry.topic_key}' ({entry.topic_relpath}, sha256={entry.content_sha256[:12]})."
    if sub == "dream":
        if sc.config is not None and hasattr(sc.config, "gate_enabled"):
            if not sc.config.gate_enabled("gate.storage.memory_idle_consolidation_enabled", default=True):
                return "Memory idle consolidation is config-gated off (gate.storage.memory_idle_consolidation_enabled=false)."
        rep = store.consolidate(workspace_root=sc.ws_root)
        return (
            f"Memory consolidation complete: total={rep.total_entries}, "
            f"deduped={rep.duplicates_removed}, stale={rep.stale_marked}, "
            f"healthy={rep.healthy_entries} ({rep.job_artifact_relpath})."
        )
    return "Usage: /memory [list|show <topic>|write <topic> <summary> :: <content>|dream]"



from agent_core.hud.lib_bejson_modern_agent_slash_governance import (
    _cmd_domains,
    _cmd_hooks,
    _cmd_plan,
    _parse_bounded_limit,
)
from agent_core.hud.lib_bejson_modern_agent_slash_session_ops import (
    _compact_session_messages,
    _export_session_transcript,
)



SLASH_ACTION_HANDLERS: Dict[str, Callable[[_SlashContext], str]] = {
    "help": _cmd_help,
    "commands": _cmd_commands,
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
    "memory": _cmd_memory,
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
