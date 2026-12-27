# Domains: [global, python, bejson105, libraries_105]
"""
lib_bejson_modern_agent_hook_runner.py | Declarative BEJSON MFDB v1.40 (and legacy 105a fallback) lifecycle hook registry with event-specific BEJSON 105 entity tables, HookRun audit logging, and bounded POSIX subprocess execution | 10110 | 2026-12-21 | Elton Boehnen - boehnenelton2024@gmail.com - boehnenelton2024.pages.dev - github.com/boehnenelton | 1b1d4b56-fac7-49c6-b286-063edaff6572
"""
from __future__ import annotations

import asyncio
import threading
import fnmatch
import logging
import os
import re
import signal
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Collection, Dict, FrozenSet, List, Mapping, Optional, Sequence, Tuple

from agent_core.action.lib_bejson_modern_agent_domain_registry import (
    DEFAULT_DOMAINS,
    DomainEntry,
    DomainRegistry,
    create_domain_registry_in_mfdb,
    load_domain_registry,
)
from agent_core.lib_bejson_modern_agent_errors import (
    EXIT_SCHEMA_VALIDATION_FAILURE,
    AgentError,
)
from agent_core.primitives.lib_bejson_modern_agent_core_bootstrap import (
    core_add_record_105,
    core_atomic_write,
    core_create_105a,
    core_define_field,
    core_get_field_map,
    core_load_file,
    core_validate,
    mfdb_core_add_entity_record_105,
    mfdb_core_create_database,
    mfdb_core_create_entity_file,
    mfdb_core_enable_ref_integrity,
    mfdb_core_load_entity,
    mfdb_core_load_manifest,
    mfdb_core_update_entity_record_105,
    utc_now_iso,
    validate_mfdb_database,
)

VERSION = 10110
LOGGER = logging.getLogger("modern_agent.hooks")

HOOK_EVENT_PRE_TOOL_USE = "PreToolUse"
HOOK_EVENT_POST_TOOL_USE = "PostToolUse"
HOOK_EVENT_PRE_COMPACT = "PreCompact"
HOOK_EVENT_SESSION_START = "SessionStart"
HOOK_EVENT_SESSION_END = "SessionEnd"
HOOK_EVENT_ON_STOP = "OnStop"

SUPPORTED_HOOK_EVENTS = frozenset({
    HOOK_EVENT_PRE_TOOL_USE,
    HOOK_EVENT_POST_TOOL_USE,
    HOOK_EVENT_PRE_COMPACT,
    HOOK_EVENT_SESSION_START,
    HOOK_EVENT_SESSION_END,
    HOOK_EVENT_ON_STOP,
})

HOOK_FAIL_MODE_FEEDBACK = "feedback"
HOOK_FAIL_MODE_BLOCK = "block"
HOOK_FAIL_MODE_WARN = "warn"
VALID_HOOK_FAIL_MODES = frozenset({
    HOOK_FAIL_MODE_FEEDBACK,
    HOOK_FAIL_MODE_BLOCK,
    HOOK_FAIL_MODE_WARN,
})

PROJECT_CONFIG_DIR = Path(__file__).resolve().parents[2] / "config"
DEFAULT_HOOKS_CONFIG_PATH = PROJECT_CONFIG_DIR / "hooks.105a.bejson"
DEFAULT_HOOKS_MFDB_DIR = PROJECT_CONFIG_DIR / "hooks"
DEFAULT_HOOKS_MFDB_MANIFEST = DEFAULT_HOOKS_MFDB_DIR / "105a.mfdb.bejson"
HOOKS_MFDB_DB_NAME = "ModernAgentHooks"
HOOK_RUNS_ENTITY_NAME = "HookRun"
HOOK_RUNS_REL_PATH = "data/hook_runs.bejson"

MAX_HOOK_OUTPUT_CHARS = 4000
MAX_HOOK_RUN_EXCERPT_CHARS = 512
MIN_HOOK_TIMEOUT_SECONDS = 0.2
MAX_HOOK_TIMEOUT_SECONDS = 60.0

_SAFE_HOOK_ENV_KEYS: FrozenSet[str] = frozenset({
    "PATH",
    "HOME",
    "TMPDIR",
    "TEMP",
    "TMP",
    "LANG",
    "LC_ALL",
    "LC_CTYPE",
    "TERM",
    "PREFIX",
    "USER",
    "LOGNAME",
    "SHELL",
})
_BLOCKED_HOOK_ENV_KEYS: FrozenSet[str] = frozenset({
    "LD_PRELOAD",
    "LD_LIBRARY_PATH",
    "LD_AUDIT",
    "DYLD_INSERT_LIBRARIES",
    "PYTHONPATH",
    "PYTHONSTARTUP",
    "PYTHONHOME",
    "BASH_ENV",
    "ENV",
    "IFS",
    "CDPATH",
})
_SECRET_ENV_KEY_RE = re.compile(r"(API_KEY|SECRET|TOKEN|PASSWORD|PASSWD|PRIVATE_KEY|CREDENTIAL)", re.IGNORECASE)

HOOK_BEJSON_FIELDS: Tuple[Tuple[str, str], ...] = (
    ("hook_id", "string"),
    ("event_name", "string"),
    ("matcher", "string"),
    ("command", "string"),
    ("timeout_seconds", "number"),
    ("enabled", "boolean"),
    ("fail_mode", "string"),
    ("description", "string"),
)

