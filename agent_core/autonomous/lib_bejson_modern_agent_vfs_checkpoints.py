# Domains: [global, python, agent_harness, automation]
"""
lib_bejson_modern_agent_vfs_checkpoints.py | Zero-dependency workspace VFS snapshot and deterministic rollback manager backed by BEJSON 105a index | 10110 | 2026-12-20 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | 2c8f4a61-9d3e-4b75-a108-6e5f2d9c3b47
"""
from __future__ import annotations

import hashlib
import logging
import os
import shutil
import tarfile
import uuid
from pathlib import Path
from typing import Any, Dict, List, Set, Tuple

from agent_core.autonomous.lib_bejson_modern_agent_autonomous_schemas import (
    _read_105a_records,
    _write_105a_records,
)
from agent_core.primitives.lib_bejson_modern_agent_core_bootstrap import utc_now_iso

VERSION = 10110
LOGGER = logging.getLogger("modern_agent.autonomous.vfs")

CHECKPOINT_INDEX_FIELDS: List[Tuple[str, str]] = [
    ("checkpoint_id", "string"),
    ("step_id", "string"),
    ("workspace_root", "string"),
    ("archive_path", "string"),
    ("file_count", "integer"),
    ("sha256", "string"),
    ("created_at", "string"),
]

DEFAULT_SKIP_DIRS: Set[str] = {
    ".git", "__pycache__", ".pytest_cache", ".mypy_cache", ".vfs_checkpoints",
    "config", "lib", "db", "data", ".modern_agent_backups",
}
def _stream_sha256(file_path: Path, chunk_size: int = 65536) -> str:
    h = hashlib.sha256()
    with open(file_path, "rb") as fh:
        while True:
            chunk = fh.read(chunk_size)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()
DEFAULT_SKIP_SUFFIXES: Set[str] = {".pyc", ".pyo", ".lock"}


class VfsCheckpointManager:
    """Captures atomic tar.gz workspace snapshots and rolls back cleanly on stagnation."""

    def __init__(
        self,
        workspace_root: Path | str,
        checkpoint_dir: Path | str,
    ) -> None:
        self.workspace_root = Path(workspace_root).resolve()
        self.checkpoint_dir = Path(checkpoint_dir).resolve()
        self.checkpoint_dir.mkdir(parents=True, exist_ok=True)
        self.index_path = self.checkpoint_dir / "vfs_checkpoints.105a.bejson"

    def _is_excluded(self, path: Path) -> bool:
        # Skip symlinks before resolve() so symlinks pointing outside workspace never raise ValueError (FUN-23)
        if path.is_symlink():
            return True
        resolved = path.resolve()
        if resolved == self.checkpoint_dir or self.checkpoint_dir in resolved.parents:
            return True
        try:
            rel_parts = resolved.relative_to(self.workspace_root).parts
        except ValueError:
            return True
        if any(part in DEFAULT_SKIP_DIRS for part in rel_parts):
            return True
        if resolved.is_file() and resolved.suffix in DEFAULT_SKIP_SUFFIXES:
            return True
        return False

    def checkpoint(self, step_id: str) -> Dict[str, Any]:
        """Create a tar.gz snapshot of workspace_root and register it in vfs_checkpoints.105a.bejson."""
        if not self.workspace_root.is_dir():
            raise FileNotFoundError(f"Workspace root does not exist: {self.workspace_root}")

        ckpt_id = f"ckpt-{uuid.uuid4().hex[:12]}"
        archive_path = self.checkpoint_dir / f"{ckpt_id}.tar.gz"
        file_count = 0

        with tarfile.open(archive_path, "w:gz") as tf:
            for item in sorted(self.workspace_root.rglob("*")):
                if self._is_excluded(item):
                    continue
                if item.is_file():
                    arcname = item.relative_to(self.workspace_root).as_posix()
                    tf.add(item, arcname=arcname, recursive=False)
                    file_count += 1

        digest = _stream_sha256(archive_path)
        record: Dict[str, Any] = {
            "checkpoint_id": ckpt_id,
            "step_id": str(step_id),
            "workspace_root": str(self.workspace_root),
            "archive_path": str(archive_path),
            "file_count": file_count,
            "sha256": digest,
            "created_at": utc_now_iso(),
        }
        existing = self.list_checkpoints()
        existing.append(record)
        _write_105a_records(self.index_path, "VfsCheckpoint", CHECKPOINT_INDEX_FIELDS, existing)
        LOGGER.info("Created VFS checkpoint %s (%d files)", ckpt_id, file_count)
        return record

    def list_checkpoints(self) -> List[Dict[str, Any]]:
        """Return all registered checkpoint metadata records."""
        return _read_105a_records(self.index_path)

    def rollback(self, checkpoint_id: str) -> Dict[str, Any]:
        """Restore workspace_root to the exact file state captured in checkpoint_id."""
        records = self.list_checkpoints()
        match = next((r for r in records if r.get("checkpoint_id") == checkpoint_id), None)
        if match is None:
            raise KeyError(f"Unknown checkpoint_id: {checkpoint_id}")

        archive_path = Path(str(match["archive_path"]))
        if not archive_path.is_file():
            raise FileNotFoundError(f"Checkpoint archive missing: {archive_path}")

        actual_sha = _stream_sha256(archive_path)
        if actual_sha != str(match["sha256"]):
            raise ValueError(f"Checkpoint archive integrity mismatch for {checkpoint_id}")

        # Write rollback journal before mutating workspace (FUN-23)
        journal_path = self.checkpoint_dir / "rollback_journal.json"
        import json as _json
        journal_path.write_text(
            _json.dumps({"checkpoint_id": checkpoint_id, "archive_path": str(archive_path), "started_at": utc_now_iso()}),
            encoding="utf-8",
        )
        # Remove current non-excluded files and empty directories before restoring
        removed_files = 0
        for item in sorted(self.workspace_root.rglob("*"), reverse=True):
            if self._is_excluded(item):
                continue
            if item.is_file() or item.is_symlink():
                item.unlink()
                removed_files += 1
            elif item.is_dir():
                try:
                    item.rmdir()
                except OSError:
                    pass

        restored_files = 0
        with tarfile.open(archive_path, "r:gz") as tf:
            for member in tf.getmembers():
                if not member.isfile():
                    continue
                # Path traversal guard
                dest = (self.workspace_root / member.name).resolve()
                if self.workspace_root not in dest.parents and dest != self.workspace_root:
                    raise ValueError(f"Unsafe archive member path: {member.name}")
                dest.parent.mkdir(parents=True, exist_ok=True)
                extracted = tf.extractfile(member)
                if extracted is not None:
                    with extracted, open(dest, "wb") as out_f:
                        shutil.copyfileobj(extracted, out_f)
                    os.chmod(dest, member.mode & 0o777)
                    restored_files += 1

        try:
            journal_path.unlink(missing_ok=True)
        except OSError:
            pass
        LOGGER.info(
            "Rolled back workspace to %s (removed=%d, restored=%d)",
            checkpoint_id,
            removed_files,
            restored_files,
        )
        return {
            "checkpoint_id": checkpoint_id,
            "step_id": str(match["step_id"]),
            "removed_files": removed_files,
            "restored_files": restored_files,
        }
