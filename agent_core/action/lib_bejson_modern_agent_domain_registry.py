# Domains: [global, python, bejson105, libraries_105]
"""
lib_bejson_modern_agent_domain_registry.py | Canonical BEJSON MFDB v1.40 DomainRegistry loader, alias normalizer, fail-closed allowlist validator, Reuse-Before-Creation similarity gate, and file header parser | 10110 | 2026-12-21 | Elton Boehnen - boehnenelton2024@gmail.com - boehnenelton2024.pages.dev - github.com/boehnenelton | 9e4b1c72-6a3d-4f18-b52e-8c0d9a7f31e6
"""
from __future__ import annotations
import logging
_AST_AUDIT_LOG = logging.getLogger(__name__)

import difflib
import json
import os
import re
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import Collection, Dict, FrozenSet, List, Mapping, Optional, Sequence, Set, Tuple

from agent_core.lib_bejson_modern_agent_errors import (
    EXIT_SCHEMA_VALIDATION_FAILURE,
    AgentError,
)
from agent_core.primitives.lib_bejson_modern_agent_core_bootstrap import (
    core_add_record_105,
    core_atomic_write,
    core_create_105a,
    core_define_field,
    core_validate,
    mfdb_core_add_entity_record_105,
    mfdb_core_create_entity_file,
    mfdb_core_load_entity,
    mfdb_core_load_manifest,
)

VERSION = 10110

DOMAIN_REGISTRY_ENTITY_NAME = "DomainRegistry"
DOMAIN_REGISTRY_REL_PATH = "data/domains.bejson"
DOMAIN_REGISTRY_DESCRIPTION = (
    "Canonical closed allowlist of policy/hook domains with aliases, conflict rules, and scope boundaries."
)

DOMAIN_REGISTRY_FIELDS: List[Dict[str, str]] = [
    {"name": "domain_id", "type": "string"},
    {"name": "description", "type": "string"},
    {"name": "aliases", "type": "string"},
    {"name": "scope_boundary", "type": "string"},
    {"name": "conflicts_with", "type": "string"},
    {"name": "requires_explicit_header", "type": "boolean"},
    {"name": "enabled", "type": "boolean"},
]

SIMILARITY_BLOCK_THRESHOLD = 0.75
TOKEN_JACCARD_BLOCK_THRESHOLD = 0.50

_HEADER_LIST_RE = re.compile(r"Domains\s*:\s*\[([^\]]+)\]", re.IGNORECASE)
_NORMALIZE_SEP_RE = re.compile(r"[\s\-]+")
_TOKEN_RE = re.compile(r"[a-z0-9]+")


@dataclass(frozen=True)
class DomainEntry:
    """Single canonical domain definition stored in DomainRegistry."""

    domain_id: str
    description: str
    aliases: Tuple[str, ...] = ()
    scope_boundary: str = ""
    conflicts_with: Tuple[str, ...] = ()
    requires_explicit_header: bool = False
    enabled: bool = True


@dataclass(frozen=True)
class DomainResolutionResult:
    """Outcome of normalizing and validating a set of declared domain tags."""

    canonical_domains: FrozenSet[str]
    alias_warnings: Tuple[str, ...] = ()


@dataclass(frozen=True)
class DomainProposalResult:
    """Outcome of a Reuse-Before-Creation similarity check for a proposed new domain."""

    allowed: bool
    reason: str
    similar_existing: Tuple[str, ...] = ()


def _norm_id(raw: str) -> str:
    return _NORMALIZE_SEP_RE.sub("_", str(raw or "").strip().lower()).strip("_")


def _split_csv(raw: Any) -> Tuple[str, ...]:
    if not raw:
        return ()
    return tuple(tok for tok in (_norm_id(p) for p in str(raw).split(",")) if tok)


def _tokenize(text: str) -> Set[str]:
    return {t for t in _TOKEN_RE.findall(str(text or "").lower()) if len(t) >= 2}