# Event-name -> (MFDB Entity Name, relative path under config/hooks/)
HOOK_EVENT_ENTITY_MAP: Dict[str, Tuple[str, str]] = {
    HOOK_EVENT_PRE_TOOL_USE: ("PreToolUseHook", "data/pre_tool_use.bejson"),
    HOOK_EVENT_POST_TOOL_USE: ("PostToolUseHook", "data/post_tool_use.bejson"),
    HOOK_EVENT_PRE_COMPACT: ("PreCompactHook", "data/pre_compact.bejson"),
    HOOK_EVENT_SESSION_START: ("SessionStartHook", "data/session_start.bejson"),
    HOOK_EVENT_SESSION_END: ("SessionEndHook", "data/session_end.bejson"),
    HOOK_EVENT_ON_STOP: ("OnStopHook", "data/on_stop.bejson"),
}

HOOK_ENTITY_DESCRIPTIONS: Dict[str, str] = {
    HOOK_EVENT_PRE_TOOL_USE: "Pre-execution tool policy gate hooks with glob matcher and blocking semantics.",
    HOOK_EVENT_POST_TOOL_USE: "Post-execution tool feedback hooks (linters, compilers, tests).",
    HOOK_EVENT_PRE_COMPACT: "Context-compaction lifecycle hooks with token threshold filters.",
    HOOK_EVENT_SESSION_START: "Session initialization hooks with optional env injection.",
    HOOK_EVENT_SESSION_END: "Session teardown hooks with cancel handling control.",
    HOOK_EVENT_ON_STOP: "Pre-exit verification hooks before committing a final model response.",
}

HOOK_EVENT_FIELDS: Dict[str, List[Dict[str, str]]] = {
    HOOK_EVENT_PRE_TOOL_USE: [
        {"name": "hook_id", "type": "string"},
        {"name": "matcher", "type": "string"},
        {"name": "command", "type": "string"},
        {"name": "timeout_seconds", "type": "number"},
        {"name": "enabled", "type": "boolean"},
        {"name": "fail_mode", "type": "string"},
        {"name": "block_on_timeout", "type": "boolean"},
        {"name": "domain_scope", "type": "string"},
        {"name": "description", "type": "string"},
    ],
    HOOK_EVENT_POST_TOOL_USE: [
        {"name": "hook_id", "type": "string"},
        {"name": "matcher", "type": "string"},
        {"name": "command", "type": "string"},
        {"name": "timeout_seconds", "type": "number"},
        {"name": "enabled", "type": "boolean"},
        {"name": "fail_mode", "type": "string"},
        {"name": "inject_stdout_to_model", "type": "boolean"},
        {"name": "domain_scope", "type": "string"},
        {"name": "description", "type": "string"},
    ],
    HOOK_EVENT_PRE_COMPACT: [
        {"name": "hook_id", "type": "string"},
        {"name": "command", "type": "string"},
        {"name": "timeout_seconds", "type": "number"},
        {"name": "enabled", "type": "boolean"},
        {"name": "fail_mode", "type": "string"},
        {"name": "min_token_pct", "type": "number"},
        {"name": "trigger_stage", "type": "string"},
        {"name": "domain_scope", "type": "string"},
        {"name": "description", "type": "string"},
    ],
    HOOK_EVENT_SESSION_START: [
        {"name": "hook_id", "type": "string"},
        {"name": "command", "type": "string"},
        {"name": "timeout_seconds", "type": "number"},
        {"name": "enabled", "type": "boolean"},
        {"name": "fail_mode", "type": "string"},
        {"name": "inject_env_json", "type": "string"},
        {"name": "domain_scope", "type": "string"},
        {"name": "description", "type": "string"},
    ],
    HOOK_EVENT_SESSION_END: [
        {"name": "hook_id", "type": "string"},
        {"name": "command", "type": "string"},
        {"name": "timeout_seconds", "type": "number"},
        {"name": "enabled", "type": "boolean"},
        {"name": "fail_mode", "type": "string"},
        {"name": "run_on_cancel", "type": "boolean"},
        {"name": "domain_scope", "type": "string"},
        {"name": "description", "type": "string"},
    ],
    HOOK_EVENT_ON_STOP: [
        {"name": "hook_id", "type": "string"},
        {"name": "command", "type": "string"},
        {"name": "timeout_seconds", "type": "number"},
        {"name": "enabled", "type": "boolean"},
        {"name": "fail_mode", "type": "string"},
        {"name": "max_retry_loops", "type": "integer"},
        {"name": "require_zero_exit", "type": "boolean"},
        {"name": "domain_scope", "type": "string"},
        {"name": "description", "type": "string"},
    ],
}

HOOK_RUN_FIELDS: List[Dict[str, str]] = [
    {"name": "hook_id", "type": "string"},
    {"name": "event_name", "type": "string"},
    {"name": "tool_name", "type": "string"},
    {"name": "exit_code", "type": "integer"},
    {"name": "duration_ms", "type": "integer"},
    {"name": "timed_out", "type": "boolean"},
    {"name": "blocked", "type": "boolean"},
    {"name": "output_excerpt", "type": "string"},
    {"name": "executed_at", "type": "string"},
]


