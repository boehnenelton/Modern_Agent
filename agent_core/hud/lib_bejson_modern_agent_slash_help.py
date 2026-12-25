# Domains: [global, python, hud]
"""
lib_bejson_modern_agent_slash_help.py | Structured slash command catalog, /commands listing, and flag-aware /help (--domain, --flag, --file, --search, --examples) | 10110 | 2026-12-24 | Elton Boehnen - boehnenelton2024@gmail.com - boehnenelton2024.pages.dev - github.com/boehnenelton | 9f2a25e8-ce60-4b33-83d0-5913dd2e8319
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Dict, List, Tuple

from agent_core.action.lib_bejson_modern_agent_domain_registry import parse_file_domain_header
from agent_core.action.lib_bejson_modern_agent_gatekeeper import resolve_confined_path
from agent_core.lib_bejson_modern_agent_errors import AgentError

if TYPE_CHECKING:
    from agent_core.hud.lib_bejson_modern_agent_slash_commands import _SlashContext

VERSION = 10110

_FILE_DOMAIN_TO_HELP_DOMAINS: Dict[str, Tuple[str, ...]] = {
    "bejson105": ("bejson", "governance"),
    "bejson104": ("bejson", "governance"),
    "libraries_105": ("bejson", "workspace"),
    "security": ("safety", "governance"),
    "hud": ("hud", "core"),
    "python": ("workspace", "safety"),
    "shell": ("workspace", "safety"),
    "agent_harness": ("governance", "session"),
    "flask": ("safety", "session"),
}


@dataclass(frozen=True)
class SlashCommandSpec:
    """Structured metadata for one operator slash command."""

    name: str
    usage: str
    summary: str
    domain: str
    flags: Tuple[str, ...] = ()
    examples: Tuple[str, ...] = ()
    file_hint: str = ""


SLASH_COMMAND_SPECS: Tuple[SlashCommandSpec, ...] = (
    SlashCommandSpec(
        name="help",
        usage="/help [cmd] [--domain <d>] [--flag <f>] [--file <path>] [--search <q>] [--examples]",
        summary="Show help for slash commands with domain, flag, file, and search filters",
        domain="core",
        flags=("--domain", "--flag", "--file", "--search", "--examples"),
        examples=(
            "/help --domain governance",
            "/help --flag -F",
            "/help --file flask_wrapper.py",
            "/help hooks",
        ),
        file_hint="any workspace file (reads # Domains: header)",
    ),
    SlashCommandSpec(
        name="commands",
        usage="/commands [--domain <d>] [--flat]",
        summary="List all available slash commands grouped by domain",
        domain="core",
        flags=("--domain", "--flat"),
        examples=("/commands", "/commands --domain bejson", "/commands --flat"),
    ),
    SlashCommandSpec(
        name="status",
        usage="/status",
        summary="Show session, cwd, model, gate, dry-run, and backup status",
        domain="core",
        examples=("/status",),
    ),
    SlashCommandSpec(
        name="cd",
        usage="/cd <path>",
        summary="Change session-confined working directory",
        domain="workspace",
        examples=("/cd agent_core", "/cd .."),
        file_hint="directory",
    ),
    SlashCommandSpec(
        name="model",
        usage="/model [id]",
        summary="Show or switch active provider model",
        domain="session",
        examples=("/model", "/model gemini-3.6-flash"),
    ),
    SlashCommandSpec(
        name="engine",
        usage="/engine [subsys comp cls]",
        summary="Show active engines or hot-swap an engine when IDLE",
        domain="session",
        examples=("/engine",),
    ),
    SlashCommandSpec(
        name="dryrun",
        usage="/dryrun [on|off]",
        summary="Toggle mutating-tool dry-run simulation mode",
        domain="safety",
        flags=("on", "off"),
        examples=("/dryrun on", "/dryrun off"),
    ),
    SlashCommandSpec(
        name="plan",
        usage="/plan [on|off|approve|show|status]",
        summary="Toggle read-only Plan Mode (writes restricted to dev/active_plan.md)",
        domain="safety",
        flags=("on", "off", "approve", "show", "status"),
        examples=("/plan on", "/plan show", "/plan approve"),
        file_hint="dev/active_plan.md",
    ),
    SlashCommandSpec(
        name="gate",
        usage="/gate [level]",
        summary="Show or set Gatekeeper confirmation risk threshold",
        domain="safety",
        examples=("/gate", "/gate HIGH"),
    ),
    SlashCommandSpec(
        name="hooks",
        usage="/hooks [list|enable|disable|test|runs]",
        summary="Manage BEJSON MFDB lifecycle hooks, test-run by ID, or inspect HookRun audit log",
        domain="governance",
        flags=("list", "enable", "disable", "test", "runs"),
        examples=("/hooks list", "/hooks enable hook_post_python_syntax", "/hooks runs 10"),
        file_hint="config/hooks/105a.mfdb.bejson",
    ),
    SlashCommandSpec(
        name="domains",
        usage="/domains [list|set|check|propose|audit]",
        summary="Manage canonical domains, propose new domains, or run BEJSON 105a header audit",
        domain="governance",
        flags=("list", "set", "check", "propose", "audit"),
        examples=("/domains list", "/domains check flask_wrapper.py", "/domains audit"),
        file_hint="exports/domain_audit_report.105a.bejson",
    ),
    SlashCommandSpec(
        name="diff",
        usage="/diff <path>",
        summary="Show unified diff against latest pre-write backup",
        domain="workspace",
        examples=("/diff run_agent.py",),
        file_hint="any tracked file",
    ),
    SlashCommandSpec(
        name="backups",
        usage="/backups [limit]",
        summary="List recent pre-write backup snapshots in the workspace",
        domain="workspace",
        examples=("/backups", "/backups 20"),
    ),
    SlashCommandSpec(
        name="checkpoint",
        usage="/checkpoint <label>",
        summary="Create a named rollback checkpoint snapshot in the workspace",
        domain="workspace",
        examples=("/checkpoint pre_refactor",),
    ),
    SlashCommandSpec(
        name="checkpoints",
        usage="/checkpoints [limit]",
        summary="List named rollback checkpoints in the workspace",
        domain="workspace",
        examples=("/checkpoints",),
    ),
    SlashCommandSpec(
        name="rollback",
        usage="/rollback [id|label]",
        summary="Restore latest backup, backup_id, or named checkpoint",
        domain="workspace",
        examples=("/rollback", "/rollback pre_refactor"),
    ),
    SlashCommandSpec(
        name="export",
        usage="/export [md|bejson] [file]",
        summary="Export active session transcript to exports/ (Markdown or BEJSON 105a)",
        domain="session",
        flags=("md", "bejson"),
        examples=("/export md", "/export bejson session_log.105a.bejson"),
        file_hint="exports/",
    ),
    SlashCommandSpec(
        name="compact",
        usage="/compact [keep_turns]",
        summary="Compact older session messages into a summary to free context",
        domain="session",
        examples=("/compact", "/compact 6"),
    ),
    SlashCommandSpec(
        name="grep",
        usage="/grep [-F] <pattern> [path]",
        summary="Workspace-confined text/regex search without spending LLM tokens",
        domain="workspace",
        flags=("-F",),
        examples=("/grep -F GUID_PLACEHOLDER", "/grep def_main run_agent.py"),
        file_hint="file or directory",
    ),
    SlashCommandSpec(
        name="validate",
        usage="/validate <path>",
        summary="Validate a BEJSON 105/105a/105SF file in the workspace",
        domain="bejson",
        examples=("/validate config/hooks/105a.mfdb.bejson",),
        file_hint="*.bejson",
    ),
    SlashCommandSpec(
        name="syntax",
        usage="/syntax [path]",
        summary="Run zero-execution ast.parse Python syntax check on a file or directory",
        domain="workspace",
        examples=("/syntax", "/syntax agent_core"),
        file_hint="*.py",
    ),
    SlashCommandSpec(
        name="tools",
        usage="/tools [filter]",
        summary="List registered agent tools and their Gatekeeper risk levels",
        domain="core",
        examples=("/tools", "/tools bejson"),
    ),
    SlashCommandSpec(
        name="checklist",
        usage="/checklist",
        summary="Show active BEJSON 105a session checklist",
        domain="bejson",
        examples=("/checklist",),
        file_hint="data/session_checklist.105a.bejson",
    ),
    SlashCommandSpec(
        name="hud",
        usage="/hud <mode>",
        summary="Switch HUD viewport (mobile|desktop|desktop-textual|headless)",
        domain="hud",
        flags=("mobile", "desktop", "desktop-textual", "headless"),
        examples=("/hud mobile", "/hud desktop"),
    ),
)

_SPEC_BY_NAME: Dict[str, SlashCommandSpec] = {spec.name: spec for spec in SLASH_COMMAND_SPECS}


def available_help_domains() -> Tuple[str, ...]:
    """Return sorted unique help domains present in SLASH_COMMAND_SPECS."""
    return tuple(sorted({spec.domain for spec in SLASH_COMMAND_SPECS}))


def _parse_help_args(args: List[str]) -> Tuple[str, str, str, str, str, bool, str]:
    """Parse /help arguments into (target, domain, flag, file_arg, search, show_examples, error)."""
    target = ""
    domain = ""
    flag = ""
    file_arg = ""
    search = ""
    show_examples = False
    i = 0
    while i < len(args):
        tok = args[i]
        low = tok.lower()
        if low in ("--domain", "-d"):
            if i + 1 >= len(args):
                return "", "", "", "", "", False, "help error: --domain requires a value"
            domain = args[i + 1].strip().lower()
            i += 2
            continue
        if low in ("--flag", "-f"):
            if i + 1 >= len(args):
                return "", "", "", "", "", False, "help error: --flag requires a value"
            flag = args[i + 1].strip().lower()
            i += 2
            continue
        if low == "--file":
            if i + 1 >= len(args):
                return "", "", "", "", "", False, "help error: --file requires a workspace path"
            file_arg = args[i + 1].strip()
            i += 2
            continue
        if low in ("--search", "-s"):
            if i + 1 >= len(args):
                return "", "", "", "", "", False, "help error: --search requires a query"
            search = args[i + 1].strip().lower()
            i += 2
            continue
        if low in ("--examples", "-e"):
            show_examples = True
            i += 1
            continue
        if not target and not tok.startswith("-"):
            target = tok.lstrip("/").lower()
            i += 1
            continue
        return "", "", "", "", "", False, f"help error: unknown option {tok!r}"
    return target, domain, flag, file_arg, search, show_examples, ""


def _format_spec_detail(spec: SlashCommandSpec) -> str:
    lines = [
        f"/{spec.name} [domain={spec.domain}]",
        f"  Usage:   {spec.usage}",
        f"  Summary: {spec.summary}",
    ]
    if spec.flags:
        lines.append(f"  Flags:   {', '.join(spec.flags)}")
    if spec.file_hint:
        lines.append(f"  Files:   {spec.file_hint}")
    if spec.examples:
        lines.append("  Examples:")
        for ex in spec.examples:
            lines.append(f"    {ex}")
    return "\n".join(lines)


def _format_spec_rows(specs: List[SlashCommandSpec], *, show_examples: bool = False) -> str:
    lines: List[str] = []
    for spec in specs:
        lines.append(f"{spec.usage:<48} [{spec.domain}] {spec.summary}")
        if show_examples and spec.examples:
            lines.append(f"    ex: {' | '.join(spec.examples)}")
    return "\n".join(lines)


def render_help_output(sc: _SlashContext) -> str:
    """Render /help output with optional --domain, --flag, --file, --search, and --examples filters."""
    target, domain, flag, file_arg, search, show_examples, err = _parse_help_args(sc.args)
    if err:
        return f"{err}\nUsage: {_SPEC_BY_NAME['help'].usage}"

    if target and any((domain, flag, file_arg, search)):
        return f"help error: cannot combine command name {target!r} with filter flags\nUsage: {_SPEC_BY_NAME['help'].usage}"
    if target:
        spec = _SPEC_BY_NAME.get(target)
        if spec is None:
            return f"Unknown command '/{target}'. Try /commands or /help --search {target}."
        return _format_spec_detail(spec)

    selected = list(SLASH_COMMAND_SPECS)
    header_notes: List[str] = []

    if file_arg:
        raw_cand = (sc.cwd_path / file_arg) if not file_arg.startswith("/") else None
        if raw_cand is not None and raw_cand.is_symlink():
            return f"help --file denied: refusing to follow symlink {file_arg!r}"
        try:
            full = resolve_confined_path(sc.ws_root, sc.cwd_path, file_arg)
        except AgentError as exc:
            return f"help --file denied: {exc}"
        if not full.is_file():
            return f"help --file error: file not found: {file_arg}"
        raw_tags = parse_file_domain_header(full)
        matched_domains = {"core"}
        for tag in raw_tags:
            t_low = tag.strip().lower()
            matched_domains.add(t_low)
            for mapped in _FILE_DOMAIN_TO_HELP_DOMAINS.get(t_low, ()):
                matched_domains.add(mapped)
        if full.suffix.lower() == ".py":
            matched_domains.add("workspace")
        elif full.suffix.lower() == ".bejson":
            matched_domains.add("bejson")
        selected = [s for s in selected if s.domain in matched_domains]
        tag_label = ", ".join(raw_tags) if raw_tags else "none"
        header_notes.append(f"file={file_arg} (header domains: {tag_label})")

    if domain:
        selected = [s for s in selected if s.domain == domain]
        header_notes.append(f"domain={domain}")

    if flag:
        flag_norm = flag.lstrip("-").lower()
        selected = [
            s
            for s in selected
            if any(flag == f.lower() or flag_norm in f.lower().lstrip("-") for f in s.flags)
            or flag in s.usage.lower()
        ]
        header_notes.append(f"flag={flag}")

    if search:
        selected = [
            s
            for s in selected
            if search in s.name.lower()
            or search in s.summary.lower()
            or search in s.domain.lower()
            or search in s.usage.lower()
            or any(search in f.lower() for f in s.flags)
        ]
        header_notes.append(f"search={search}")

    if not selected:
        domains_str = ", ".join(available_help_domains())
        return f"No commands matched ({', '.join(header_notes)}). Available domains: {domains_str}."

    body = _format_spec_rows(selected, show_examples=show_examples)
    if header_notes:
        return f"Help ({', '.join(header_notes)} | {len(selected)} match(es)):\n{body}"
    tip = (
        f"Tip: /commands | /help <cmd> | /help --domain <{'|'.join(available_help_domains())}> "
        "| /help --flag <name> | /help --file <path> | /help --search <q> | --examples"
    )
    return f"{body}\n\n{tip}"


def render_commands_output(sc: _SlashContext) -> str:
    """Render /commands listing grouped by domain (with optional --domain and --flat)."""
    domain = ""
    flat = False
    i = 0
    while i < len(sc.args):
        tok = sc.args[i]
        low = tok.lower()
        if low in ("--domain", "-d"):
            if i + 1 >= len(sc.args):
                return "commands error: --domain requires a value"
            domain = sc.args[i + 1].strip().lower()
            i += 2
            continue
        if low == "--flat":
            flat = True
            i += 1
            continue
        return f"commands error: unknown option {tok!r}\nUsage: /commands [--domain <d>] [--flat]"

    specs = [s for s in SLASH_COMMAND_SPECS if not domain or s.domain == domain]
    if not specs:
        return f"No commands in domain {domain!r}. Available: {', '.join(available_help_domains())}."

    if flat:
        return " ".join(f"/{s.name}" for s in specs)

    grouped: Dict[str, List[SlashCommandSpec]] = {}
    for spec in specs:
        grouped.setdefault(spec.domain, []).append(spec)
    lines = [f"Slash commands ({len(specs)} total):"]
    for dom in sorted(grouped):
        names = ", ".join(f"/{s.name}" for s in grouped[dom])
        lines.append(f"  [{dom}] {names}")
    lines.append("Use /help <command> or /help --domain|--flag|--file|--search for details.")
    return "\n".join(lines)