DEFAULT_DOMAINS: Tuple[DomainEntry, ...] = (
    # --- Core / Universal ---
    DomainEntry(
        domain_id="global",
        description="Always-active non-overridable safety, containment, and hygiene floor.",
        aliases=("all", "default"),
        scope_boundary="Applies universally; not for format- or framework-specific rules.",
        conflicts_with=(),
        requires_explicit_header=False,
        enabled=True,
    ),
    DomainEntry(
        domain_id="security",
        description="Auth, secret scrubbing, allowlists, path confinement, XSS/CSRF/injection guards, and supply-chain checks.",
        aliases=("sec", "appsec", "hardening"),
        scope_boundary="Cross-cutting security controls; not for general style or layout rules.",
        conflicts_with=(),
        requires_explicit_header=False,
        enabled=True,
    ),
    # --- Languages / Runtimes ---
    DomainEntry(
        domain_id="python",
        description="Python 3.10+ syntax, type annotations, zero stdout print logging, and ResourceWarning hygiene.",
        aliases=("py", "python3"),
        scope_boundary="Python runtime modules and scripts; not for BEJSON schema rules.",
        conflicts_with=(),
        requires_explicit_header=True,
        enabled=True,
    ),
    DomainEntry(
        domain_id="javascript",
        description="Vanilla JavaScript and Node.js ESM/CJS runtime modules without TypeScript compilation.",
        aliases=("js", "nodejs", "ecmascript"),
        scope_boundary="Plain JS/Node modules; not for TypeScript or React/Angular framework rules.",
        conflicts_with=(),
        requires_explicit_header=True,
        enabled=True,
    ),
    DomainEntry(
        domain_id="typescript",
        description="TypeScript strict typing, interfaces, compiler configs, and typed module boundaries.",
        aliases=("ts", "tsc"),
        scope_boundary="TypeScript codebases; not for plain untyped JavaScript.",
        conflicts_with=(),
        requires_explicit_header=True,
        enabled=True,
    ),
    DomainEntry(
        domain_id="shell",
        description="POSIX/Bash scripts, safe quoting, exit codes, signal trapping, and process-group cleanup.",
        aliases=("bash", "sh", "posix_sh"),
        scope_boundary="Shell scripts and wrappers; not for Python or Node runtimes.",
        conflicts_with=(),
        requires_explicit_header=True,
        enabled=True,
    ),
    DomainEntry(
        domain_id="sql",
        description="Relational SQL schemas, migrations, indexes, and parameterized query safety.",
        aliases=("sqlite", "postgres", "rdbms"),
        scope_boundary="SQL databases and queries; not for BEJSON flat-file databases.",
        conflicts_with=(),
        requires_explicit_header=True,
        enabled=True,
    ),
    # --- BEJSON / Data / Libraries ---
    DomainEntry(
        domain_id="bejson105",
        description="Integrity Era BEJSON 105, 105a, 105SF, and MFDB v1.40 schemas and validation.",
        aliases=("data_bejson", "bejson_105", "fmt105", "mfdb", "integrity_105"),
        scope_boundary="Format 105/105a/105SF/MFDB only; not for legacy Foundational Era 104/104a/104db.",
        conflicts_with=("bejson104",),
        requires_explicit_header=True,
        enabled=True,
    ),
    DomainEntry(
        domain_id="bejson104",
        description="Foundational Era legacy BEJSON 104, 104a, and 104db validation rules.",
        aliases=("bejson_104", "fmt104", "legacy_104"),
        scope_boundary="Legacy 104/104a/104db only; not for Format 105/105a/105SF/MFDB.",
        conflicts_with=("bejson105",),
        requires_explicit_header=True,
        enabled=True,
    ),
    DomainEntry(
        domain_id="libraries_105",
        description="Vendored libraries_105 Release 320 immutability and manifest integrity boundary.",
        aliases=("lib_105", "vendored_core"),
        scope_boundary="Vendored lib/ integration boundaries; not for general application code.",
        conflicts_with=(),
        requires_explicit_header=False,
        enabled=True,
    ),
    DomainEntry(
        domain_id="data_serialization",
        description="General JSON, YAML, TOML, CSV, and XML parsing, formula-injection guards, and encoding.",
        aliases=("json", "yaml", "csv", "xml"),
        scope_boundary="Non-BEJSON data interchange formats; not for BEJSON 104/105/MFDB.",
        conflicts_with=(),
        requires_explicit_header=True,
        enabled=True,
    ),
    # --- Web / Frontend / Backend ---
    DomainEntry(
        domain_id="web_global",
        description="Shared web baseline: XSS output encoding, CSP, safe URL schemes, semantic HTML, and accessibility.",
        aliases=("web", "frontend", "browser"),
        scope_boundary="Universal web safety and markup baseline; not for framework-specific build rules.",
        conflicts_with=(),
        requires_explicit_header=True,
        enabled=True,
    ),
    DomainEntry(
        domain_id="web_app_html",
        description="Interactive vanilla HTML/CSS/JS web apps, single-file tools, calculators, and browser Canvas apps.",
        aliases=("html_app", "spa_html", "webapp_html"),
        scope_boundary="Interactive vanilla HTML/JS apps; not for static websites or React/Angular/Vue frameworks.",
        conflicts_with=(),
        requires_explicit_header=True,
        enabled=True,
    ),
    DomainEntry(
        domain_id="web_site_html",
        description="Static multi-page HTML/CSS websites, editorial publications, and documentation portals.",
        aliases=("website_html", "static_site", "html_site"),
        scope_boundary="Static HTML/CSS sites and portals; not for interactive web apps or JS frameworks.",
        conflicts_with=(),
        requires_explicit_header=True,
        enabled=True,
    ),
    DomainEntry(
        domain_id="web_react",
        description="React, JSX, and TSX component trees, hooks rules, and state management.",
        aliases=("react", "jsx", "tsx"),
        scope_boundary="React/JSX/TSX apps only; not for Angular, Vue, or vanilla static HTML.",
        conflicts_with=("web_angular", "web_vue"),
        requires_explicit_header=True,
        enabled=True,
    ),
    DomainEntry(
        domain_id="web_angular",
        description="Angular TypeScript modules, standalone components, signals, and templates.",
        aliases=("angular", "ng"),
        scope_boundary="Angular/TypeScript apps only; not for React, Vue, or vanilla static HTML.",
        conflicts_with=("web_react", "web_vue"),
        requires_explicit_header=True,
        enabled=True,
    ),
    DomainEntry(
        domain_id="web_vue",
        description="Vue single-file components, composables, and template bindings.",
        aliases=("vue", "vuejs"),
        scope_boundary="Vue apps only; not for React, Angular, or vanilla static HTML.",
        conflicts_with=("web_react", "web_angular"),
        requires_explicit_header=True,
        enabled=True,
    ),
    DomainEntry(
        domain_id="flask",
        description="Flask/HTTP API servers, request-ID allowlists, CSP/security headers, and workspace confinement.",
        aliases=("http_api", "flask_api", "backend_api"),
        scope_boundary="HTTP API backends and Flask routes; not for client-side HTML/JS rendering.",
        conflicts_with=(),
        requires_explicit_header=True,
        enabled=True,
    ),
    # --- CLI / TUI / HUD / Mobile ---
    DomainEntry(
        domain_id="cli",
        description="Command-line interfaces, flag contracts, exit codes, stdin/stdout discipline, and --help output.",
        aliases=("console", "cmd"),
        scope_boundary="Non-interactive CLI tools; not for full-screen TUIs or HUD panels.",
        conflicts_with=(),
        requires_explicit_header=True,
        enabled=True,
    ),
    DomainEntry(
        domain_id="hud",
        description="Tier 7 HUD slots, operator slash commands, and Termux 57-column TUI rendering.",
        aliases=("tui", "slash_commands"),
        scope_boundary="Interactive terminal HUD and slash command UX; not for HTTP endpoints.",
        conflicts_with=(),
        requires_explicit_header=True,
        enabled=True,
    ),
    DomainEntry(
        domain_id="termux",
        description="Android/Termux portability, no-root rules, storage paths, and portrait terminal constraints.",
        aliases=("android", "mobile_shell"),
        scope_boundary="Termux/Android environment constraints; not for desktop-only tooling.",
        conflicts_with=(),
        requires_explicit_header=True,
        enabled=True,
    ),
    # --- AI / Agent / Automation / Media ---
    DomainEntry(
        domain_id="ai_llm",
        description="LLM provider transports, Gemini Interactions API wire contracts, key rotation, and token budgets.",
        aliases=("llm", "ai_core", "gemini_api"),
        scope_boundary="Model transport and API integration; not for agent control-loop state machines.",
        conflicts_with=(),
        requires_explicit_header=True,
        enabled=True,
    ),
    DomainEntry(
        domain_id="agent_harness",
        description="Agent orchestrator loops, Plan Mode, context compaction, lifecycle hooks, subagents, and verifiers.",
        aliases=("harness", "orchestrator", "agent_loop"),
        scope_boundary="Deterministic agent harness infrastructure; not for raw LLM HTTP wire clients.",
        conflicts_with=(),
        requires_explicit_header=True,
        enabled=True,
    ),
    DomainEntry(
        domain_id="automation",
        description="Heartbeat daemons, scheduled jobs, drop-zone pipelines, background workers, and killswitches.",
        aliases=("cron", "daemon", "dropzone", "heartbeat"),
        scope_boundary="Autonomous/background job execution; not for interactive foreground CLI calls.",
        conflicts_with=(),
        requires_explicit_header=True,
        enabled=True,
    ),
    DomainEntry(
        domain_id="media",
        description="FFmpeg pipelines, image/audio/video processing, SVG sanitization, and Canvas graphics.",
        aliases=("ffmpeg", "audio", "video", "image"),
        scope_boundary="Media transformation and visual asset pipelines; not for text/data schemas.",
        conflicts_with=(),
        requires_explicit_header=True,
        enabled=True,
    ),
    # --- Docs / Testing / Packaging / Ops ---
    DomainEntry(
        domain_id="docs",
        description="READMEs, changelogs, specifications, user manuals, and inline technical documentation.",
        aliases=("markdown", "readme", "changelog"),
        scope_boundary="Documentation and prose artifacts; not for executable runtime code.",
        conflicts_with=(),
        requires_explicit_header=False,
        enabled=True,
    ),
    DomainEntry(
        domain_id="testing",
        description="Unit, integration, regression, and invariant test suites, mocks, and fixtures.",
        aliases=("tests", "qa", "unittest"),
        scope_boundary="Automated verification and test code; not for production runtime modules.",
        conflicts_with=(),
        requires_explicit_header=False,
        enabled=True,
    ),
    DomainEntry(
        domain_id="packaging",
        description="bejson_project.json versioning, Versioned_UUID, Project_GUID protection, and release ZIP archives.",
        aliases=("release", "zip", "versioning"),
        scope_boundary="Release metadata and packaging; not for feature logic.",
        conflicts_with=(),
        requires_explicit_header=False,
        enabled=True,
    ),
    DomainEntry(
        domain_id="devops",
        description="CI/CD pipelines, Git workflows, container configs, rotating logs, and readiness/health telemetry.",
        aliases=("ci", "docker", "ops", "observability"),
        scope_boundary="Build, deployment, and runtime observability; not for app business logic.",
        conflicts_with=(),
        requires_explicit_header=True,
        enabled=True,
    ),
)