@dataclass(frozen=True)
class HookDefinition:
    """Single declarative lifecycle hook entry loaded from MFDB v1.40 or legacy BEJSON 105a."""

    hook_id: str
    event_name: str
    matcher: str
    command: str
    timeout_seconds: float = 10.0
    enabled: bool = True
    fail_mode: str = HOOK_FAIL_MODE_FEEDBACK
    description: str = ""
    domain_scope: str = "global"
    block_on_timeout: bool = False
    inject_stdout_to_model: bool = True
    min_token_pct: float = 0.0
    trigger_stage: str = "any"
    inject_env_json: str = "{}"
    run_on_cancel: bool = False
    max_retry_loops: int = 1
    require_zero_exit: bool = False


@dataclass(frozen=True)
class HookExecutionResult:
    """Outcome of running one lifecycle hook command."""

    hook_id: str
    event_name: str
    exit_code: int
    stdout_text: str
    stderr_text: str
    duration_ms: int
    timed_out: bool = False
    blocked: bool = False


@dataclass(frozen=True)
class HookBatchResult:
    """Aggregated outcome across all matching hooks for a single lifecycle event."""

    event_name: str
    blocked: bool = False
    block_reason: str = ""
    feedback_lines: Tuple[str, ...] = ()
    executions: Tuple[HookExecutionResult, ...] = ()


def _validate_hook_common(h: HookDefinition) -> None:
    if h.event_name not in SUPPORTED_HOOK_EVENTS:
        raise ValueError(f"unsupported hook event {h.event_name!r}")
    if h.fail_mode not in VALID_HOOK_FAIL_MODES:
        raise ValueError(f"unsupported hook fail_mode {h.fail_mode!r}")


def _hook_to_entity_values(h: HookDefinition) -> List[Any]:
    _validate_hook_common(h)
    if h.event_name == HOOK_EVENT_PRE_TOOL_USE:
        return [
            str(h.hook_id),
            str(h.matcher or "*"),
            str(h.command),
            float(h.timeout_seconds),
            bool(h.enabled),
            str(h.fail_mode),
            bool(h.block_on_timeout),
            str(h.domain_scope or "global"),
            str(h.description),
        ]
    if h.event_name == HOOK_EVENT_POST_TOOL_USE:
        return [
            str(h.hook_id),
            str(h.matcher or "*"),
            str(h.command),
            float(h.timeout_seconds),
            bool(h.enabled),
            str(h.fail_mode),
            bool(h.inject_stdout_to_model),
            str(h.domain_scope or "global"),
            str(h.description),
        ]
    if h.event_name == HOOK_EVENT_PRE_COMPACT:
        return [
            str(h.hook_id),
            str(h.command),
            float(h.timeout_seconds),
            bool(h.enabled),
            str(h.fail_mode),
            float(h.min_token_pct),
            str(h.trigger_stage or "any"),
            str(h.domain_scope or "global"),
            str(h.description),
        ]
    if h.event_name == HOOK_EVENT_SESSION_START:
        return [
            str(h.hook_id),
            str(h.command),
            float(h.timeout_seconds),
            bool(h.enabled),
            str(h.fail_mode),
            str(h.inject_env_json or "{}"),
            str(h.domain_scope or "global"),
            str(h.description),
        ]
    if h.event_name == HOOK_EVENT_SESSION_END:
        return [
            str(h.hook_id),
            str(h.command),
            float(h.timeout_seconds),
            bool(h.enabled),
            str(h.fail_mode),
            bool(h.run_on_cancel),
            str(h.domain_scope or "global"),
            str(h.description),
        ]
    # HOOK_EVENT_ON_STOP
    return [
        str(h.hook_id),
        str(h.command),
        float(h.timeout_seconds),
        bool(h.enabled),
        str(h.fail_mode),
        int(max(0, h.max_retry_loops)),
        bool(h.require_zero_exit),
        str(h.domain_scope or "global"),
        str(h.description),
    ]


def _clamp_timeout(raw_timeout: float) -> float:
    return max(MIN_HOOK_TIMEOUT_SECONDS, min(MAX_HOOK_TIMEOUT_SECONDS, float(raw_timeout)))


def _entity_record_to_hook(event_name: str, rec: Mapping[str, Any], source_path: str) -> HookDefinition:
    fail_mode = str(rec.get("fail_mode", HOOK_FAIL_MODE_FEEDBACK)).strip().lower()
    if fail_mode not in VALID_HOOK_FAIL_MODES:
        raise AgentError(
            f"unsupported hook fail_mode {fail_mode!r} in {source_path}",
            EXIT_SCHEMA_VALIDATION_FAILURE,
        )
    return HookDefinition(
        hook_id=str(rec.get("hook_id", "")).strip(),
        event_name=event_name,
        matcher=str(rec.get("matcher", "*") or "*").strip() or "*",
        command=str(rec.get("command", "")).strip(),
        timeout_seconds=_clamp_timeout(rec.get("timeout_seconds", 10.0)),
        enabled=bool(rec.get("enabled", False)),
        fail_mode=fail_mode,
        description=str(rec.get("description", "") or "").strip(),
        domain_scope=str(rec.get("domain_scope", "global") or "global").strip() or "global",
        block_on_timeout=bool(rec.get("block_on_timeout", False)),
        inject_stdout_to_model=bool(rec.get("inject_stdout_to_model", True)),
        min_token_pct=float(rec.get("min_token_pct", 0.0) or 0.0),
        trigger_stage=str(rec.get("trigger_stage", "any") or "any").strip(),
        inject_env_json=str(rec.get("inject_env_json", "{}") or "{}").strip(),
        run_on_cancel=bool(rec.get("run_on_cancel", False)),
        max_retry_loops=int(rec.get("max_retry_loops", 1) or 0),
        require_zero_exit=bool(rec.get("require_zero_exit", False)),
    )


