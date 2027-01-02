# Domains: [global, python, agent_harness, automation]
"""
lib_bejson_modern_agent_autonomous_schemas.py | Strict BEJSON 105a stores for GoalContract, TaskDagStore, and ReflectionLedger in Modern_Agent's continuous autonomous loop | 10110 | 2026-12-20 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | 7b2e9c41-5a63-4f18-8c24-3e9a1f7d6b52
"""
from __future__ import annotations

import json
import logging
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from agent_core.primitives.lib_bejson_modern_agent_atomic_writer import write_document_atomically
from agent_core.primitives.lib_bejson_modern_agent_core_bootstrap import (
    ResilientPIDLock,
    core_add_record_105,
    core_create_105a,
    core_define_field,
    core_get_field_map,
    core_load_file,
    core_validate,
    utc_now_iso,
)

VERSION = 10110
SCHEMA_VERSION = "1.0.0"
LOGGER = logging.getLogger("modern_agent.autonomous.schemas")

GOAL_CONTRACT_FIELDS: List[Tuple[str, str]] = [
    ("goal_id", "string"),
    ("objective_summary", "string"),
    ("acceptance_criteria_json", "string"),
    ("max_iterations", "integer"),
    ("max_tokens", "integer"),
    ("max_wall_time_sec", "integer"),
    ("target_repo_path", "string"),
    ("created_at", "string"),
]

TASK_DAG_FIELDS: List[Tuple[str, str]] = [
    ("task_id", "string"),
    ("description", "string"),
    ("dependencies_json", "string"),
    ("status", "string"),
    ("verification_hint", "string"),
    ("updated_at", "string"),
]

REFLECTION_LEDGER_FIELDS: List[Tuple[str, str]] = [
    ("iteration", "integer"),
    ("subtask_id", "string"),
    ("error_signature", "string"),
    ("failure_delta", "string"),
    ("attempted_fix", "string"),
    ("created_at", "string"),
]


def _write_105a_records(
    target_path: Path,
    record_type: str,
    fields: List[Tuple[str, str]],
    records: List[Dict[str, Any]],
) -> None:
    """Atomically write and validate a strict BEJSON 105a multi-record file under ResilientPIDLock."""
    target_path.parent.mkdir(parents=True, exist_ok=True)
    doc = core_create_105a(
        record_type,
        [],
        Owner_Module="lib_bejson_modern_agent_autonomous_schemas",
        Autonomous_Schema_Version=SCHEMA_VERSION,
    )
    for name, ftype in fields:
        core_define_field(doc, name, ftype)
    for rec in records:
        core_add_record_105(doc, [rec[name] for name, _ in fields])
    val_res = core_validate(doc)
    if not val_res.valid:
        raise ValueError(f"BEJSON 105a validation failed for {target_path.name}: {val_res.errors}")
    with ResilientPIDLock(target_path):
        write_document_atomically(target_path, doc)


def _read_105a_records(target_path: Path) -> List[Dict[str, Any]]:
    """Read all records from a BEJSON 105a file, returning [] if absent."""
    if not target_path.exists():
        return []
    doc = core_load_file(target_path)
    val_res = core_validate(doc)
    if not val_res.valid:
        raise ValueError(f"BEJSON 105a validation failed reading {target_path.name}: {val_res.errors}")
    fmap = core_get_field_map(doc)
    rows: List[Dict[str, Any]] = []
    for row in doc.get("Values") or []:
        rows.append(
            {
                name: row[idx] if idx < len(row) else ""
                for name, idx in fmap.items()
                if name != "record_uuid"
            }
        )
    return rows