class DomainRegistry:
    """Immutable indexed view over canonical DomainRegistry entries and aliases."""

    def __init__(self, entries: Sequence[DomainEntry]) -> None:
        self._entries: Dict[str, DomainEntry] = {}
        self._alias_map: Dict[str, str] = {}
        for entry in entries:
            cid = _norm_id(entry.domain_id)
            if not cid:
                continue
            self._entries[cid] = entry
            for alias in entry.aliases:
                aid = _norm_id(alias)
                if aid and aid != cid:
                    self._alias_map[aid] = cid

    @classmethod
    def default(cls) -> "DomainRegistry":
        return cls(DEFAULT_DOMAINS)

    @property
    def entries(self) -> Tuple[DomainEntry, ...]:
        return tuple(self._entries.values())

    @property
    def canonical_ids(self) -> Tuple[str, ...]:
        return tuple(sorted(self._entries.keys()))

    def get(self, domain_id: str) -> Optional[DomainEntry]:
        return self._entries.get(_norm_id(domain_id))

    def resolve_domains(
        self,
        raw_tags: Collection[str],
        *,
        include_global: bool = True,
        check_conflicts: bool = True,
    ) -> DomainResolutionResult:
        """Normalize aliases, reject unknown tags fail-closed, and check pairwise conflicts."""
        resolved: Set[str] = {"global"} if (include_global and "global" in self._entries) else set()
        warnings: List[str] = []
        all_known = sorted(set(self._entries.keys()) | set(self._alias_map.keys()))

        for raw in raw_tags:
            tag = _norm_id(raw)
            if not tag:
                continue
            if tag in self._entries:
                resolved.add(tag)
            elif tag in self._alias_map:
                canonical = self._alias_map[tag]
                resolved.add(canonical)
                warnings.append(f"domain alias {tag!r} normalized -> {canonical!r}")
            else:
                close = difflib.get_close_matches(tag, all_known, n=3, cutoff=0.5)
                hint = f"; closest: {', '.join(close)}" if close else ""
                valid_list = ", ".join(self.canonical_ids)
                raise AgentError(
                    f"unknown domain {raw!r} (valid: {valid_list}){hint}",
                    EXIT_SCHEMA_VALIDATION_FAILURE,
                )

        if check_conflicts:
            for d1 in sorted(resolved):
                e1 = self._entries.get(d1)
                if e1 is None:
                    continue
                for conflict in e1.conflicts_with:
                    if conflict in resolved:
                        raise AgentError(
                            f"conflicting domains declared together: {d1!r} conflicts with {conflict!r}",
                            EXIT_SCHEMA_VALIDATION_FAILURE,
                        )

        return DomainResolutionResult(
            canonical_domains=frozenset(resolved),
            alias_warnings=tuple(warnings),
        )

    def propose_new_domain(
        self,
        domain_id: str,
        description: str,
        aliases: Sequence[str] = (),
    ) -> DomainProposalResult:
        """Reuse-Before-Creation gate blocking exact, alias, or high-similarity duplicate domains."""
        cid = _norm_id(domain_id)
        if not cid:
            return DomainProposalResult(False, "domain_id must be non-empty")
        if cid in self._entries:
            return DomainProposalResult(
                False, f"domain {cid!r} already exists; reuse it", (cid,)
            )
        if cid in self._alias_map:
            target = self._alias_map[cid]
            return DomainProposalResult(
                False, f"{cid!r} is already an alias for {target!r}; reuse {target!r}", (target,)
            )
        for alias in aliases:
            aid = _norm_id(alias)
            if aid in self._entries or aid in self._alias_map:
                target = aid if aid in self._entries else self._alias_map[aid]
                return DomainProposalResult(
                    False, f"alias {aid!r} already maps to {target!r}", (target,)
                )

        prop_tokens = _tokenize(description) | _tokenize(cid)
        similar: List[str] = []
        for existing_id, entry in sorted(self._entries.items()):
            seq_ratio = difflib.SequenceMatcher(None, cid, existing_id).ratio()
            ex_tokens = _tokenize(entry.description) | _tokenize(existing_id)
            jaccard = (
                len(prop_tokens & ex_tokens) / len(prop_tokens | ex_tokens)
                if (prop_tokens and ex_tokens)
                else 0.0
            )
            if seq_ratio >= SIMILARITY_BLOCK_THRESHOLD or jaccard >= TOKEN_JACCARD_BLOCK_THRESHOLD:
                similar.append(existing_id)

        if similar:
            return DomainProposalResult(
                False,
                f"proposed domain {cid!r} overlaps existing domain(s): {', '.join(similar)}",
                tuple(similar),
            )
        return DomainProposalResult(True, f"domain {cid!r} is distinct and eligible for registration")

    def format_summary(self) -> str:
        """Compact canonical domain reference for /domains and prompt context."""
        lines = [f"Canonical domains ({len(self._entries)} total):"]
        for cid in sorted(self._entries.keys()):
            e = self._entries[cid]
            state = "ON " if e.enabled else "OFF"
            alias_str = f" | aliases={','.join(e.aliases)}" if e.aliases else ""
            conflict_str = f" | conflicts={','.join(e.conflicts_with)}" if e.conflicts_with else ""
            lines.append(f"  [{state}] {cid}: {e.description}{alias_str}{conflict_str}")
            if e.scope_boundary:
                lines.append(f"        boundary: {e.scope_boundary}")
        return "\n".join(lines)