def create_hooks_mfdb(mfdb_dir: Path, hooks: Sequence[HookDefinition] = (), domains: Sequence[DomainEntry] = DEFAULT_DOMAINS) -> Path:
    """Create and validate a BEJSON MFDB v1.40 hooks database with 6 per-event tables and HookRun audit table."""
    mfdb_dir.mkdir(parents=True, exist_ok=True)
    (mfdb_dir / "data").mkdir(parents=True, exist_ok=True)
    manifest_str = mfdb_core_create_database(
        root_dir=str(mfdb_dir),
        db_name=HOOKS_MFDB_DB_NAME,
        entities=[],
        db_description="Modern_Agent declarative lifecycle hooks database (6 event-specific BEJSON 105 tables + HookRun audit log).",
        schema_version="1.0.0",
        author="Elton Boehnen",
        mfdb_version="1.40",
        network_role="Standalone",
    )
    mfdb_core_enable_ref_integrity(manifest_str)

    for event_name, (entity_name, rel_path) in HOOK_EVENT_ENTITY_MAP.items():
        mfdb_core_create_entity_file(
            manifest_path=manifest_str,
            entity_name=entity_name,
            fields=HOOK_EVENT_FIELDS[event_name],
            description=HOOK_ENTITY_DESCRIPTIONS[event_name],
            primary_key="hook_id",
            schema_version="1.0.0",
            file_path_rel=rel_path,
            format_version="105",
        )

    create_domain_registry_in_mfdb(manifest_str, domains)

    mfdb_core_create_entity_file(
        manifest_path=manifest_str,
        entity_name=HOOK_RUNS_ENTITY_NAME,
        fields=HOOK_RUN_FIELDS,
        description="Append-only lifecycle hook execution audit log.",
        schema_version="1.0.0",
        file_path_rel=HOOK_RUNS_REL_PATH,
        format_version="105",
    )

    for h in hooks:
        entity_name, _ = HOOK_EVENT_ENTITY_MAP[h.event_name]
        mfdb_core_add_entity_record_105(
            manifest_str, entity_name, _hook_to_entity_values(h), sync_count=True
        )

    validation = validate_mfdb_database(manifest_str, strict_fk=True)
    if not validation.valid:
        raise AgentError(
            f"hooks MFDB v1.40 validation failed: {validation.errors}",
            EXIT_SCHEMA_VALIDATION_FAILURE,
        )
    return Path(manifest_str)


def load_hooks_from_mfdb(manifest_path: Path) -> Tuple[HookDefinition, ...]:
    """Load and validate all lifecycle hook definitions from a BEJSON MFDB v1.40 manifest."""
    if not manifest_path.is_file():
        raise AgentError(f"hooks MFDB manifest not found: {manifest_path}", EXIT_SCHEMA_VALIDATION_FAILURE)
    validation = validate_mfdb_database(str(manifest_path), strict_fk=True)
    if not validation.valid:
        raise AgentError(
            f"hooks MFDB v1.40 validation failed: {validation.errors}",
            EXIT_SCHEMA_VALIDATION_FAILURE,
        )
    registered = {str(entry.get("entity_name", "")) for entry in mfdb_core_load_manifest(str(manifest_path))}
    loaded: List[HookDefinition] = []
    for event_name, (entity_name, _) in HOOK_EVENT_ENTITY_MAP.items():
        if entity_name not in registered:
            continue
        rows = mfdb_core_load_entity(str(manifest_path), entity_name)
        for rec in rows:
            loaded.append(_entity_record_to_hook(event_name, rec, f"{manifest_path}:{entity_name}"))
    return tuple(loaded)


def record_hook_run_to_mfdb(
    manifest_path: Path,
    result: HookExecutionResult,
    tool_name: str = "*",
) -> None:
    """Append one HookExecutionResult to the HookRun entity table in the MFDB."""
    combined = "\n".join(part for part in (result.stdout_text, result.stderr_text) if part).strip()
    if len(combined) > MAX_HOOK_RUN_EXCERPT_CHARS:
        combined = combined[:MAX_HOOK_RUN_EXCERPT_CHARS] + "..."
    mfdb_core_add_entity_record_105(
        str(manifest_path),
        HOOK_RUNS_ENTITY_NAME,
        [
            str(result.hook_id),
            str(result.event_name),
            str(tool_name or "*"),
            int(result.exit_code),
            int(result.duration_ms),
            bool(result.timed_out),
            bool(result.blocked),
            combined,
            utc_now_iso(),
        ],
        sync_count=True,
    )


