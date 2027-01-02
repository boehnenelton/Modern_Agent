# Domains: [global, python, agent_harness, automation]
"""
lib_bejson_modern_agent_autonomous_fsm.py | 8-state Continuous Autonomous Loop Controller FSM, Stagnation Circuit Breaker with VFS rollback, and Verified Artifact Delivery Publisher for Modern_Agent | 10110 | 2026-12-20 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | 3a6c9e15-7f42-4d81-9b30-5e2a8c4f1d76
"""
from __future__ import annotations

import hashlib
import logging
import time
import zipfile
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence

from agent_core.autonomous.lib_bejson_modern_agent_autonomous_schemas import (
    GoalContract,
    ReflectionLedger,
    TaskDagNode,
    TaskDagStore,
)
from agent_core.autonomous.lib_bejson_modern_agent_verifier_judge import (
    CheckResult,
    GoalEvaluatorJudge,
    JudgeVerdict,
    RuntimeProbeHarness,
    StaticVerificationGate,
)
from agent_core.autonomous.lib_bejson_modern_agent_vfs_checkpoints import (
    DEFAULT_SKIP_DIRS,
    DEFAULT_SKIP_SUFFIXES,
    VfsCheckpointManager,
)
from agent_core.service.lib_bejson_modern_agent_heartbeat import (
    MODERN_AGENT_GOAL_PROMPT_SUFFIX,
    parse_goal_status,
)

VERSION = 10110
LOGGER = logging.getLogger("modern_agent.autonomous.fsm")


class FsmState(str, Enum):
    """Explicit 8-state Finite State Machine for Modern_Agent's continuous autonomous loop."""

    INIT = "INIT"
    PLAN = "PLAN"
    EXECUTE = "EXECUTE"
    VERIFY = "VERIFY"
    REFLECT = "REFLECT"
    ROLLBACK = "ROLLBACK"
    DELIVER = "DELIVER"
    HALTED = "HALTED"


class StagnationCircuitBreaker:
    """Guards the autonomous loop against budget exhaustion and repeated identical failures."""

    def __init__(
        self,
        *,
        max_iterations: int = 8,
        max_wall_time_sec: float = 600.0,
        stagnation_threshold: int = 3,
    ) -> None:
        self.max_iterations = max(1, int(max_iterations))
        self.max_wall_time_sec = max(1.0, float(max_wall_time_sec))
        self.stagnation_threshold = max(2, int(stagnation_threshold))
        self._last_signature: str = ""
        self._repeat_count: int = 0

    def evaluate(
        self,
        *,
        iteration: int,
        elapsed_sec: float,
        error_signature: str,
    ) -> str:
        """Return 'ALLOW', 'ROLLBACK_AND_RETRY', or 'HALT_BUDGET'."""
        if iteration >= self.max_iterations or elapsed_sec >= self.max_wall_time_sec:
            return "HALT_BUDGET"
        if error_signature and error_signature == self._last_signature:
            self._repeat_count += 1
        elif error_signature:
            self._last_signature = error_signature
            self._repeat_count = 1
        else:
            self._last_signature = ""
            self._repeat_count = 0

        if self._repeat_count >= self.stagnation_threshold:
            self._repeat_count = 0
            return "ROLLBACK_AND_RETRY"
        return "ALLOW"


class ArtifactDeliveryPublisher:
    """Bundles verified workspace outputs into a SHA-256 verified ZIP archive on Judge PASS."""

    def __init__(self, workspace_root: Path | str, deliveries_dir: Path | str) -> None:
        self.workspace_root = Path(workspace_root).resolve()
        self.deliveries_dir = Path(deliveries_dir).resolve()
        self.deliveries_dir.mkdir(parents=True, exist_ok=True)

    def publish(self, goal_id: str) -> Dict[str, Any]:
        """Package workspace_root into a verified ZIP artifact and return manifest metadata."""
        zip_path = self.deliveries_dir / f"{goal_id}_verified.zip"
        file_count = 0
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for item in sorted(self.workspace_root.rglob("*")):
                if item.is_symlink():
                    continue
                resolved = item.resolve()
                if resolved == self.deliveries_dir or self.deliveries_dir in resolved.parents:
                    continue
                try:
                    rel_parts = resolved.relative_to(self.workspace_root).parts
                except ValueError:
                    continue
                if any(part in DEFAULT_SKIP_DIRS for part in rel_parts):
                    continue
                if resolved.is_file() and resolved.suffix not in DEFAULT_SKIP_SUFFIXES:
                    zf.write(resolved, resolved.relative_to(self.workspace_root).as_posix())
                    file_count += 1

        h = hashlib.sha256()
        with open(zip_path, "rb") as _zf_fh:
            while True:
                _chunk = _zf_fh.read(65536)
                if not _chunk:
                    break
                h.update(_chunk)
        digest = h.hexdigest()
        return {
            "goal_id": goal_id,
            "archive_path": str(zip_path),
            "file_count": file_count,
            "size_bytes": zip_path.stat().st_size,
            "sha256": digest,
        }