@dataclass
class GoalContract:
    """Machine-verifiable Definition of Done (DoD) and execution budget for an autonomous loop."""

    objective_summary: str
    acceptance_criteria: List[str] = field(default_factory=list)
    max_iterations: int = 8
    max_tokens: int = 250000
    max_wall_time_sec: int = 600
    target_repo_path: str = "."
    goal_id: str = field(default_factory=lambda: f"goal-{uuid.uuid4().hex[:12]}")
    created_at: str = field(default_factory=utc_now_iso)

    def to_record(self) -> Dict[str, Any]:
        """Serialize into a primitive-only BEJSON 105a record dictionary."""
        return {
            "goal_id": str(self.goal_id),
            "objective_summary": str(self.objective_summary),
            "acceptance_criteria_json": json.dumps(list(self.acceptance_criteria), ensure_ascii=False),
            "max_iterations": max(1, int(self.max_iterations)),
            "max_tokens": max(1, int(self.max_tokens)),
            "max_wall_time_sec": max(1, int(self.max_wall_time_sec)),
            "target_repo_path": str(self.target_repo_path),
            "created_at": str(self.created_at),
        }

    def save(self, path: Path | str) -> Path:
        """Persist this GoalContract atomically to a BEJSON 105a file."""
        target = Path(path)
        _write_105a_records(target, "GoalContract", GOAL_CONTRACT_FIELDS, [self.to_record()])
        return target

    @classmethod
    def load(cls, path: Path | str) -> "GoalContract":
        """Load a GoalContract from a persisted BEJSON 105a file."""
        rows = _read_105a_records(Path(path))
        if not rows:
            raise ValueError(f"No GoalContract records found in {path}")
        row = rows[-1]
        criteria = json.loads(str(row.get("acceptance_criteria_json") or "[]"))
        return cls(
            goal_id=str(row["goal_id"]),
            objective_summary=str(row["objective_summary"]),
            acceptance_criteria=[str(c) for c in criteria],
            max_iterations=int(row["max_iterations"]),
            max_tokens=int(row["max_tokens"]),
            max_wall_time_sec=int(row["max_wall_time_sec"]),
            target_repo_path=str(row["target_repo_path"]),
            created_at=str(row["created_at"]),
        )


@dataclass
class TaskDagNode:
    """Single node in the persistent autonomous Task DAG."""

    task_id: str
    description: str
    dependencies: List[str] = field(default_factory=list)
    status: str = "PENDING"
    verification_hint: str = ""
    updated_at: str = field(default_factory=utc_now_iso)

    def to_record(self) -> Dict[str, Any]:
        """Serialize into a primitive-only BEJSON 105a record dictionary."""
        return {
            "task_id": str(self.task_id),
            "description": str(self.description),
            "dependencies_json": json.dumps(list(self.dependencies), ensure_ascii=False),
            "status": str(self.status),
            "verification_hint": str(self.verification_hint),
            "updated_at": str(self.updated_at),
        }


class TaskDagStore:
    """Persistent BEJSON 105a Task DAG with dependency resolution and cycle validation."""

    def __init__(self, file_path: Path | str) -> None:
        self.file_path = Path(file_path)
        self._nodes: Dict[str, TaskDagNode] = {}
        if self.file_path.exists():
            self.load()

    def set_nodes(self, nodes: List[TaskDagNode]) -> None:
        """Replace DAG nodes after validating there are no dependency cycles."""
        node_map = {n.task_id: n for n in nodes}
        self._validate_acyclic(node_map)
        self._nodes = node_map
        self.save()

    @staticmethod
    def _validate_acyclic(node_map: Dict[str, TaskDagNode]) -> None:
        visiting: set[str] = set()
        visited: set[str] = set()

        def _dfs(tid: str) -> None:
            if tid in visited:
                return
            if tid in visiting:
                raise ValueError(f"Cycle detected in Task DAG involving '{tid}'")
            visiting.add(tid)
            node = node_map.get(tid)
            if node is not None:
                for dep in node.dependencies:
                    if dep in node_map:
                        _dfs(dep)
            visiting.remove(tid)
            visited.add(tid)

        for tid in node_map:
            _dfs(tid)

    def next_ready_task(self) -> Optional[TaskDagNode]:
        """Return the first PENDING task whose dependencies are all DONE."""
        for node in self._nodes.values():
            if node.status != "PENDING":
                continue
            deps_satisfied = all(
                (dep in self._nodes and self._nodes[dep].status == "DONE")
                for dep in node.dependencies
            )
            if deps_satisfied:
                return node
        return None

    def mark_status(self, task_id: str, status: str) -> None:
        """Update a task's status and persist atomically."""
        if task_id not in self._nodes:
            raise KeyError(f"Unknown task_id: {task_id}")
        self._nodes[task_id].status = status
        self._nodes[task_id].updated_at = utc_now_iso()
        self.save()

    def reset_incomplete(self) -> None:
        """Reset RUNNING or FAILED tasks back to PENDING (used after rollback/replan)."""
        for node in self._nodes.values():
            if node.status in ("RUNNING", "FAILED"):
                node.status = "PENDING"
                node.updated_at = utc_now_iso()
        self.save()

    def all_done(self) -> bool:
        """Return True when at least one task exists and all tasks are DONE."""
        return bool(self._nodes) and all(n.status == "DONE" for n in self._nodes.values())

    def list_nodes(self) -> List[TaskDagNode]:
        """Return all DAG nodes in insertion order."""
        return list(self._nodes.values())

    def save(self) -> None:
        """Persist all DAG nodes to BEJSON 105a."""
        _write_105a_records(
            self.file_path,
            "TaskDagNode",
            TASK_DAG_FIELDS,
            [n.to_record() for n in self._nodes.values()],
        )

    def load(self) -> None:
        """Load DAG nodes from BEJSON 105a."""
        rows = _read_105a_records(self.file_path)
        loaded: Dict[str, TaskDagNode] = {}
        for row in rows:
            deps = json.loads(str(row.get("dependencies_json") or "[]"))
            node = TaskDagNode(
                task_id=str(row["task_id"]),
                description=str(row["description"]),
                dependencies=[str(d) for d in deps],
                status=str(row["status"]),
                verification_hint=str(row.get("verification_hint", "")),
                updated_at=str(row.get("updated_at", "")),
            )
            loaded[node.task_id] = node
        self._nodes = loaded