def count_hook_runs_in_mfdb(manifest_path: Path) -> int:
    """Return total recorded HookRun count from the MFDB manifest."""
    if not manifest_path.is_file():
        return 0
    for entry in mfdb_core_load_manifest(str(manifest_path)):
        if str(entry.get("entity_name", "")) == HOOK_RUNS_ENTITY_NAME:
            return int(entry.get("record_count", 0) or 0)
    return 0


def create_hooks_bejson_document(hooks: Sequence[HookDefinition]) -> dict:
    """Construct and validate a strict single-file BEJSON 105a LifecycleHook document."""
    doc = core_create_105a("LifecycleHook", [])
    for field_name, field_type in HOOK_BEJSON_FIELDS:
        core_define_field(doc, field_name, field_type)
    for h in hooks:
        _validate_hook_common(h)
        core_add_record_105(
            doc,
            [
                str(h.hook_id),
                str(h.event_name),
                str(h.matcher or "*"),
                str(h.command),
                float(h.timeout_seconds),
                bool(h.enabled),
                str(h.fail_mode),
                str(h.description),
            ],
        )
    validation = core_validate(doc)
    if not validation.valid:
        raise AgentError(
            f"hooks BEJSON 105a schema validation failed: {validation.errors}",
            EXIT_SCHEMA_VALIDATION_FAILURE,
        )
    return doc


def save_hooks_to_bejson(path: Path, hooks: Sequence[HookDefinition]) -> dict:
    """Atomically write a validated single-file BEJSON 105a hooks document to disk."""
    doc = create_hooks_bejson_document(hooks)
    path.parent.mkdir(parents=True, exist_ok=True)
    core_atomic_write(str(path), doc)
    return doc


def load_hooks_from_bejson(path: Path) -> Tuple[HookDefinition, ...]:
    """Load and strictly validate lifecycle hooks from a single-file BEJSON 105a file."""
    doc = core_load_file(str(path))
    if doc is None or not isinstance(doc, dict):
        raise AgentError(f"hooks file unreadable: {path}", EXIT_SCHEMA_VALIDATION_FAILURE)
    if doc.get("Format") != "BEJSON" or doc.get("Format_Version") != "105a":
        raise AgentError(
            f"hooks file must be strict BEJSON 105a (got {doc.get('Format_Version')!r}): {path}",
            EXIT_SCHEMA_VALIDATION_FAILURE,
        )
    validation = core_validate(doc)
    if not validation.valid:
        raise AgentError(
            f"hooks file failed BEJSON 105a validation: {validation.errors}",
            EXIT_SCHEMA_VALIDATION_FAILURE,
        )
    fmap = core_get_field_map(doc)
    required_cols = ("hook_id", "event_name", "matcher", "command", "timeout_seconds", "enabled", "fail_mode")
    missing = [col for col in required_cols if col not in fmap]
    if missing:
        raise AgentError(
            f"hooks BEJSON 105a missing required fields {missing}: {path}",
            EXIT_SCHEMA_VALIDATION_FAILURE,
        )
    desc_col = fmap.get("description")
    loaded: List[HookDefinition] = []
    for row in doc.get("Values", []):
        event_name = str(row[fmap["event_name"]]).strip()
        if event_name not in SUPPORTED_HOOK_EVENTS:
            raise AgentError(
                f"unsupported hook event {event_name!r} in {path}",
                EXIT_SCHEMA_VALIDATION_FAILURE,
            )
        fail_mode = str(row[fmap["fail_mode"]]).strip().lower()
        if fail_mode not in VALID_HOOK_FAIL_MODES:
            raise AgentError(
                f"unsupported hook fail_mode {fail_mode!r} in {path}",
                EXIT_SCHEMA_VALIDATION_FAILURE,
            )
        loaded.append(
            HookDefinition(
                hook_id=str(row[fmap["hook_id"]]).strip(),
                event_name=event_name,
                matcher=str(row[fmap["matcher"]] or "*").strip() or "*",
                command=str(row[fmap["command"]]).strip(),
                timeout_seconds=_clamp_timeout(row[fmap["timeout_seconds"]]),
                enabled=bool(row[fmap["enabled"]]),
                fail_mode=fail_mode,
                description=str(row[desc_col]).strip() if desc_col is not None and len(row) > desc_col else "",
            )
        )
    return tuple(loaded)


def _matches_tool(matcher: str, tool_name: str) -> bool:
    patterns = [p.strip() for p in str(matcher or "*").split(",") if p.strip()]
    if not patterns:
        return True
    for pat in patterns:
        if pat == "*" or fnmatch.fnmatch(tool_name, pat):
            return True
    return False


_MAX_HOOK_CAPTURE_BYTES = 16384


async def _read_capped_stream(stream: Optional[asyncio.StreamReader], max_bytes: int = _MAX_HOOK_CAPTURE_BYTES) -> bytes:
    """Read at most max_bytes into memory while draining remaining output to EOF to avoid OOM and pipe stalls."""
    if stream is None:
        return b""
    chunks: List[bytes] = []
    captured = 0
    while True:
        chunk = await stream.read(4096)
        if not chunk:
            break
        if captured < max_bytes:
            take = min(len(chunk), max_bytes - captured)
            chunks.append(chunk[:take])
            captured += take
    return b"".join(chunks)


