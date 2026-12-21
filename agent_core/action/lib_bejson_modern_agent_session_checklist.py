# Domains: [global, python, data_bejson, libraries_105]
"""
lib_bejson_modern_agent_session_checklist.py | Persistent BEJSON 105a session checklist for multi-step task tracking and Context Bubble hydration | 10109 | 2026-12-17 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | 91a3f5c8-4b2d-4e7a-9c1f-6d8e2b4a7c31
"""
from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Tuple

from agent_core.primitives.lib_bejson_modern_agent_core_bootstrap import (
    utc_now_iso,
    core_add_record_105,
    core_atomic_write,
    core_create_105a,
    core_define_field,
    core_get_field_map,
    core_load_file,
    core_validate,
)

VERSION = 10109
CHECKLIST_FILENAME = ".modern_agent_checklist.105a.bejson"




def checklist_path_for(workspace_root: Path) -> Path:
    return workspace_root.resolve() / CHECKLIST_FILENAME


def _new_checklist_doc(title: str) -> dict:
    doc = core_create_105a("SessionChecklistItem", [])
    doc["Checklist_Title"] = str(title or "Session Checklist").strip()
    for fname, ftype in (
        ("task_id", "integer"),
        ("description", "string"),
        ("done", "boolean"),
        ("updated_utc", "string"),
    ):
        core_define_field(doc, fname, ftype)
    return doc


def _save_doc(path: Path, doc: dict) -> Tuple[bool, str]:
    res = core_validate(doc)
    if not res.valid:
        return False, f"checklist validation failed: {res.errors}"
    core_atomic_write(str(path), doc)
    return True, "ok"


def checklist_create(workspace_root: Path, title: str, tasks: List[str]) -> Tuple[bool, str]:
    clean_tasks = [str(t).strip() for t in tasks if str(t).strip()]
    if not clean_tasks:
        return False, "checklist_create requires at least one non-empty task"
    path = checklist_path_for(workspace_root)
    doc = _new_checklist_doc(title)
    now = utc_now_iso()
    for idx, task_text in enumerate(clean_tasks, start=1):
        core_add_record_105(doc, [idx, task_text, False, now])
    ok, msg = _save_doc(path, doc)
    if not ok:
        return False, msg
    return True, f"created checklist '{doc['Checklist_Title']}' with {len(clean_tasks)} task(s)"


def checklist_add(workspace_root: Path, task_text: str) -> Tuple[bool, str]:
    clean = str(task_text or "").strip()
    if not clean:
        return False, "checklist_add requires non-empty task text"
    path = checklist_path_for(workspace_root)
    doc = core_load_file(str(path)) if path.is_file() else _new_checklist_doc("Session Checklist")
    if doc is None:
        doc = _new_checklist_doc("Session Checklist")
    fmap = core_get_field_map(doc)
    next_id = max((int(r[fmap["task_id"]]) for r in doc.get("Values", [])), default=0) + 1
    core_add_record_105(doc, [next_id, clean, False, utc_now_iso()])
    ok, msg = _save_doc(path, doc)
    if not ok:
        return False, msg
    return True, f"added task #{next_id}: {clean}"


def checklist_check(workspace_root: Path, task_id: int, done: bool = True) -> Tuple[bool, str]:
    path = checklist_path_for(workspace_root)
    if not path.is_file():
        return False, "no active checklist found"
    doc = core_load_file(str(path))
    if doc is None:
        return False, "checklist unreadable"
    fmap = core_get_field_map(doc)
    found = False
    for row in doc.get("Values", []):
        if int(row[fmap["task_id"]]) == int(task_id):
            row[fmap["done"]] = bool(done)
            row[fmap["updated_utc"]] = utc_now_iso()
            found = True
            break
    if not found:
        return False, f"task #{task_id} not found"
    ok, msg = _save_doc(path, doc)
    if not ok:
        return False, msg
    state_label = "completed" if done else "reopened"
    return True, f"task #{task_id} marked {state_label}"


def checklist_items(workspace_root: Path) -> Tuple[str, List[Dict[str, object]]]:
    path = checklist_path_for(workspace_root)
    if not path.is_file():
        return "", []
    doc = core_load_file(str(path))
    if doc is None:
        return "", []
    fmap = core_get_field_map(doc)
    title = str(doc.get("Checklist_Title", "Session Checklist"))
    rows: List[Dict[str, object]] = []
    for r in doc.get("Values", []):
        rows.append({
            "task_id": int(r[fmap["task_id"]]),
            "description": str(r[fmap["description"]]),
            "done": bool(r[fmap["done"]]),
            "updated_utc": str(r[fmap["updated_utc"]]),
        })
    return title, rows


def checklist_view(workspace_root: Path) -> str:
    title, items = checklist_items(workspace_root)
    if not items:
        return "no active session checklist"
    done_count = sum(1 for it in items if it["done"])
    lines = [f"{title} ({done_count}/{len(items)} done)"]
    for it in items:
        mark = "x" if it["done"] else " "
        lines.append(f"[{mark}] #{it['task_id']}: {it['description']}")
    return "\n".join(lines)


def render_checklist_context(workspace_root: Path) -> str:
    """Return a compact Context Bubble snippet if incomplete checklist items exist."""
    _title, items = checklist_items(workspace_root)
    if not items or all(it["done"] for it in items):
        return ""
    return f"Active Checklist - {checklist_view(workspace_root)}"
