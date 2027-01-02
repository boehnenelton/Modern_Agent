# Domains: [global, python, bejson105, libraries_105]
"""
lib_bejson_modern_agent_workspace_backup.py | Hardened pre-write workspace backups, unified diffs, named checkpoints, checkpoint listing, and SHA-256 verified atomic rollback backed by BEJSON 105a ledgers | 10109 | 2026-12-18 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | 7c4a1e83-5d29-4b60-8f12-9a3e6c5b1d40
"""
from __future__ import annotations

import difflib
import hashlib
import secrets
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from agent_core.primitives.lib_bejson_modern_agent_core_bootstrap import (
    ResilientPIDLock,
    utc_now_iso,
    core_add_record_105,
    core_atomic_write,
    core_create_105a,
    core_define_field,
    core_get_field_map,
    core_load_file,
    core_validate,
)
from agent_core.spi.lib_bejson_modern_agent_interfaces import AtomicWriterInterface

VERSION = 10109
BACKUP_DIR_NAME = ".modern_agent_backups"
LEDGER_FILENAME = "backup_ledger.105a.bejson"
CHECKPOINTS_FILENAME = "checkpoints.105a.bejson"
MAX_BACKUP_FILE_BYTES = 5 * 1024 * 1024
MAX_BACKUP_SNAPSHOTS = 200




def _backup_dir(workspace_root: Path) -> Path:
    return workspace_root.resolve() / BACKUP_DIR_NAME


def _is_inside_dir(candidate: Path, parent: Path) -> bool:
    try:
        candidate.relative_to(parent)
        return True
    except ValueError:
        return False


def _resolve_confined_snapshot(bdir: Path, backup_file: str) -> Optional[Path]:
    """Confine snapshot lookup strictly to a non-symlink plain filename inside bdir."""
    name = str(backup_file or "").strip()
    if not name or "/" in name or "\\" in name or ".." in name:
        return None
    if Path(name).name != name:
        return None
    raw_path = bdir / name
    if raw_path.is_symlink():
        return None
    resolved_bdir = bdir.resolve()
    resolved_snap = raw_path.resolve()
    if resolved_snap == resolved_bdir or not _is_inside_dir(resolved_snap, resolved_bdir):
        return None
    return resolved_snap


def _load_or_create_ledger(workspace_root: Path) -> Tuple[Path, dict]:
    bdir = _backup_dir(workspace_root)
    ledger_path = bdir / LEDGER_FILENAME
    if ledger_path.is_file() and not ledger_path.is_symlink():
        doc = core_load_file(str(ledger_path))
        if doc is not None:
            return ledger_path, doc
    doc = core_create_105a("WorkspaceBackup", [])
    for fname, ftype in (
        ("backup_id", "string"),
        ("relative_path", "string"),
        ("sha256_before", "string"),
        ("backup_file", "string"),
        ("tool_name", "string"),
        ("timestamp_utc", "string"),
    ):
        core_define_field(doc, fname, ftype)
    return ledger_path, doc


def _load_or_create_checkpoints(workspace_root: Path) -> Tuple[Path, dict]:
    bdir = _backup_dir(workspace_root)
    cp_path = bdir / CHECKPOINTS_FILENAME
    if cp_path.is_file() and not cp_path.is_symlink():
        doc = core_load_file(str(cp_path))
        if doc is not None:
            return cp_path, doc
    doc = core_create_105a("WorkspaceCheckpoint", [])
    for fname, ftype in (
        ("label", "string"),
        ("backup_ids_csv", "string"),
        ("timestamp_utc", "string"),
    ):
        core_define_field(doc, fname, ftype)
    return cp_path, doc


def _checkpoint_referenced_backup_ids(bdir: Path) -> set:
    cp_path = bdir / CHECKPOINTS_FILENAME
    if not cp_path.is_file() or cp_path.is_symlink():
        return set()
    cp_doc = core_load_file(str(cp_path))
    if not isinstance(cp_doc, dict):
        return set()
    fmap = core_get_field_map(cp_doc)
    csv_idx = fmap.get("backup_ids_csv")
    if csv_idx is None:
        return set()
    referenced = set()
    for row in cp_doc.get("Values", []):
        if csv_idx < len(row):
            for bid in str(row[csv_idx]).split(","):
                if bid.strip():
                    referenced.add(bid.strip())
    return referenced