def _truncate_output(text: str) -> str:
    cleaned = text.strip()
    if len(cleaned) <= MAX_HOOK_OUTPUT_CHARS:
        return cleaned
    return cleaned[:MAX_HOOK_OUTPUT_CHARS] + f"... [truncated {len(cleaned) - MAX_HOOK_OUTPUT_CHARS} chars]"



from agent_core.action.lib_bejson_modern_agent_seeded_hooks import (
    build_default_seeded_hooks as _build_default_seeded_hooks,
)

DEFAULT_SEEDED_HOOKS: Tuple[HookDefinition, ...] = _build_default_seeded_hooks()

def set_hook_enabled_in_mfdb(
    manifest_path: Path,
    hook_id: str,
    enabled: bool,
) -> HookDefinition:
    """Persist enabled/disabled flag for a hook inside its MFDB v1.40 entity table."""
    target_id = str(hook_id or "").strip()
    if not target_id:
        raise AgentError("hook_id must be non-empty", EXIT_SCHEMA_VALIDATION_FAILURE)
    registered = {str(e.get("entity_name", "")) for e in mfdb_core_load_manifest(str(manifest_path))}
    for event_name, (entity_name, _) in HOOK_EVENT_ENTITY_MAP.items():
        if entity_name not in registered:
            continue
        rows = mfdb_core_load_entity(str(manifest_path), entity_name)
        for rec in rows:
            if str(rec.get("hook_id", "")).strip() == target_id:
                rec_uuid = str(rec.get("record_uuid", "")).strip()
                if not rec_uuid:
                    raise AgentError(f"hook {target_id!r} missing record_uuid in {entity_name}", EXIT_SCHEMA_VALIDATION_FAILURE)
                mfdb_core_update_entity_record_105(
                    str(manifest_path), entity_name, rec_uuid, "enabled", bool(enabled)
                )
                updated = dict(rec)
                updated["enabled"] = bool(enabled)
                return _entity_record_to_hook(event_name, updated, f"{manifest_path}:{entity_name}")
    raise AgentError(f"hook {target_id!r} not found in MFDB {manifest_path}", EXIT_SCHEMA_VALIDATION_FAILURE)


def load_recent_hook_runs_from_mfdb(
    manifest_path: Path,
    limit: int = 20,
) -> Tuple[Dict[str, Any], ...]:
    """Return the most recent HookRun audit entries from the MFDB (newest first)."""
    if not manifest_path.is_file():
        return ()
    registered = {str(e.get("entity_name", "")) for e in mfdb_core_load_manifest(str(manifest_path))}
    if HOOK_RUNS_ENTITY_NAME not in registered:
        return ()
    rows = mfdb_core_load_entity(str(manifest_path), HOOK_RUNS_ENTITY_NAME)
    cap = max(1, min(200, int(limit)))
    return tuple(reversed(rows[-cap:]))


