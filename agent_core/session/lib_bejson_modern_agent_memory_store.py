# Domains: [global, python, bejson105, libraries_105]
"""
lib_bejson_modern_agent_memory_store.py | Three-Tier Skeptical Memory Store (Tier 1 BEJSON 105a pointer index, Tier 2 confined topic files, Tier 3 raw MFDB shards) and idle consolidation | 10110 | 2026-12-27 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
"""
from __future__ import annotations

import hashlib
import re
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from agent_core.primitives.lib_bejson_modern_agent_atomic_writer import atomic_replace_file_content
from agent_core.primitives.lib_bejson_modern_agent_core_bootstrap import (
    core_add_record_105,
    core_atomic_write,
    core_create_105a,
    core_define_field,
    core_get_field_map,
    core_load_file,
    core_validate,
    utc_now_iso,
)

VERSION = 10110
MAX_POINTER_SUMMARY_CHARS = 150
MEMORY_INDEX_FILENAME = "memory_index.105a.bejson"
MEMORY_TOPICS_DIRNAME = "memory"
MEMORY_JOB_FILENAME = "memory_consolidation.job.105a.bejson"

_TOPIC_KEY_RE = re.compile(r"^[a-z0-9][a-z0-9_]{0,63}$")
_BACKTICK_RELPATH_RE = re.compile(r"`([A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)+)`")

SKEPTICAL_MEMORY_PREAMBLE = (
    "[THREE-TIER SKEPTICAL MEMORY]\n"
    "Treat every memory pointer below as an unverified hint only. "
    "Always verify file paths, symbols, and facts against live workspace files before acting."
)


@dataclass(frozen=True)
class MemoryIndexEntry:
    topic_key: str
    pointer_summary: str
    topic_relpath: str
    content_sha256: str
    verified_at_utc: str
    stale_flag: bool = False


@dataclass(frozen=True)
class MemoryTopicReadResult:
    entry: MemoryIndexEntry
    content_text: str
    exists: bool
    sha256_verified: bool
    actual_sha256: str


@dataclass(frozen=True)
class MemoryConsolidationReport:
    total_entries: int
    duplicates_removed: int
    stale_marked: int
    healthy_entries: int
    job_artifact_relpath: str


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _validate_topic_key(topic_key: str) -> str:
    key = str(topic_key or "").strip()
    if not _TOPIC_KEY_RE.match(key):
        raise ValueError(f"invalid topic_key {topic_key!r}; must match ^[a-z0-9][a-z0-9_]{{0,63}}$")
    return key


def _enforce_pointer_summary(summary: str, *, strict: bool = False) -> str:
    cleaned = " ".join(str(summary or "").splitlines()).strip()
    if not cleaned:
        raise ValueError("pointer_summary must be non-empty")
    if len(cleaned) > MAX_POINTER_SUMMARY_CHARS:
        if strict:
            raise ValueError(
                f"pointer_summary length {len(cleaned)} exceeds {MAX_POINTER_SUMMARY_CHARS}-char Tier 1 cap"
            )
        return cleaned[: MAX_POINTER_SUMMARY_CHARS - 3].rstrip() + "..."
    return cleaned


def _build_empty_index_doc() -> dict:
    doc = core_create_105a("MemoryIndexEntry", [])
    core_define_field(doc, "topic_key", "string")
    core_define_field(doc, "pointer_summary", "string")
    core_define_field(doc, "topic_relpath", "string")
    core_define_field(doc, "content_sha256", "string")
    core_define_field(doc, "verified_at_utc", "string")
    core_define_field(doc, "stale_flag", "boolean")
    return doc