class ContinuousAutonomousController:
    """8-state Continuous Autonomous Loop Controller built natively for Modern_Agent."""

    def __init__(
        self,
        service: Any,
        *,
        workspace_root: Path | str,
        state_dir: Path | str,
        check_commands: Sequence[str] = (),
        http_probes: Sequence[Dict[str, Any]] = (),
        custom_probes: Sequence[Callable[[], CheckResult]] = (),
        stagnation_threshold: int = 3,
        turn_timeout_sec: float = 120.0,
    ) -> None:
        self._service = service
        self.workspace_root = Path(workspace_root).resolve()
        self.state_dir = Path(state_dir).resolve()
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.stagnation_threshold = max(2, int(stagnation_threshold))
        self.turn_timeout_sec = max(5.0, float(turn_timeout_sec))

        self.contract_path = self.state_dir / "goal_contract.105a.bejson"
        self.dag_store = TaskDagStore(self.state_dir / "task_dag.105a.bejson")
        self.reflection_ledger = ReflectionLedger(self.state_dir / "reflection_ledger.105a.bejson")
        self.vfs = VfsCheckpointManager(self.workspace_root, self.state_dir / ".vfs_checkpoints")
        self.static_gate = StaticVerificationGate(self.workspace_root, check_commands)
        self.runtime_probe = RuntimeProbeHarness(http_probes=http_probes, custom_probes=custom_probes)
        self.judge = GoalEvaluatorJudge()
        self.publisher = ArtifactDeliveryPublisher(self.workspace_root, self.state_dir / "deliveries")

        self.state: FsmState = FsmState.INIT
        self.transitions: List[str] = []

    def _transition(self, new_state: FsmState, detail: Optional[Dict[str, Any]] = None) -> None:
        prev = self.state
        self.state = new_state
        self.transitions.append(new_state.value)
        if self._service is not None and hasattr(self._service, "publish_event"):
            self._service.publish_event(
                "FSM_STATE_CHANGE",
                {"from": prev.value, "to": new_state.value, **(detail or {})},
            )

    def _is_killswitch_halted(self) -> bool:
        hb = getattr(self._service, "heartbeat", None)
        if hb is not None:
            if hasattr(hb, "is_halted") and bool(hb.is_halted()):
                return True
            goal_stop = getattr(hb, "_goal_stop", None)
            if goal_stop is not None and hasattr(goal_stop, "is_set") and bool(goal_stop.is_set()):
                return True
        return False

    def run(
        self,
        contract: GoalContract,
        *,
        session_uuid: Optional[str] = None,
        initial_tasks: Optional[List[TaskDagNode]] = None,
    ) -> Dict[str, Any]:
        """Execute the full 8-state autonomous loop until PASS delivery or HALTED."""
        start_mono = time.monotonic()
        self.transitions = []
        self._transition(FsmState.INIT, {"goal_id": contract.goal_id})
        contract.save(self.contract_path)

        target_session = (session_uuid or "").strip()
        if not target_session:
            target_session = str(self._service.create_session()["session_uuid"])

        baseline_ckpt = self.vfs.checkpoint("init_baseline")
        last_good_ckpt_id = str(baseline_ckpt["checkpoint_id"])
        breaker = StagnationCircuitBreaker(
            max_iterations=contract.max_iterations,
            max_wall_time_sec=float(contract.max_wall_time_sec),
            stagnation_threshold=self.stagnation_threshold,
        )

        # PLAN
        self._transition(FsmState.PLAN, {"goal_id": contract.goal_id})
        tasks = initial_tasks or [
            TaskDagNode(
                task_id="task_1",
                description=contract.objective_summary,
                dependencies=[],
                status="PENDING",
                verification_hint="; ".join(contract.acceptance_criteria),
            )
        ]
        self.dag_store.set_nodes(tasks)

        iteration = 0
        rollbacks_performed = 0
        final_status = "HALTED"
        last_verdict: Optional[JudgeVerdict] = None
        delivery_manifest: Dict[str, Any] = {}
        last_reply = ""

        while True:
            if self._is_killswitch_halted():
                final_status = "HALTED_KILLSWITCH"
                self._transition(FsmState.HALTED, {"reason": "killswitch_armed"})
                break

            iteration += 1
            active_task = self.dag_store.next_ready_task()
            if active_task is None:
                # Re-open last task if verification hasn't passed yet
                nodes = self.dag_store.list_nodes()
                active_task = nodes[-1]
                self.dag_store.mark_status(active_task.task_id, "PENDING")

            # EXECUTE
            self._transition(
                FsmState.EXECUTE,
                {"iteration": iteration, "task_id": active_task.task_id},
            )
            self.dag_store.mark_status(active_task.task_id, "RUNNING")
            reflection_block = self.reflection_ledger.format_prompt_context(limit=5)
            criteria_block = "\n".join(f"- {c}" for c in contract.acceptance_criteria) or "- Satisfy the goal cleanly."
            hint_line = f"VERIFICATION HINT: {active_task.verification_hint}\n" if active_task.verification_hint else ""
            token_budget_line = f"TOKEN BUDGET: <= {contract.max_tokens} tokens\n" if getattr(contract, "max_tokens", 0) else ""
            prompt = (
                f"[Autonomous FSM Iteration {iteration}/{contract.max_iterations} | Task {active_task.task_id}]\n"
                f"GOAL: {contract.objective_summary}\n"
                f"ACTIVE SUBTASK: {active_task.description}\n"
                f"{hint_line}"
                f"{token_budget_line}"
                f"ACCEPTANCE CRITERIA:\n{criteria_block}\n"
                f"{(reflection_block + chr(10)) if reflection_block else ''}"
                f"{MODERN_AGENT_GOAL_PROMPT_SUFFIX}"
            )
            outcome = self._service.run_turn(
                target_session,
                prompt,
                timeout_sec=self.turn_timeout_sec,
            )
            last_reply = str(outcome.get("final_text", "") or "")
            status_tag, _ = parse_goal_status(last_reply)

            # VERIFY
            self._transition(FsmState.VERIFY, {"iteration": iteration})
            static_res = self.static_gate.run()
            probe_res = self.runtime_probe.run() if all(r.passed for r in static_res) else []
            verdict = self.judge.evaluate(
                contract,
                static_results=static_res,
                probe_results=probe_res,
                agent_reply=last_reply,
                agent_claimed_complete=(status_tag == "COMPLETE"),
            )
            last_verdict = verdict
            if self._service is not None and hasattr(self._service, "publish_event"):
                self._service.publish_event(
                    "VERIFY_RESULT",
                    {
                        "iteration": iteration,
                        "status": verdict.status,
                        "failure_delta": verdict.failure_delta,
                        "error_signature": verdict.error_signature,
                    },
                )

            if verdict.status == "PASS":
                self.dag_store.mark_status(active_task.task_id, "DONE")
                good_ckpt = self.vfs.checkpoint(f"iter_{iteration}_{active_task.task_id}_pass")
                last_good_ckpt_id = str(good_ckpt["checkpoint_id"])
                if self.dag_store.all_done():
                    self._transition(FsmState.DELIVER, {"goal_id": contract.goal_id})
                    delivery_manifest = self.publisher.publish(contract.goal_id)
                    if self._service is not None and hasattr(self._service, "publish_event"):
                        self._service.publish_event("PREVIEW_READY", delivery_manifest)
                    final_status = "COMPLETE"
                    self._transition(FsmState.HALTED, {"reason": "delivered"})
                    break
                continue

            # REFLECT
            self._transition(FsmState.REFLECT, {"iteration": iteration, "error_signature": verdict.error_signature})
            self.dag_store.mark_status(active_task.task_id, "FAILED")
            self.reflection_ledger.record(
                iteration=iteration,
                subtask_id=active_task.task_id,
                error_signature=verdict.error_signature,
                failure_delta=verdict.failure_delta,
                attempted_fix=last_reply[:240],
            )

            elapsed = time.monotonic() - start_mono
            decision = breaker.evaluate(
                iteration=iteration,
                elapsed_sec=elapsed,
                error_signature=verdict.error_signature,
            )
            if decision == "ROLLBACK_AND_RETRY":
                self._transition(FsmState.ROLLBACK, {"checkpoint_id": last_good_ckpt_id})
                rb = self.vfs.rollback(last_good_ckpt_id)
                rollbacks_performed += 1
                self.dag_store.reset_incomplete()
                if self._service is not None and hasattr(self._service, "publish_event"):
                    self._service.publish_event("VFS_ROLLBACK", rb)
                self._transition(FsmState.PLAN, {"reason": "post_rollback_replan"})
                continue

            if decision == "HALT_BUDGET":
                final_status = "HALTED_BUDGET"
                self._transition(FsmState.HALTED, {"reason": "budget_exhausted"})
                break

            self.dag_store.mark_status(active_task.task_id, "PENDING")

        return {
            "goal_id": contract.goal_id,
            "session_uuid": target_session,
            "status": final_status,
            "iterations": iteration,
            "rollbacks": rollbacks_performed,
            "last_good_checkpoint": last_good_ckpt_id,
            "transitions": list(self.transitions),
            "last_verdict": {
                "status": last_verdict.status if last_verdict else "NONE",
                "failure_delta": last_verdict.failure_delta if last_verdict else "",
                "error_signature": last_verdict.error_signature if last_verdict else "",
            },
            "delivery": delivery_manifest,
            "elapsed_sec": round(max(0.0, time.monotonic() - start_mono), 3),
        }
