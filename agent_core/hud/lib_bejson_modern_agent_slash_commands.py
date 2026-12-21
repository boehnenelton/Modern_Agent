# Domains: [global, python, data_bejson, libraries_105]
"""
lib_bejson_modern_agent_slash_commands.py | Unified /slash command parser and operator command handler for Desktop HUD, Textual HUD, and Headless CLI | 10109 | 2026-12-19 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | a6d3a384-a814-4a6e-aaa7-0de914bef8b6
"""
from __future__ import annotations

import re
import shlex
from pathlib import Path
from typing import Any, List, Optional, Tuple

from agent_core.action.lib_bejson_modern_agent_bejson_tools import validate_bejson_file
from agent_core.action.lib_bejson_modern_agent_gatekeeper import (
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
    if prov is not None and hasattr(prov, "_inner"):
        return prov._inner
    return prov


_SAFE_EXPORT_FILENAME_RE = re.compile(r"^[A-Za-z0-9._-]+$")


def _resolve_session_messages(orchestrator: Any, session_uuid: str) -> Optional[List[ProviderMessage]]:
    """Return the live session message list (or hydrated copy) if available."""
    if orchestrator is None or not session_uuid:
        return None
    sess_map = getattr(orchestrator, "_session_messages", None)
    if isinstance(sess_map, dict) and session_uuid in sess_map:
        return sess_map[session_uuid]
    hydrator = getattr(orchestrator, "_hydrate_messages_from_turns", None)
    if callable(hydrator):
        try:
            msgs = list(hydrator(session_uuid))
            if isinstance(sess_map, dict):
                sess_map[session_uuid] = msgs
            return msgs
        except Exception:
            return None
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
                md_lines.append(body)
            tool_calls = getattr(msg, "tool_calls", ()) or ()
            if tool_calls:
                for tc in tool_calls:
                    tc_name = getattr(tc, "tool_name", "tool")
                    tc_id = getattr(tc, "call_identifier", "")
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


def execute_operator_slash_action(
    name: str,
    args: List[str],
    *,
    orchestrator: Any = None,
    session_uuid: str = "",
    config: Any = None,
    raw: str = "",
) -> str:
    """Execute an operator slash action and return a concise human-readable status message."""
    ctx, ws_root, cwd_path = _resolve_session_and_workspace(orchestrator, session_uuid)
    gk = _resolve_gatekeeper(orchestrator)
    prov = _resolve_provider(orchestrator)

    if name == "help":
        return "\n".join(f"{cmd:<38} {desc}" for cmd, desc in SLASH_COMMAND_HELP)

    if name == "status":
        model_name = getattr(prov, "model_name", "unknown") if prov is not None else "unknown"
        provider_name = getattr(prov, "provider_name", type(prov).__name__ if prov is not None else "none")
        dry_run = getattr(gk, "dry_run_mode", False) if gk is not None else False
        gate_lvl = getattr(gk, "require_confirmation_from", "UNKNOWN") if gk is not None else "UNKNOWN"
        backups_cnt = len(list_backups(ws_root))
        lines = [
            f"Session: {session_uuid or 'none'}",
            f"Workspace: {ws_root}",
            f"CWD: {cwd_path}",
            f"Provider/Model: {provider_name} / {model_name}",
            f"Gatekeeper: confirm>={gate_lvl} | dry_run={'ON' if dry_run else 'OFF'}",
            f"Backups recorded: {backups_cnt}",
        ]
        return "\n".join(lines)

    if name == "cd":
        if not args:
            return f"CWD: {cwd_path}"
        try:
            new_cwd = resolve_confined_path(ws_root, cwd_path, args[0])
        except AgentError as exc:
            return f"cd denied: {exc}"
        if not new_cwd.is_dir():
            return f"cd error: directory not found: {new_cwd.name}"
        sm = getattr(orchestrator, "session_manager", None) if orchestrator is not None else None
        if sm is not None and ctx is not None and hasattr(sm, "update_context"):
            try:
                sm.update_context(session_uuid, ctx.expected_version, new_cwd, dict(ctx.environment))
            except Exception as exc:
                return f"cd failed updating session: {exc}"
        return f"CWD -> {new_cwd}"

    if name == "model":
        if prov is None:
            return "no provider transport attached"
        if not args:
            return f"Active model: {getattr(prov, 'model_name', 'unknown')}"
        new_model = str(args[0]).strip()
        if hasattr(prov, "model_name"):
            prov.model_name = new_model
            return f"Active model switched -> {new_model}"
        return f"provider {type(prov).__name__} does not support live model switching"

    if name == "engine":
        if config is None:
            return "Usage: /engine <subsystem> <component> <class_path>"
        rows = []
        for key in sorted(config.all_keys()):
            if key.endswith(".implementation"):
                rows.append(f"{key} -> {config.get(key)}")
        return "\n".join(rows[:20]) if rows else "no engines configured"

    if name == "dryrun":
        if gk is None or not hasattr(gk, "set_dry_run"):
            return "gatekeeper does not support dry-run mode"
        if not args:
            new_state = gk.set_dry_run(not getattr(gk, "dry_run_mode", False))
        else:
            val = args[0].lower()
            new_state = gk.set_dry_run(val in ("on", "true", "1", "yes"))
        return f"dry_run -> {'ON' if new_state else 'OFF'}"

    if name == "gate":
        if gk is None or not hasattr(gk, "set_require_confirmation_from"):
            return "gatekeeper does not support live threshold adjustment"
        if not args:
            return f"Gatekeeper confirm threshold: {getattr(gk, 'require_confirmation_from', 'UNKNOWN')}"
        try:
            lvl = gk.set_require_confirmation_from(args[0])
            return f"Gatekeeper confirm threshold -> {lvl}"
        except ValueError as exc:
            return f"gate error: {exc}"

    if name == "diff":
        if not args:
            return "Usage: /diff <path>"
        try:
            target = resolve_confined_path(ws_root, cwd_path, args[0])
        except AgentError as exc:
            return f"diff denied: {exc}"
        _, diff_text = compute_diff_against_latest_backup(ws_root, target)
        return diff_text

    if name == "backups":
        limit = 20
        if args:
            try:
                limit = max(1, min(200, int(args[0])))
            except ValueError:
                return f"backups error: invalid limit {args[0]!r}"
        items = list_backups(ws_root)
        if not items:
            return "(no backups recorded)"
        recent = list(reversed(items[-limit:]))
        return "\n".join(
            f"{b['backup_id']} | {b['timestamp_utc']} | {b['tool_name']} | {b['relative_path']} | sha256={b['sha256_before'][:12]}"
            for b in recent
        )

    if name == "checkpoint":
        if not args:
            return "Usage: /checkpoint <label>"
        label = " ".join(args).strip()
        _, msg = create_checkpoint(ws_root, label)
        return msg

    if name == "export":
        messages = _resolve_session_messages(orchestrator, session_uuid)
        if messages is None:
            return "export error: no active session attached"
        fmt = args[0] if args else "md"
        filename = args[1] if len(args) >= 2 else ""
        _, msg = _export_session_transcript(ws_root, session_uuid, messages, fmt, filename)
        return msg

    if name == "compact":
        keep_tail = 4
        if args:
            try:
                keep_tail = int(args[0])
            except ValueError:
                return f"compact error: invalid keep_turns {args[0]!r}"
        _, msg = _compact_session_messages(orchestrator, session_uuid, keep_tail=keep_tail)
        return msg

    if name == "grep":
        if not args:
            return "Usage: /grep [-F] <pattern> [path]"
        use_regex = True
        grep_args = list(args)
        if grep_args and grep_args[0] == "-F":
            use_regex = False
            grep_args = grep_args[1:]
        if not grep_args:
            return "Usage: /grep [-F] <pattern> [path]"
        pattern = grep_args[0]
        rel_path = grep_args[1] if len(grep_args) >= 2 else "."
        try:
            _, output = search_workspace_text(
                ws_root, cwd_path, pattern, rel_path, use_regex=use_regex, max_matches=50
            )
            return output
        except AgentError as exc:
            return f"grep denied: {exc}"

    if name == "checkpoints":
        limit = 20
        if args:
            try:
                limit = max(1, min(200, int(args[0])))
            except ValueError:
                return f"checkpoints error: invalid limit {args[0]!r}"
        items = list_checkpoints(ws_root)
        if not items:
            return "(no checkpoints recorded)"
        recent = list(reversed(items[-limit:]))
        return "\n".join(
            f"{cp['label']} | {cp['timestamp_utc']} | {cp['file_count']} file(s)"
            for cp in recent
        )

    if name == "validate":
        if not args:
            return "Usage: /validate <path>"
        try:
            target = resolve_confined_path(ws_root, cwd_path, args[0])
        except AgentError as exc:
            return f"validate denied: {exc}"
        _, msg = validate_bejson_file(target)
        return msg

    if name == "syntax":
        raw_target = args[0] if args else "."
        try:
            target = resolve_confined_path(ws_root, cwd_path, raw_target)
        except AgentError as exc:
            return f"syntax denied: {exc}"
        _, msg = verify_python_syntax_path(ws_root, target)
        return msg

    if name == "tools":
        flt = str(args[0]).strip().lower() if args else ""
        matched = []
        for td in BUILTIN_TOOL_DECLARATIONS:
            if flt and flt not in td.tool_name.lower() and flt not in td.description_text.lower():
                continue
            risk = _tool_risk_label(td.tool_name)
            matched.append(f"{td.tool_name:<22} [{risk:<9}] {td.description_text}")
        if not matched:
            return f"(no tools matching {flt!r})"
        header = f"Registered tools ({len(matched)}/{len(BUILTIN_TOOL_DECLARATIONS)}):"
        return header + "\n" + "\n".join(matched)

    if name == "rollback":
        target_id = args[0] if args else ""
        class _RollbackWriter(AtomicWriterInterface):
            def replace_content(self, destination_file_path: Path, payload_bytes: bytes) -> None:
                atomic_replace_file_content(destination_file_path, payload_bytes)

            def write_document(self, destination_file_path: Path, document: dict) -> None:
                import json
                atomic_replace_file_content(destination_file_path, json.dumps(document, indent=2).encode("utf-8"))
        writer = _RollbackWriter()
        _, msg = restore_backup_or_checkpoint(ws_root, target_id, writer)
        return msg

    if name == "checklist":
        return checklist_view(ws_root)

    return f"Unknown command: {raw or name}. Type /help for available commands."