def _prune_old_snapshots(bdir: Path, doc: dict) -> None:
    values = doc.get("Values", [])
    if len(values) <= MAX_BACKUP_SNAPSHOTS:
        return
    fmap = core_get_field_map(doc)
    bf_idx = fmap.get("backup_file")
    bid_idx = fmap.get("backup_id")
    protected_ids = _checkpoint_referenced_backup_ids(bdir)
    overflow = len(values) - MAX_BACKUP_SNAPSHOTS
    kept = []
    removed = []
    for row in values:
        bid = str(row[bid_idx]) if (bid_idx is not None and bid_idx < len(row)) else ""
        if len(removed) < overflow and bid not in protected_ids:
            removed.append(row)
        else:
            kept.append(row)
    doc["Values"] = kept
    if bf_idx is not None:
        for row in removed:
            if bf_idx < len(row):
                snap = _resolve_confined_snapshot(bdir, str(row[bf_idx]))
                if snap is not None and snap.is_file():
                    try:
                        snap.unlink()
                    except OSError:
                        pass


def snapshot_before_write(
    workspace_root: Path,
    target_path: Path,
    tool_name: str,
    atomic_writer: AtomicWriterInterface,
) -> Optional[str]:
    """Snapshot an existing file before mutation and log it to the BEJSON 105a backup ledger."""
    if not target_path.is_file() or target_path.is_symlink():
        return None
    ws = workspace_root.resolve()
    bdir = _backup_dir(ws)
    resolved_target = target_path.resolve()
    if not _is_inside_dir(resolved_target, ws) or _is_inside_dir(resolved_target, bdir):
        return None
    try:
        if resolved_target.stat().st_size > MAX_BACKUP_FILE_BYTES:
            return None
    except OSError:
        return None

    rel = resolved_target.relative_to(ws).as_posix()
    raw_bytes = resolved_target.read_bytes()
    digest = hashlib.sha256(raw_bytes).hexdigest()
    backup_id = f"bak_{secrets.token_hex(6)}"
    bdir.mkdir(parents=True, exist_ok=True)
    snap_name = f"{backup_id}.bak"
    snap_path = bdir / snap_name
    atomic_writer.replace_content(snap_path, raw_bytes)

    ledger_lock_target = bdir / LEDGER_FILENAME
    with ResilientPIDLock(str(ledger_lock_target)):
        ledger_path, doc = _load_or_create_ledger(ws)
        core_add_record_105(doc, [backup_id, rel, digest, snap_name, tool_name, utc_now_iso()])
        _prune_old_snapshots(bdir, doc)
        res = core_validate(doc)
        if not res.valid:
            try:
                snap_path.unlink(missing_ok=True)
            except OSError:
                pass
            return None
        core_atomic_write(str(ledger_path), doc)
    return backup_id


def list_backups(workspace_root: Path) -> List[Dict[str, str]]:
    """Return all recorded backups in chronological order."""
    ledger_path = _backup_dir(workspace_root) / LEDGER_FILENAME
    if not ledger_path.is_file() or ledger_path.is_symlink():
        return []
    doc = core_load_file(str(ledger_path))
    if doc is None:
        return []
    fmap = core_get_field_map(doc)
    items: List[Dict[str, str]] = []
    for row in doc.get("Values", []):
        items.append({
            "backup_id": str(row[fmap["backup_id"]]),
            "relative_path": str(row[fmap["relative_path"]]),
            "sha256_before": str(row[fmap["sha256_before"]]),
            "backup_file": str(row[fmap["backup_file"]]),
            "tool_name": str(row[fmap["tool_name"]]),
            "timestamp_utc": str(row[fmap["timestamp_utc"]]),
        })
    return items


def list_checkpoints(workspace_root: Path) -> List[Dict[str, str]]:
    """Return all recorded named checkpoints in chronological order."""
    cp_path = _backup_dir(workspace_root) / CHECKPOINTS_FILENAME
    if not cp_path.is_file() or cp_path.is_symlink():
        return []
    doc = core_load_file(str(cp_path))
    if doc is None:
        return []
    fmap = core_get_field_map(doc)
    items: List[Dict[str, str]] = []
    for row in doc.get("Values", []):
        csv_val = str(row[fmap["backup_ids_csv"]]).strip()
        ids = [x for x in csv_val.split(",") if x]
        items.append({
            "label": str(row[fmap["label"]]),
            "backup_ids_csv": csv_val,
            "file_count": str(len(ids)),
            "timestamp_utc": str(row[fmap["timestamp_utc"]]),
        })
    return items