class ThreeTierMemoryStore:
    """Manages Tier 1 BEJSON 105a pointer index and Tier 2 confined topic files with Strict Write Discipline."""

    def __init__(self, data_root_path: Path):
        self.data_root_path = Path(data_root_path).resolve()
        self.index_path = self.data_root_path / MEMORY_INDEX_FILENAME
        self.topics_dir = (self.data_root_path / MEMORY_TOPICS_DIRNAME).resolve()
        self._write_lock = threading.RLock()

    def _confine_topic_path(self, relpath: str) -> Path:
        raw = str(relpath or "").strip()
        if not raw or raw.startswith("/") or ".." in Path(raw).parts:
            raise ValueError(f"topic_relpath escapes memory confinement: {relpath!r}")
        candidate = (self.data_root_path / raw).resolve()
        try:
            candidate.relative_to(self.topics_dir)
        except ValueError as exc:
            raise ValueError(f"topic_relpath {relpath!r} is outside {self.topics_dir}") from exc
        return candidate

    def list_entries(self) -> List[MemoryIndexEntry]:
        if not self.index_path.is_file():
            return []
        doc = core_load_file(str(self.index_path))
        if doc is None:
            return []
        fmap = core_get_field_map(doc)
        entries: List[MemoryIndexEntry] = []
        for row in doc.get("Values", []):
            key = str(row[fmap["topic_key"]]) if "topic_key" in fmap and fmap["topic_key"] < len(row) else ""
            if not key:
                continue
            summary = str(row[fmap["pointer_summary"]])[:MAX_POINTER_SUMMARY_CHARS]
            relpath = str(row[fmap["topic_relpath"]])
            digest = str(row[fmap["content_sha256"]])
            verified = str(row[fmap["verified_at_utc"]])
            stale = bool(row[fmap["stale_flag"]])
            entries.append(
                MemoryIndexEntry(
                    topic_key=key,
                    pointer_summary=summary,
                    topic_relpath=relpath,
                    content_sha256=digest,
                    verified_at_utc=verified,
                    stale_flag=stale,
                )
            )
        return entries

    def _persist_entries(self, entries: Sequence[MemoryIndexEntry]) -> None:
        self.data_root_path.mkdir(parents=True, exist_ok=True)
        doc = _build_empty_index_doc()
        for entry in entries:
            core_add_record_105(
                doc,
                [
                    entry.topic_key,
                    entry.pointer_summary[:MAX_POINTER_SUMMARY_CHARS],
                    entry.topic_relpath,
                    entry.content_sha256,
                    entry.verified_at_utc,
                    bool(entry.stale_flag),
                ],
            )
        vres = core_validate(doc)
        is_ok = bool(getattr(vres, "is_valid", False) if not isinstance(vres, tuple) else vres[0])
        if not is_ok:
            errs = getattr(vres, "errors", vres)
            raise ValueError(f"memory_index.105a.bejson validation failed: {errs}")
        core_atomic_write(str(self.index_path), doc)

    def write_topic(
        self,
        topic_key: str,
        pointer_summary: str,
        content_text: str,
        *,
        strict_summary_cap: bool = False,
        tier2_writer: Optional[Callable[[Path, bytes], None]] = None,
    ) -> MemoryIndexEntry:
        """Strict Write Discipline: write + SHA-256 verify Tier 2 file BEFORE atomically updating Tier 1 index."""
        key = _validate_topic_key(topic_key)
        summary = _enforce_pointer_summary(pointer_summary, strict=strict_summary_cap)
        relpath = f"{MEMORY_TOPICS_DIRNAME}/{key}.md"
        target_path = self._confine_topic_path(relpath)
        payload_bytes = str(content_text or "").encode("utf-8")
        expected_sha = _sha256_bytes(payload_bytes)

        self.topics_dir.mkdir(parents=True, exist_ok=True)
        if tier2_writer is not None:
            tier2_writer(target_path, payload_bytes)
        else:
            atomic_replace_file_content(target_path, payload_bytes)

        if not target_path.is_file():
            raise IOError(f"Tier 2 memory file missing after write: {relpath}")
        actual_sha = _sha256_bytes(target_path.read_bytes())
        if actual_sha != expected_sha:
            raise IOError(f"Tier 2 SHA-256 verification failed for {relpath}: {actual_sha} != {expected_sha}")

        new_entry = MemoryIndexEntry(
            topic_key=key,
            pointer_summary=summary,
            topic_relpath=relpath,
            content_sha256=actual_sha,
            verified_at_utc=utc_now_iso(),
            stale_flag=False,
        )
        from agent_core.primitives.lib_bejson_modern_agent_core_bootstrap import ResilientPIDLock
        with self._write_lock, ResilientPIDLock(self.index_path):
            existing = [e for e in self.list_entries() if e.topic_key != key]
            existing.append(new_entry)
            self._persist_entries(existing)
        return new_entry

    def read_topic(self, topic_key: str) -> Optional[MemoryTopicReadResult]:
        key = _validate_topic_key(topic_key)
        match = next((e for e in self.list_entries() if e.topic_key == key), None)
        if match is None:
            return None
        target_path = self._confine_topic_path(match.topic_relpath)
        if not target_path.is_file():
            return MemoryTopicReadResult(
                entry=match,
                content_text="",
                exists=False,
                sha256_verified=False,
                actual_sha256="",
            )
        raw = target_path.read_bytes()
        actual_sha = _sha256_bytes(raw)
        return MemoryTopicReadResult(
            entry=match,
            content_text=raw.decode("utf-8", errors="replace"),
            exists=True,
            sha256_verified=(actual_sha == match.content_sha256),
            actual_sha256=actual_sha,
        )

    def build_system_preamble(self, max_entries: int = 24) -> str:
        entries = self.list_entries()
        if not entries:
            return ""
        lines: List[str] = [SKEPTICAL_MEMORY_PREAMBLE]
        for entry in entries[: max(1, int(max_entries))]:
            tag = "[STALE] " if entry.stale_flag else ""
            lines.append(f"- {tag}{entry.topic_key}: {entry.pointer_summary} ({entry.topic_relpath})")
        return "\n".join(lines)

    def _has_stale_workspace_refs(self, content_text: str, workspace_root: Optional[Path]) -> bool:
        if workspace_root is None:
            return False
        ws = Path(workspace_root).resolve()
        for match in _BACKTICK_RELPATH_RE.findall(content_text):
            if match.startswith(("http://", "https://", "memory/")):
                continue
            cand = (ws / match).resolve()
            try:
                cand.relative_to(ws)
            except ValueError:
                continue
            if not cand.exists():
                return True
        return False

    def _write_consolidation_job_artifact(
        self, total: int, deduped: int, stale: int, healthy: int
    ) -> str:
        jobs_dir = self.data_root_path / "jobs"
        jobs_dir.mkdir(parents=True, exist_ok=True)
        job_path = jobs_dir / MEMORY_JOB_FILENAME
        doc = core_create_105a("MemoryConsolidationJob", [])
        core_define_field(doc, "job_name", "string")
        core_define_field(doc, "ran_at_utc", "string")
        core_define_field(doc, "total_entries", "integer")
        core_define_field(doc, "duplicates_removed", "integer")
        core_define_field(doc, "stale_marked", "integer")
        core_define_field(doc, "healthy_entries", "integer")
        core_add_record_105(
            doc,
            [
                "memory_idle_consolidation",
                utc_now_iso(),
                int(total),
                int(deduped),
                int(stale),
                int(healthy),
            ],
        )
        core_atomic_write(str(job_path), doc)
        return f"jobs/{MEMORY_JOB_FILENAME}"

    def consolidate(self, workspace_root: Optional[Path] = None) -> MemoryConsolidationReport:
        """Deduplicate pointers, verify Tier 2 SHA-256 digests, and flag stale workspace path references."""
        raw_entries = self.list_entries()
        by_key: Dict[str, MemoryIndexEntry] = {}
        duplicates_removed = 0
        for entry in raw_entries:
            prev = by_key.get(entry.topic_key)
            if prev is not None:
                duplicates_removed += 1
                if entry.verified_at_utc >= prev.verified_at_utc:
                    by_key[entry.topic_key] = entry
            else:
                by_key[entry.topic_key] = entry

        updated: List[MemoryIndexEntry] = []
        stale_marked = 0
        healthy = 0
        for key in sorted(by_key):
            entry = by_key[key]
            is_stale = False
            try:
                target_path = self._confine_topic_path(entry.topic_relpath)
                if not target_path.is_file():
                    is_stale = True
                else:
                    raw = target_path.read_bytes()
                    if _sha256_bytes(raw) != entry.content_sha256:
                        is_stale = True
                    elif self._has_stale_workspace_refs(raw.decode("utf-8", errors="replace"), workspace_root):
                        is_stale = True
            except Exception:
                is_stale = True
            if is_stale:
                stale_marked += 1
            else:
                healthy += 1
            updated.append(
                MemoryIndexEntry(
                    topic_key=entry.topic_key,
                    pointer_summary=entry.pointer_summary[:MAX_POINTER_SUMMARY_CHARS],
                    topic_relpath=entry.topic_relpath,
                    content_sha256=entry.content_sha256,
                    verified_at_utc=entry.verified_at_utc,
                    stale_flag=is_stale,
                )
            )

        if raw_entries or self.index_path.is_file():
            self._persist_entries(updated)
        job_rel = self._write_consolidation_job_artifact(
            len(updated), duplicates_removed, stale_marked, healthy
        )
        return MemoryConsolidationReport(
            total_entries=len(updated),
            duplicates_removed=duplicates_removed,
            stale_marked=stale_marked,
            healthy_entries=healthy,
            job_artifact_relpath=job_rel,
        )