class BejsonHookRunner:
    """Executes enabled lifecycle hooks loaded from BEJSON MFDB v1.40 (or legacy 105a fallback)."""

    def __init__(
        self,
        hooks: Sequence[HookDefinition] = (),
        *,
        manifest_path: Optional[Path] = None,
        record_runs: bool = False,
        source_label: str = "memory",
        domain_registry: Optional[DomainRegistry] = None,
    ) -> None:
        self._hooks: Tuple[HookDefinition, ...] = tuple(hooks)
        self._manifest_path: Optional[Path] = manifest_path
        self._record_runs: bool = bool(record_runs and manifest_path is not None)
        self._record_lock = threading.RLock()
        self._source_label: str = source_label
        self._domain_registry: DomainRegistry = (
            domain_registry
            if domain_registry is not None
            else (load_domain_registry(manifest_path) if manifest_path is not None else DomainRegistry.default())
        )

    @property
    def domain_registry(self) -> DomainRegistry:
        return self._domain_registry

    @property
    def manifest_path(self) -> Optional[Path]:
        return self._manifest_path

    @property
    def source_label(self) -> str:
        return self._source_label

    @classmethod
    def from_mfdb(
        cls,
        manifest_path: Path = DEFAULT_HOOKS_MFDB_MANIFEST,
        *,
        record_runs: bool = True,
    ) -> "BejsonHookRunner":
        return cls(
            load_hooks_from_mfdb(manifest_path),
            manifest_path=manifest_path,
            record_runs=record_runs,
            source_label=f"MFDB v1.40 ({manifest_path})",
        )

    @classmethod
    def from_file(cls, path: Path = DEFAULT_HOOKS_CONFIG_PATH) -> "BejsonHookRunner":
        if not path.is_file():
            return cls(())
        return cls(
            load_hooks_from_bejson(path),
            source_label=f"BEJSON 105a ({path})",
        )

    @classmethod
    def from_default(
        cls,
        mfdb_manifest: Path = DEFAULT_HOOKS_MFDB_MANIFEST,
        legacy_path: Path = DEFAULT_HOOKS_CONFIG_PATH,
        *,
        record_runs: bool = True,
        strict_mfdb: bool = False,
    ) -> "BejsonHookRunner":
        if mfdb_manifest.is_file():
            try:
                return cls.from_mfdb(mfdb_manifest, record_runs=record_runs)
            except Exception as exc:  # noqa: BLE001
                if strict_mfdb:
                    raise AgentError(
                        f"strict MFDB hook load failed for {mfdb_manifest}: {exc}",
                        EXIT_SCHEMA_VALIDATION_FAILURE,
                    ) from exc
                LOGGER.warning("failed loading hooks MFDB %s; trying legacy fallback: %s", mfdb_manifest, exc)
        if legacy_path.is_file():
            try:
                return cls.from_file(legacy_path)
            except Exception as exc:  # noqa: BLE001
                LOGGER.warning("failed loading legacy hooks %s; continuing with empty hook table: %s", legacy_path, exc)
        return cls(())

    @classmethod
    def from_file_or_empty(cls, path: Path = DEFAULT_HOOKS_CONFIG_PATH) -> "BejsonHookRunner":
        if path == DEFAULT_HOOKS_CONFIG_PATH and DEFAULT_HOOKS_MFDB_MANIFEST.is_file():
            return cls.from_default(DEFAULT_HOOKS_MFDB_MANIFEST, path)
        if not path.is_file():
            return cls(())
        try:
            return cls.from_file(path)
        except Exception as exc:  # noqa: BLE001
            LOGGER.warning("failed loading hooks from %s; continuing with empty hook table: %s", path, exc)
            return cls(())

    @property
    def hooks(self) -> Tuple[HookDefinition, ...]:
        return self._hooks

    @staticmethod
    def _parse_scope(domain_scope: str) -> FrozenSet[str]:
        parts = {p.strip().lower() for p in str(domain_scope or "global").split(",") if p.strip()}
        return frozenset(parts) if parts else frozenset({"global"})

    def matching_hooks(
        self,
        event_name: str,
        tool_name: str = "*",
        active_domains: Optional[Collection[str]] = None,
    ) -> Tuple[HookDefinition, ...]:
        norm_active: Optional[FrozenSet[str]] = (
            frozenset({str(d).strip().lower() for d in active_domains if str(d).strip()} | {"global"})
            if active_domains is not None
            else None
        )
        global_matches: List[HookDefinition] = []
        scoped_matches: List[HookDefinition] = []
        for h in self._hooks:
            if not (h.enabled and h.event_name == event_name and _matches_tool(h.matcher, tool_name)):
                continue
            scope = self._parse_scope(h.domain_scope)
            if "global" in scope:
                global_matches.append(h)
            elif norm_active is None or (scope & norm_active):
                scoped_matches.append(h)
        global_matches.sort(key=lambda item: item.hook_id)
        scoped_matches.sort(key=lambda item: item.hook_id)
        return tuple(global_matches + scoped_matches)

    async def _run_single_hook(
        self,
        hook: HookDefinition,
        workspace_root: Path,
        tool_name: str,
        env_extras: Optional[Mapping[str, str]],
    ) -> HookExecutionResult:
        started = time.monotonic()
        env: Dict[str, str] = {
            k: v for k, v in os.environ.items() if k in _SAFE_HOOK_ENV_KEYS
        }
        if env_extras:
            for k, v in env_extras.items():
                key = str(k).strip()
                if not key or key.upper() in _BLOCKED_HOOK_ENV_KEYS or key.upper() in _SAFE_HOOK_ENV_KEYS or _SECRET_ENV_KEY_RE.search(key):
                    continue
                val = str(v)
                if any(ch in val for ch in ("\x00", "\r", "\n")):
                    continue
                env[key] = val
        env["MODERN_AGENT_HOOK_ID"] = hook.hook_id
        env["MODERN_AGENT_HOOK_EVENT"] = hook.event_name
        env["MODERN_AGENT_HOOK_TOOL"] = tool_name
        env["MODERN_AGENT_WORKSPACE"] = str(workspace_root)

        proc: Optional[asyncio.subprocess.Process] = None
        timed_out = False
        stdout_text = ""
        stderr_text = ""
        exit_code = -1

        try:
            proc = await asyncio.create_subprocess_exec(
                "/bin/sh",
                "-c",
                hook.command,
                cwd=str(workspace_root),
                env=env,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                start_new_session=True,
            )
            try:
                async def _bounded_communicate() -> Tuple[bytes, bytes]:
                    out_b, err_b = await asyncio.gather(
                        _read_capped_stream(proc.stdout),
                        _read_capped_stream(proc.stderr),
                    )
                    await proc.wait()
                    return out_b, err_b

                raw_out, raw_err = await asyncio.wait_for(
                    _bounded_communicate(), timeout=hook.timeout_seconds
                )
                stdout_text = _truncate_output(raw_out.decode("utf-8", errors="replace"))
                stderr_text = _truncate_output(raw_err.decode("utf-8", errors="replace"))
                exit_code = int(proc.returncode if proc.returncode is not None else -1)
            except asyncio.TimeoutError:
                timed_out = True
                stderr_text = f"hook {hook.hook_id!r} timed out after {hook.timeout_seconds:.1f}s"
                if proc.pid:
                    try:
                        os.killpg(proc.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        LOGGER.debug("hook %s process group already exited", hook.hook_id)
                try:
                    await asyncio.wait_for(proc.communicate(), timeout=1.0)
                except Exception as exc:  # noqa: BLE001
                    LOGGER.debug("hook %s post-kill communicate cleanup skipped: %s", hook.hook_id, exc)
                exit_code = 124
        except OSError as exc:
            stderr_text = f"hook spawn failed: {exc}"
            exit_code = 127

        duration_ms = int(max(0.0, (time.monotonic() - started) * 1000.0))
        blocked = (
            (exit_code != 0)
            and (
                hook.fail_mode == HOOK_FAIL_MODE_BLOCK
                or (timed_out and hook.block_on_timeout)
                or (hook.event_name == HOOK_EVENT_ON_STOP and hook.require_zero_exit)
            )
        )
        return HookExecutionResult(
            hook_id=hook.hook_id,
            event_name=hook.event_name,
            exit_code=exit_code,
            stdout_text=stdout_text,
            stderr_text=stderr_text,
            duration_ms=duration_ms,
            timed_out=timed_out,
            blocked=blocked,
        )

    def _maybe_record_run(self, res: HookExecutionResult, tool_name: str) -> None:
        if not self._record_runs or self._manifest_path is None:
            return
        try:
            with self._record_lock:
                record_hook_run_to_mfdb(self._manifest_path, res, tool_name=tool_name)
        except Exception as exc:  # noqa: BLE001
            LOGGER.warning("failed recording HookRun for %s to MFDB %s: %s", res.hook_id, self._manifest_path, exc)

    async def _maybe_record_run_async(self, res: HookExecutionResult, tool_name: str) -> None:
        if not self._record_runs or self._manifest_path is None:
            return
        await asyncio.to_thread(self._maybe_record_run, res, tool_name)


    def reload(self) -> int:
        """Reload hooks and DomainRegistry from the backing MFDB manifest (no-op for in-memory runners)."""
        if self._manifest_path is None or not self._manifest_path.is_file():
            return len(self._hooks)
        self._hooks = load_hooks_from_mfdb(self._manifest_path)
        self._domain_registry = load_domain_registry(self._manifest_path)
        return len(self._hooks)

    async def run_hook_by_id(
        self,
        hook_id: str,
        *,
        workspace_root: Path,
        target_path: str = "",
        tool_name: str = "write_file",
    ) -> HookExecutionResult:
        """Run a single hook by ID regardless of enabled state (for /hooks test)."""
        target = next((h for h in self._hooks if h.hook_id == hook_id), None)
        if target is None:
            raise AgentError(f"hook {hook_id!r} not found", EXIT_SCHEMA_VALIDATION_FAILURE)
        if any(ch in target_path for ch in ("\x00", "\r", "\n")):
            raise AgentError("target_path contains forbidden control characters", EXIT_SCHEMA_VALIDATION_FAILURE)
        confined_rel = ""
        if target_path:
            ws_resolved = workspace_root.resolve()
            cand = Path(target_path)
            if cand.is_absolute():
                resolved_target = cand.resolve()
            else:
                resolved_target = (ws_resolved / cand).resolve()
            try:
                confined_rel = resolved_target.relative_to(ws_resolved).as_posix()
            except ValueError as exc:
                raise AgentError(
                    f"target_path {target_path!r} escapes workspace {ws_resolved}",
                    EXIT_SCHEMA_VALIDATION_FAILURE,
                ) from exc
        extras = {"MODERN_AGENT_TARGET_PATH": confined_rel} if confined_rel else None
        res = await self._run_single_hook(target, workspace_root, tool_name, extras)
        await self._maybe_record_run_async(res, tool_name)
        return res

    async def run_event(
        self,
        event_name: str,
        *,
        workspace_root: Path,
        tool_name: str = "*",
        env_extras: Optional[Mapping[str, str]] = None,
        active_domains: Optional[Collection[str]] = None,
    ) -> HookBatchResult:
        candidates = self.matching_hooks(event_name, tool_name, active_domains=active_domains)
        if not candidates:
            return HookBatchResult(event_name=event_name)

        executions: List[HookExecutionResult] = []
        feedback_lines: List[str] = []
        blocked = False
        block_reason = ""

        for hook in candidates:
            res = await self._run_single_hook(hook, workspace_root, tool_name, env_extras)
            executions.append(res)
            await self._maybe_record_run_async(res, tool_name)
            combined = "\n".join(part for part in (res.stdout_text, res.stderr_text) if part).strip()
            if res.blocked:
                blocked = True
                block_reason = (
                    f"hook {hook.hook_id!r} blocked {event_name} (exit={res.exit_code})"
                    + (f": {combined}" if combined else "")
                )
                LOGGER.warning("lifecycle %s", block_reason)
                break
            if hook.fail_mode == HOOK_FAIL_MODE_FEEDBACK and hook.inject_stdout_to_model and (res.exit_code != 0 or combined):
                header = f"[hook:{hook.hook_id} event={event_name} exit={res.exit_code}]"
                feedback_lines.append(f"{header}\n{combined}" if combined else header)
            elif res.exit_code != 0:
                LOGGER.warning(
                    "hook %s (%s) exited with code %d: %s",
                    hook.hook_id,
                    event_name,
                    res.exit_code,
                    combined,
                )

        return HookBatchResult(
            event_name=event_name,
            blocked=blocked,
            block_reason=block_reason,
            feedback_lines=tuple(feedback_lines),
            executions=tuple(executions),
        )