def compute_diff_against_latest_backup(workspace_root: Path, target_path: Path) -> Tuple[bool, str]:
    """Return (found_backup, unified_diff_text) comparing target_path to its latest snapshot."""
    ws = workspace_root.resolve()
    bdir = _backup_dir(ws)
    rel = target_path.resolve().relative_to(ws).as_posix()
    matches = [b for b in list_backups(ws) if b["relative_path"] == rel]
    if not matches:
        return False, f"no backup recorded for {rel}"
    latest = matches[-1]
    snap_path = _resolve_confined_snapshot(bdir, latest["backup_file"])
    if snap_path is None or not snap_path.is_file():
        return False, f"backup payload missing or confined check failed for {latest['backup_id']}"
    snap_bytes = snap_path.read_bytes()
    actual_sha = hashlib.sha256(snap_bytes).hexdigest()
    if actual_sha != latest["sha256_before"]:
        return False, f"backup integrity mismatch for {latest['backup_id']}"
    old_lines = snap_bytes.decode("utf-8", errors="replace").splitlines(keepends=True)
    new_lines = (
        target_path.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)
        if target_path.is_file()
        else []
    )
    diff_lines = list(
        difflib.unified_diff(
            old_lines,
            new_lines,
            fromfile=f"{rel} ({latest['backup_id']})",
            tofile=f"{rel} (current)",
        )
    )
    if not diff_lines:
        return True, f"no changes vs {latest['backup_id']} ({rel})"
    return True, "".join(diff_lines)


def create_checkpoint(workspace_root: Path, label: str) -> Tuple[bool, str]:
    """Record a named checkpoint referencing the latest backup ID per modified file."""
    clean_label = str(label or "").strip()
    if not clean_label:
        return False, "checkpoint label cannot be empty"
    ws = workspace_root.resolve()
    bdir = _backup_dir(ws)
    bdir.mkdir(parents=True, exist_ok=True)
    latest_by_path: Dict[str, str] = {}
    for item in list_backups(ws):
        latest_by_path[item["relative_path"]] = item["backup_id"]
    ids_csv = ",".join(latest_by_path.values())
    with ResilientPIDLock(str(bdir / CHECKPOINTS_FILENAME)):
        cp_path, doc = _load_or_create_checkpoints(ws)
        core_add_record_105(doc, [clean_label, ids_csv, utc_now_iso()])
        res = core_validate(doc)
        if not res.valid:
            return False, f"checkpoint validation failed: {res.errors}"
        core_atomic_write(str(cp_path), doc)
    return True, f"checkpoint '{clean_label}' saved ({len(latest_by_path)} tracked file(s))"


def restore_backup_or_checkpoint(
    workspace_root: Path,
    identifier: str,
    atomic_writer: AtomicWriterInterface,
) -> Tuple[bool, str]:
    """Restore either a single backup_id or all backups in a named checkpoint after SHA-256 verification."""
    ws = workspace_root.resolve()
    bdir = _backup_dir(ws)
    target_id = str(identifier or "").strip()
    backups = {b["backup_id"]: b for b in list_backups(ws)}

    if not target_id:
        all_items = list_backups(ws)
        if not all_items:
            return False, "no backups available to restore"
        target_id = all_items[-1]["backup_id"]

    ids_to_restore: List[str] = []
    if target_id in backups:
        ids_to_restore = [target_id]
    else:
        cp_path = bdir / CHECKPOINTS_FILENAME
        if cp_path.is_file() and not cp_path.is_symlink():
            doc = core_load_file(str(cp_path))
            if doc is not None:
                fmap = core_get_field_map(doc)
                for row in reversed(doc.get("Values", [])):
                    if str(row[fmap["label"]]) == target_id:
                        csv_val = str(row[fmap["backup_ids_csv"]]).strip()
                        ids_to_restore = [x for x in csv_val.split(",") if x]
                        break

    if not ids_to_restore:
        return False, f"backup or checkpoint not found: {target_id}"

    restored: List[str] = []
    integrity_errors: List[str] = []
    for bid in ids_to_restore:
        meta = backups.get(bid)
        if meta is None:
            continue
        snap_path = _resolve_confined_snapshot(bdir, meta["backup_file"])
        if snap_path is None or not snap_path.is_file():
            integrity_errors.append(f"{bid}: confined payload missing")
            continue
        raw_bytes = snap_path.read_bytes()
        if hashlib.sha256(raw_bytes).hexdigest() != meta["sha256_before"]:
            integrity_errors.append(f"{bid}: sha256 mismatch")
            continue
        raw_dest = ws / meta["relative_path"]
        if raw_dest.is_symlink():
            integrity_errors.append(f"{bid}: destination is symlink")
            continue
        dest = raw_dest.resolve()
        if dest == ws or not _is_inside_dir(dest, ws) or _is_inside_dir(dest, bdir):
            integrity_errors.append(f"{bid}: destination out of bounds")
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.is_file() and not dest.is_symlink():
            snapshot_before_write(ws, dest, "restore_file_pre_undo", atomic_writer)
        atomic_writer.replace_content(dest, raw_bytes)
        restored.append(f"{meta['relative_path']} ({bid})")

    if integrity_errors and not restored:
        return False, "restore blocked due to integrity check failure: " + "; ".join(integrity_errors)
    if not restored:
        return False, f"no restorable payloads found for {target_id}"
    suffix = (" | skipped: " + "; ".join(integrity_errors)) if integrity_errors else ""
    return True, "restored: " + ", ".join(restored) + suffix