@dataclass
class ReflectionEntry:
    """Single failure-delta reflection recorded when verification fails."""

    iteration: int
    subtask_id: str
    error_signature: str
    failure_delta: str
    attempted_fix: str
    created_at: str = field(default_factory=utc_now_iso)

    def to_record(self) -> Dict[str, Any]:
        """Serialize into a primitive-only BEJSON 105a record dictionary."""
        return {
            "iteration": int(self.iteration),
            "subtask_id": str(self.subtask_id),
            "error_signature": str(self.error_signature),
            "failure_delta": str(self.failure_delta),
            "attempted_fix": str(self.attempted_fix),
            "created_at": str(self.created_at),
        }


class ReflectionLedger:
    """Persistent BEJSON 105a failure-delta ledger hydrated into subsequent retries."""

    def __init__(self, file_path: Path | str) -> None:
        self.file_path = Path(file_path)
        self._entries: List[ReflectionEntry] = []
        if self.file_path.exists():
            self.load()

    def record(
        self,
        *,
        iteration: int,
        subtask_id: str,
        error_signature: str,
        failure_delta: str,
        attempted_fix: str,
    ) -> ReflectionEntry:
        """Append a reflection entry and persist atomically."""
        entry = ReflectionEntry(
            iteration=iteration,
            subtask_id=subtask_id,
            error_signature=error_signature,
            failure_delta=failure_delta,
            attempted_fix=attempted_fix,
        )
        self._entries.append(entry)
        self.save()
        return entry

    def recent(self, limit: int = 5) -> List[ReflectionEntry]:
        """Return up to the last `limit` reflection entries."""
        if limit <= 0:
            return []
        return list(self._entries[-limit:])

    def format_prompt_context(self, limit: int = 5) -> str:
        """Render recent reflections into a concise prompt block to prevent repeating failed fixes."""
        items = self.recent(limit=limit)
        if not items:
            return ""
        lines = ["PRIOR FAILURE REFLECTIONS (do NOT repeat these failed fixes):"]
        for item in items:
            lines.append(
                f"- Iter {item.iteration} [{item.subtask_id}] sig={item.error_signature}: "
                f"{item.failure_delta} (attempted: {item.attempted_fix[:160]})"
            )
        return "\n".join(lines)

    def save(self) -> None:
        """Persist all reflection entries to BEJSON 105a."""
        _write_105a_records(
            self.file_path,
            "ReflectionEntry",
            REFLECTION_LEDGER_FIELDS,
            [e.to_record() for e in self._entries],
        )

    def load(self) -> None:
        """Load reflection entries from BEJSON 105a."""
        rows = _read_105a_records(self.file_path)
        self._entries = [
            ReflectionEntry(
                iteration=int(r["iteration"]),
                subtask_id=str(r["subtask_id"]),
                error_signature=str(r["error_signature"]),
                failure_delta=str(r["failure_delta"]),
                attempted_fix=str(r["attempted_fix"]),
                created_at=str(r.get("created_at", "")),
            )
            for r in rows
        ]