def create_domain_registry_in_mfdb(
    manifest_path: str,
    domains: Sequence[DomainEntry] = DEFAULT_DOMAINS,
) -> None:
    """Create and seed DomainRegistry (data/domains.bejson) inside an existing MFDB v1.40 database."""
    mfdb_core_create_entity_file(
        manifest_path=manifest_path,
        entity_name=DOMAIN_REGISTRY_ENTITY_NAME,
        fields=DOMAIN_REGISTRY_FIELDS,
        description=DOMAIN_REGISTRY_DESCRIPTION,
        primary_key="domain_id",
        schema_version="1.0.0",
        file_path_rel=DOMAIN_REGISTRY_REL_PATH,
        format_version="105",
    )
    for d in domains:
        mfdb_core_add_entity_record_105(
            manifest_path,
            DOMAIN_REGISTRY_ENTITY_NAME,
            [
                _norm_id(d.domain_id),
                str(d.description),
                ",".join(_norm_id(a) for a in d.aliases if _norm_id(a)),
                str(d.scope_boundary),
                ",".join(_norm_id(c) for c in d.conflicts_with if _norm_id(c)),
                bool(d.requires_explicit_header),
                bool(d.enabled),
            ],
            sync_count=True,
        )


def load_domain_registry(manifest_path: Path) -> DomainRegistry:
    """Load DomainRegistry from an MFDB v1.40 manifest, falling back to DEFAULT_DOMAINS if absent."""
    if not manifest_path.is_file():
        return DomainRegistry.default()
    registered = {str(e.get("entity_name", "")) for e in mfdb_core_load_manifest(str(manifest_path))}
    if DOMAIN_REGISTRY_ENTITY_NAME not in registered:
        return DomainRegistry.default()
    rows = mfdb_core_load_entity(str(manifest_path), DOMAIN_REGISTRY_ENTITY_NAME)
    entries: List[DomainEntry] = []
    for rec in rows:
        cid = _norm_id(str(rec.get("domain_id", "")))
        if not cid:
            continue
        entries.append(
            DomainEntry(
                domain_id=cid,
                description=str(rec.get("description", "") or "").strip(),
                aliases=_split_csv(rec.get("aliases", "")),
                scope_boundary=str(rec.get("scope_boundary", "") or "").strip(),
                conflicts_with=_split_csv(rec.get("conflicts_with", "")),
                requires_explicit_header=bool(rec.get("requires_explicit_header", False)),
                enabled=bool(rec.get("enabled", True)),
            )
        )
    return DomainRegistry(entries) if entries else DomainRegistry.default()


def parse_file_domain_header(file_path: Path) -> Tuple[str, ...]:
    """Parse declared Domains: [...] tags from the first 5 lines of a text file (or JSON 'Domains' key)."""
    try:
        st = os.lstat(file_path)
    except OSError:
        return ()
    if not stat.S_ISREG(st.st_mode):
        return ()
    try:
        with file_path.open("r", encoding="utf-8", errors="replace") as fh:
            head_lines = [fh.readline(8192) for _ in range(5)]
    except OSError:
        return ()
    for line in head_lines:
        match = _HEADER_LIST_RE.search(line)
        if match:
            return tuple(tok for tok in (p.strip() for p in match.group(1).split(",")) if tok)
    if file_path.suffix.lower() in (".json", ".bejson"):
        try:
            if file_path.stat().st_size > 1_048_576:
                return ()
            obj = json.loads(file_path.read_text(encoding="utf-8", errors="replace"))
        except Exception as _exc:  # noqa: BLE001
            _AST_AUDIT_LOG.debug("suppressed error in %s:%d: %s", __name__, 595, _exc)
            return ()
        if isinstance(obj, Mapping):
            doms = obj.get("Domains")
            if isinstance(doms, list):
                return tuple(str(x).strip() for x in doms if str(x).strip())
            if isinstance(doms, str):
                return tuple(tok for tok in (p.strip() for p in doms.split(",")) if tok)
    return ()


@dataclass(frozen=True)
class DomainAuditRow:
    """Single file finding emitted by audit_repo_domain_headers()."""

    rel_path: str
    status: str  # ok | alias | missing | error
    raw_tags: str
    resolved_domains: str
    detail: str


def audit_repo_domain_headers(
    repo_root: Path,
    registry: DomainRegistry,
    *,
    extensions: Sequence[str] = (".py", ".sh"),
) -> Tuple[DomainAuditRow, ...]:
    """Scan repo source files and classify their Domains headers against DomainRegistry."""
    root = repo_root.resolve()
    ext_set = {e.lower() for e in extensions}
    skip_dirs = {".git", "__pycache__", "lib", ".venv", "venv", "node_modules", ".pytest_cache"}
    rows: List[DomainAuditRow] = []

    for path in sorted(root.rglob("*")):
        if path.is_symlink() or not path.is_file() or path.suffix.lower() not in ext_set:
            continue
        try:
            path.resolve().relative_to(root)
        except ValueError:
            continue
        if any(part in skip_dirs or part.startswith(".modern_agent_backups") for part in path.relative_to(root).parts):
            continue
        rel = path.relative_to(root).as_posix()
        raw_tags = parse_file_domain_header(path)
        if not raw_tags:
            rows.append(DomainAuditRow(rel, "missing", "", "", "no Domains header in first 5 lines"))
            continue
        try:
            res = registry.resolve_domains(raw_tags, include_global=True, check_conflicts=True)
            status = "alias" if res.alias_warnings else "ok"
            detail = "; ".join(res.alias_warnings)
            rows.append(
                DomainAuditRow(
                    rel,
                    status,
                    ",".join(raw_tags),
                    ",".join(sorted(res.canonical_domains)),
                    detail,
                )
            )
        except AgentError as exc:
            rows.append(DomainAuditRow(rel, "error", ",".join(raw_tags), "", str(exc)))
    return tuple(rows)


def write_domain_audit_bejson(dest_path: Path, rows: Sequence[DomainAuditRow]) -> dict:
    """Persist a repo-wide domain header audit report as strict BEJSON 105a."""
    doc = core_create_105a("DomainHeaderAudit", [])
    for fname, ftype in (
        ("rel_path", "string"),
        ("status", "string"),
        ("raw_tags", "string"),
        ("resolved_domains", "string"),
        ("detail", "string"),
    ):
        core_define_field(doc, fname, ftype)
    for r in rows:
        core_add_record_105(doc, [r.rel_path, r.status, r.raw_tags, r.resolved_domains, r.detail])
    validation = core_validate(doc)
    if not validation.valid:
        raise AgentError(
            f"domain audit BEJSON 105a validation failed: {validation.errors}",
            EXIT_SCHEMA_VALIDATION_FAILURE,
        )
    if dest_path.is_symlink():
        raise AgentError(
            f"refusing to write domain audit report to symlink destination {dest_path}",
            EXIT_SCHEMA_VALIDATION_FAILURE,
        )
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    core_atomic_write(str(dest_path), doc)
    return doc
