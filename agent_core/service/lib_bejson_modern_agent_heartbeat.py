# Domains: [global, python, agent_harness, automation]
"""
lib_bejson_modern_agent_heartbeat.py | Native Modern_Agent heartbeat watchdog, fail-closed killswitch, and autonomous multi-turn goal runner backed by ModernAgentEngineService and BEJSON 105a persistence | 10110 | 2026-12-20 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e6f7a737-3535-4998-8b0e-4938de5d4baf
"""
from __future__ import annotations

import logging
import re
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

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
HEARTBEAT_SCHEMA_VERSION = "1.0.0"
LOGGER = logging.getLogger("modern_agent.heartbeat")

DEFAULT_HEARTBEAT_INTERVAL_SEC: float = 2.0
DEFAULT_IDLE_TIMEOUT_SEC: float = 600.0
DEFAULT_MAX_TURNS: int = 20
DEFAULT_MAX_CONSECUTIVE_ERRORS: int = 5
DEFAULT_RETRY_BACKOFF_SEC: float = 2.0

HEARTBEAT_STATE_FIELDS: List[Tuple[str, str]] = [
    ("session_uuid", "string"),
    ("goal_text", "string"),
    ("status", "string"),
    ("turn_count", "integer"),
    ("beat_count", "integer"),
    ("consecutive_errors", "integer"),
    ("idle_seconds", "integer"),
    ("next_step", "string"),
    ("last_outcome", "string"),
    ("started_at", "string"),
    ("updated_at", "string"),
]

KILLSWITCH_FIELDS: List[Tuple[str, str]] = [
    ("armed", "boolean"),
    ("mode", "string"),
    ("reason", "string"),
    ("updated_by", "string"),
    ("updated_at", "string"),
]

MODERN_AGENT_GOAL_PROMPT_SUFFIX: str = (
    "You are operating inside Modern_Agent's autonomous multi-turn heartbeat loop with full "
    "access to your registered tools and workspace. Execute the goal methodically across as many "
    "turns as needed without repeating completed work.\n\n"
    "At the very end of EVERY response, emit exactly one status tag on its own line:\n"
    "- If more work remains:\n"
    "  [GOAL_STATUS: CONTINUE | NEXT: <concrete next step for the next turn>]\n"
    "- If the goal is completely verified and finished:\n"
    "  [GOAL_STATUS: COMPLETE]\n"
    "- Only if genuinely blocked on missing user input, approval, or external credentials:\n"
    "  [GOAL_STATUS: BLOCKED | REASON: <concise reason>]"
)

_GOAL_STATUS_RE = re.compile(
    r"\[GOAL_STATUS:\s*(CONTINUE|COMPLETE|BLOCKED)(?:\s*\|\s*(?:NEXT|REASON):\s*(.+?))?\s*\]",
    re.IGNORECASE,
)


def parse_goal_status(reply_text: str) -> Tuple[str, str]:
    """Extract the final [GOAL_STATUS: ...] marker from an agent turn reply."""
    matches = list(_GOAL_STATUS_RE.finditer(reply_text or ""))
    if not matches:
        return ("CONTINUE", "Continue executing the remaining steps toward the goal.")
    last = matches[-1]
    return (last.group(1).upper(), (last.group(2) or "").strip())


def _build_105a_doc(
    record_type: str,
    fields: List[Tuple[str, str]],
    record: Dict[str, Any],
) -> Dict[str, Any]:
    """Construct and validate a strict BEJSON 105a single-record document."""
    doc = core_create_105a(
        record_type,
        [],
        Owner_Module="lib_bejson_modern_agent_heartbeat",
        Heartbeat_Schema_Version=HEARTBEAT_SCHEMA_VERSION,
    )
    for name, ftype in fields:
        core_define_field(doc, name, ftype)
    core_add_record_105(doc, [record[name] for name, _ in fields])
    core_validate(doc)
    return doc


def persist_heartbeat_state(
    state_file: Path | str,
    *,
    session_uuid: str,
    goal_text: str,
    status: str,
    turn_count: int,
    beat_count: int,
    consecutive_errors: int,
    idle_seconds: int,
    next_step: str,
    last_outcome: str,
    started_at: str,
) -> Dict[str, Any]:
    """Atomically write ModernAgentHeartbeatState to a BEJSON 105a file under ResilientPIDLock."""
    target = Path(state_file)
    target.parent.mkdir(parents=True, exist_ok=True)
    record: Dict[str, Any] = {
        "session_uuid": str(session_uuid or ""),
        "goal_text": str(goal_text or ""),
        "status": str(status or "IDLE"),
        "turn_count": int(turn_count),
        "beat_count": int(beat_count),
        "consecutive_errors": int(consecutive_errors),
        "idle_seconds": int(idle_seconds),
        "next_step": str(next_step or ""),
        "last_outcome": str(last_outcome or ""),
        "started_at": str(started_at or utc_now_iso()),
        "updated_at": utc_now_iso(),
    }
    doc = _build_105a_doc("ModernAgentHeartbeatState", HEARTBEAT_STATE_FIELDS, record)
    with ResilientPIDLock(target):
        write_document_atomically(target, doc)
    return record


def read_heartbeat_state(state_file: Path | str) -> Dict[str, Any]:
    """Read the latest ModernAgentHeartbeatState BEJSON 105a record, or {} if absent/unreadable."""
    target = Path(state_file)
    if not target.exists():
        return {}
    try:
        doc = core_load_file(target)
        values = doc.get("Values") or []
        if not values:
            return {}
        fmap = core_get_field_map(doc)
        row = values[-1]
        return {
            name: row[idx] if idx < len(row) else ""
            for name, idx in fmap.items()
            if name != "record_uuid"
        }
    except Exception as exc:  # noqa: BLE001
        LOGGER.warning("Failed to read heartbeat state %s: %s", target, exc)
        return {}


def write_killswitch_state(
    killswitch_file: Path | str,
    *,
    armed: bool,
    reason: str = "",
    updated_by: str = "operator",
) -> Dict[str, Any]:
    """Atomically write the separate fail-closed ModernAgentKillswitch BEJSON 105a file."""
    target = Path(killswitch_file)
    target.parent.mkdir(parents=True, exist_ok=True)
    record: Dict[str, Any] = {
        "armed": bool(armed),
        "mode": "HALT" if armed else "RUN",
        "reason": str(reason or ("Halted by operator" if armed else "Running normally")),
        "updated_by": str(updated_by or "operator"),
        "updated_at": utc_now_iso(),
    }
    doc = _build_105a_doc("ModernAgentKillswitch", KILLSWITCH_FIELDS, record)
    with ResilientPIDLock(target):
        write_document_atomically(target, doc)
    return record


def read_killswitch_state(killswitch_file: Path | str) -> Dict[str, Any]:
    """Read ModernAgentKillswitch state with fail-closed semantics on corrupt files.

    If the file does not exist yet, returns an unarmed RUN state.
    If the file exists but cannot be parsed or validated, fails closed to armed=True (HALT).
    """
    target = Path(killswitch_file)
    if not target.exists():
        return {
            "armed": False,
            "mode": "RUN",
            "reason": "Default unarmed state",
            "updated_by": "system",
            "updated_at": "",
        }
    try:
        doc = core_load_file(target)
        core_validate(doc)
        values = doc.get("Values") or []
        if not values:
            raise ValueError("killswitch document has no records")
        fmap = core_get_field_map(doc)
        row = values[-1]
        armed = bool(row[fmap["armed"]])
        mode = str(row[fmap["mode"]]).upper()
        if mode == "HALT":
            armed = True
        return {
            "armed": armed,
            "mode": "HALT" if armed else "RUN",
            "reason": str(row[fmap["reason"]]),
            "updated_by": str(row[fmap["updated_by"]]),
            "updated_at": str(row[fmap["updated_at"]]),
        }
    except Exception as exc:  # noqa: BLE001
        LOGGER.error("Fail-closed killswitch triggered due to unreadable file %s: %s", target, exc)
        return {
            "armed": True,
            "mode": "HALT",
            "reason": f"FAIL-CLOSED: corrupt killswitch file ({type(exc).__name__})",
            "updated_by": "fail_closed_guard",
            "updated_at": utc_now_iso(),
        }


class ModernAgentHeartbeatRunner:
    """Native heartbeat watchdog, fail-closed killswitch, and autonomous goal runner for Modern_Agent.

    Unlike generic chat-only heartbeat wrappers, every turn runs directly through
    ModernAgentEngineService.run_turn() so tool execution, safety confirmations,
    MFDB 105 persistence, and SSE event broadcasts remain fully intact.
    """

    def __init__(
        self,
        service: Any,
        *,
        data_dir: Optional[Path] = None,
        state_file: Optional[Path] = None,
        killswitch_file: Optional[Path] = None,
        interval_sec: float = DEFAULT_HEARTBEAT_INTERVAL_SEC,
        idle_timeout_sec: float = DEFAULT_IDLE_TIMEOUT_SEC,
        max_turns: int = DEFAULT_MAX_TURNS,
        max_consecutive_errors: int = DEFAULT_MAX_CONSECUTIVE_ERRORS,
        retry_backoff_sec: float = DEFAULT_RETRY_BACKOFF_SEC,
        disk_persist_every_n_beats: int = 10,
    ) -> None:
        self._service = service
        base_data_dir = (
            Path(data_dir).resolve()
            if data_dir is not None
            else Path(__file__).resolve().parents[2] / "data"
        )
        self.state_file = Path(state_file) if state_file is not None else base_data_dir / "heartbeat_state.105a.bejson"
        self.killswitch_file = (
            Path(killswitch_file)
            if killswitch_file is not None
            else base_data_dir / "heartbeat_killswitch.105a.bejson"
        )
        self.interval_sec = max(0.05, float(interval_sec))
        self.idle_timeout_sec = max(0.1, float(idle_timeout_sec))
        self.max_turns = max(1, int(max_turns))
        self.max_consecutive_errors = max(1, int(max_consecutive_errors))
        self.retry_backoff_sec = max(0.0, float(retry_backoff_sec))
        self.disk_persist_every_n_beats = max(1, int(disk_persist_every_n_beats))

        self._lock = threading.Lock()
        self._last_activity_mono: float = time.monotonic()
        self._started_at: str = utc_now_iso()
        self._beat_count: int = 0
        self._turn_count: int = 0
        self._consecutive_errors: int = 0
        self._status: str = "IDLE"
        self._goal_text: str = ""
        self._session_uuid: str = ""
        self._next_step: str = "Ready"
        self._last_outcome: str = ""
        self._goal_running: bool = False

        self._watchdog_stop = threading.Event()
        self._idle_timed_out = threading.Event()
        self._watchdog_thread: Optional[threading.Thread] = None

        self._goal_stop = threading.Event()
        self._goal_thread: Optional[threading.Thread] = None

    def touch_activity(self) -> None:
        """Reset the idle-timeout clock."""
        with self._lock:
            self._last_activity_mono = time.monotonic()

    def idle_seconds(self) -> float:
        """Return elapsed seconds since the last recorded activity."""
        with self._lock:
            return max(0.0, time.monotonic() - self._last_activity_mono)

    def is_halted(self) -> bool:
        """Return True if the separate BEJSON 105a killswitch is armed or unreadable (fail-closed)."""
        return bool(read_killswitch_state(self.killswitch_file).get("armed", True))

    def arm_killswitch(self, reason: str = "Operator HALT", updated_by: str = "operator") -> Dict[str, Any]:
        """Arm the fail-closed killswitch and signal any active goal loop to stop."""
        state = write_killswitch_state(self.killswitch_file, armed=True, reason=reason, updated_by=updated_by)
        self._goal_stop.set()
        self._publish("HEARTBEAT_KILLSWITCH_ARMED", state)
        return state

    def disarm_killswitch(self, reason: str = "Resumed by operator", updated_by: str = "operator") -> Dict[str, Any]:
        """Disarm the killswitch so new heartbeat cycles and goals may run."""
        state = write_killswitch_state(self.killswitch_file, armed=False, reason=reason, updated_by=updated_by)
        self._publish("HEARTBEAT_KILLSWITCH_DISARMED", state)
        return state

    def read_killswitch(self) -> Dict[str, Any]:
        """Return the current killswitch status dictionary."""
        return read_killswitch_state(self.killswitch_file)

    def read_state(self) -> Dict[str, Any]:
        """Return the latest persisted heartbeat state merged with live runner snapshot."""
        persisted = read_heartbeat_state(self.state_file)
        with self._lock:
            live = {
                "session_uuid": self._session_uuid,
                "goal_text": self._goal_text,
                "status": self._status,
                "turn_count": self._turn_count,
                "beat_count": self._beat_count,
                "consecutive_errors": self._consecutive_errors,
                "idle_seconds": int(max(0.0, time.monotonic() - self._last_activity_mono)),
                "next_step": self._next_step,
                "last_outcome": self._last_outcome,
                "started_at": self._started_at,
                "watchdog_running": self._watchdog_thread is not None and self._watchdog_thread.is_alive(),
                "goal_running": self._goal_running,
            }
        merged = dict(persisted)
        merged.update(live)
        merged["killswitch"] = self.read_killswitch()
        return merged

    def _publish(self, event_type: str, payload: Optional[Dict[str, Any]] = None) -> None:
        if self._service is not None and hasattr(self._service, "publish_event"):
            try:
                self._service.publish_event(event_type, payload or {})
            except Exception as exc:  # noqa: BLE001
                LOGGER.warning("Heartbeat event publish failed (%s): %s", event_type, exc)

    def _flush_state(self) -> Dict[str, Any]:
        with self._lock:
            snap = {
                "session_uuid": self._session_uuid,
                "goal_text": self._goal_text,
                "status": self._status,
                "turn_count": self._turn_count,
                "beat_count": self._beat_count,
                "consecutive_errors": self._consecutive_errors,
                "idle_seconds": int(max(0.0, time.monotonic() - self._last_activity_mono)),
                "next_step": self._next_step,
                "last_outcome": self._last_outcome,
                "started_at": self._started_at,
            }
        return persist_heartbeat_state(self.state_file, **snap)

    def start_watchdog(
        self,
        on_beat: Optional[Callable[[Dict[str, Any]], None]] = None,
    ) -> threading.Event:
        """Start the background heartbeat watchdog thread and return the idle-timeout event."""
        with self._lock:
            if self._watchdog_thread is not None and self._watchdog_thread.is_alive():
                return self._idle_timed_out
            self._watchdog_stop.clear()
            self._idle_timed_out.clear()
            self._started_at = utc_now_iso()
            self._last_activity_mono = time.monotonic()
            if not self._goal_running:
                self._status = "ACTIVE"

        def _pulse() -> None:
            while not self._watchdog_stop.is_set():
                halted = self.is_halted()
                with self._lock:
                    self._beat_count += 1
                    idle_sec = max(0.0, time.monotonic() - self._last_activity_mono)
                    if halted:
                        self._status = "HALTED"
                        self._next_step = "Killswitch armed"
                    elif not self._goal_running and idle_sec >= self.idle_timeout_sec:
                        self._status = "IDLE_TIMEOUT"
                        self._next_step = f"Timed out after {int(self.idle_timeout_sec)}s idle"
                    elif not self._goal_running:
                        self._status = "ACTIVE"
                        self._next_step = f"Idle {int(idle_sec)}s / {int(self.idle_timeout_sec)}s"
                with self._lock:
                    cur_beat = self._beat_count
                    cur_status = self._status
                    should_flush = (
                        cur_beat == 1
                        or cur_status != "ACTIVE"
                        or (cur_beat % self.disk_persist_every_n_beats == 0)
                    )
                    rec = {
                        "session_uuid": self._session_uuid,
                        "goal_text": self._goal_text,
                        "status": cur_status,
                        "turn_count": self._turn_count,
                        "beat_count": cur_beat,
                        "consecutive_errors": self._consecutive_errors,
                        "idle_seconds": int(max(0.0, time.monotonic() - self._last_activity_mono)),
                        "next_step": self._next_step,
                        "last_outcome": self._last_outcome,
                        "started_at": self._started_at,
                    }
                if should_flush:
                    rec = self._flush_state()
                self._publish("HEARTBEAT_TICK", rec)
                if on_beat is not None:
                    try:
                        on_beat(rec)
                    except Exception as exc:  # noqa: BLE001
                        LOGGER.warning("on_beat callback raised: %s", exc)
                if halted:
                    self._publish("HEARTBEAT_HALTED", rec)
                    self._goal_stop.set()
                elif rec["status"] == "IDLE_TIMEOUT":
                    self._idle_timed_out.set()
                    self._publish("HEARTBEAT_IDLE_TIMEOUT", rec)
                    break
                self._watchdog_stop.wait(timeout=self.interval_sec)

        self._watchdog_thread = threading.Thread(
            target=_pulse,
            name="modern-agent-heartbeat-watchdog",
            daemon=True,
        )
        self._watchdog_thread.start()
        return self._idle_timed_out

    def stop_watchdog(self, reason: str = "Stopped") -> None:
        """Stop the background heartbeat watchdog and persist final state."""
        self._watchdog_stop.set()
        thread = self._watchdog_thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=max(2.0, self.interval_sec + 1.0))
        self._watchdog_thread = None
        with self._lock:
            if self._status in ("ACTIVE", "IDLE"):
                self._status = "STOPPED"
                self._next_step = reason
        self._flush_state()

    def stop_goal(self) -> None:
        """Request graceful termination of any currently executing goal loop."""
        self._goal_stop.set()
        thread = self._goal_thread
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=5.0)

    def stop(self) -> None:
        """Stop both any active goal loop and the background watchdog thread."""
        self.stop_goal()
        self.stop_watchdog(reason="Service shutdown")

    def run_goal(
        self,
        goal: str,
        *,
        session_uuid: Optional[str] = None,
        max_turns: Optional[int] = None,
        turn_timeout_sec: float = 120.0,
        on_turn: Optional[Callable[[int, str, str, Dict[str, Any]], None]] = None,
        on_error: Optional[Callable[[int, int, Exception], None]] = None,
    ) -> Dict[str, Any]:
        """Execute an autonomous multi-turn goal through ModernAgentEngineService.run_turn().

        Preserves full tool execution, confirmation gates, MFDB 105 persistence,
        and fail-closed killswitch checks before every turn.
        """
        cleaned_goal = (goal or "").strip()
        if not cleaned_goal:
            raise ValueError("goal must be non-empty")

        eff_max_turns = max(1, int(max_turns if max_turns is not None else self.max_turns))
        target_session = (session_uuid or "").strip()
        if not target_session:
            created = self._service.create_session()
            target_session = str(created["session_uuid"])

        self._goal_stop.clear()
        start_mono = time.monotonic()
        history: List[Dict[str, Any]] = []
        last_reply = ""

        with self._lock:
            self._goal_running = True
            self._session_uuid = target_session
            self._goal_text = cleaned_goal
            self._status = "RUNNING"
            self._turn_count = 0
            self._consecutive_errors = 0
            self._started_at = utc_now_iso()
            self._next_step = "Analyze the goal and execute Step 1."
            self._last_outcome = ""
            self._last_activity_mono = time.monotonic()

        self._flush_state()
        self._publish(
            "GOAL_STARTED",
            {"session_uuid": target_session, "goal": cleaned_goal, "max_turns": eff_max_turns},
        )

        try:
            while True:
                if self.is_halted():
                    halt_reason = str(self.read_killswitch().get("reason", "Killswitch armed"))
                    with self._lock:
                        self._status = "HALTED"
                        self._next_step = halt_reason
                        turns_done = self._turn_count
                    self._publish("GOAL_HALTED", {"session_uuid": target_session, "turns": turns_done})
                    break

                if self._goal_stop.is_set():
                    with self._lock:
                        self._status = "STOPPED"
                        self._next_step = "Stopped by operator"
                    break

                with self._lock:
                    if self._turn_count >= eff_max_turns:
                        self._status = "MAX_TURNS_REACHED"
                        self._next_step = f"Reached max_turns={eff_max_turns}"
                        break
                    self._turn_count += 1
                    if not (self._watchdog_thread is not None and self._watchdog_thread.is_alive()):
                        self._beat_count += 1
                    turn_idx = self._turn_count
                    current_next = self._next_step
                    self._last_activity_mono = time.monotonic()

                if turn_idx == 1:
                    turn_prompt = (
                        f"GOAL:\n{cleaned_goal}\n\n"
                        f"{MODERN_AGENT_GOAL_PROMPT_SUFFIX}\n\n"
                        "Begin executing Step 1 now."
                    )
                else:
                    turn_prompt = (
                        f"[Modern_Agent Heartbeat | Turn {turn_idx}/{eff_max_turns}]\n"
                        f"Goal: {cleaned_goal}\n"
                        f"Planned next step: {current_next}\n"
                        "Do not repeat completed steps. Advance directly using your tools if needed, "
                        "then end with your [GOAL_STATUS: ...] tag."
                    )

                self._flush_state()
                try:
                    outcome = self._service.run_turn(
                        target_session,
                        turn_prompt,
                        timeout_sec=turn_timeout_sec,
                    )
                except Exception as exc:  # noqa: BLE001
                    LOGGER.warning("goal turn %d failed for session %s: %s", turn_idx, target_session, exc, exc_info=True)
                    with self._lock:
                        self._consecutive_errors += 1
                        err_count = self._consecutive_errors
                        self._last_outcome = f"ERROR:{type(exc).__name__}"
                        self._next_step = f"Retry after error ({err_count}/{self.max_consecutive_errors})"
                    self._flush_state()
                    self._publish(
                        "GOAL_ERROR",
                        {
                            "session_uuid": target_session,
                            "turn": turn_idx,
                            "consecutive_errors": err_count,
                            "error": str(exc),
                        },
                    )
                    if on_error is not None:
                        on_error(turn_idx, err_count, exc)
                    if err_count >= self.max_consecutive_errors:
                        with self._lock:
                            self._status = "ERROR"
                            self._next_step = f"Aborted after {err_count} consecutive errors"
                        break
                    if self.retry_backoff_sec > 0.0:
                        self._goal_stop.wait(timeout=self.retry_backoff_sec)
                    continue

                reply_text = str(outcome.get("final_text", "") or "")
                outcome_enum = str(outcome.get("outcome_enum", "") or "")
                error_code = int(outcome.get("error_code", 0) or 0)
                last_reply = reply_text
                status_tag, detail = parse_goal_status(reply_text)

                with self._lock:
                    self._consecutive_errors = 0
                    self._last_outcome = outcome_enum or ("OK" if error_code == 0 else f"ERR_{error_code}")
                    self._last_activity_mono = time.monotonic()

                turn_record = {
                    "turn": turn_idx,
                    "status_tag": status_tag,
                    "detail": detail,
                    "outcome_enum": outcome_enum,
                    "error_code": error_code,
                    "reply": reply_text,
                }
                history.append(turn_record)
                self._publish("GOAL_TURN", {"session_uuid": target_session, **turn_record})
                if on_turn is not None:
                    on_turn(turn_idx, status_tag, detail, outcome)

                if status_tag == "COMPLETE":
                    with self._lock:
                        self._status = "COMPLETE"
                        self._next_step = detail or "Goal complete"
                    self._publish("GOAL_COMPLETED", {"session_uuid": target_session, "turns": turn_idx})
                    break
                if status_tag == "BLOCKED":
                    with self._lock:
                        self._status = "BLOCKED"
                        self._next_step = detail or "Blocked awaiting input"
                    self._publish(
                        "GOAL_BLOCKED",
                        {"session_uuid": target_session, "turns": turn_idx, "reason": detail},
                    )
                    break

                with self._lock:
                    self._next_step = detail or "Continue executing remaining steps."
        finally:
            with self._lock:
                self._goal_running = False
            self._flush_state()

        elapsed_sec = round(max(0.0, time.monotonic() - start_mono), 3)
        with self._lock:
            return {
                "session_uuid": target_session,
                "goal": cleaned_goal,
                "status": self._status,
                "turns": self._turn_count,
                "beats": self._beat_count,
                "consecutive_errors": self._consecutive_errors,
                "next_step": self._next_step,
                "last_outcome": self._last_outcome,
                "last_reply": last_reply,
                "elapsed_sec": elapsed_sec,
                "state_file": str(self.state_file),
                "history": history,
            }

    def start_goal_async(
        self,
        goal: str,
        *,
        session_uuid: Optional[str] = None,
        max_turns: Optional[int] = None,
        turn_timeout_sec: float = 120.0,
    ) -> Dict[str, Any]:
        """Launch run_goal() on a supervised background thread and return immediately."""
        with self._lock:
            if self._goal_running:
                raise RuntimeError("A goal loop is already running.")
            self._goal_running = True
        try:
            target_session = (session_uuid or "").strip()
            if not target_session:
                target_session = str(self._service.create_session()["session_uuid"])

            def _worker() -> None:
                try:
                    self.run_goal(
                        goal,
                        session_uuid=target_session,
                        max_turns=max_turns,
                        turn_timeout_sec=turn_timeout_sec,
                    )
                except Exception as exc:  # noqa: BLE001
                    LOGGER.exception("Background goal runner failed: %s", exc)
                    with self._lock:
                        self._goal_running = False

            worker_thread = threading.Thread(
                target=_worker,
                name="modern-agent-goal-runner",
                daemon=True,
            )
            with self._lock:
                self._goal_thread = worker_thread
            worker_thread.start()
        except BaseException:
            with self._lock:
                self._goal_running = False
            raise
        return {
            "session_uuid": target_session,
            "goal": goal.strip(),
            "status": "STARTED",
            "state_file": str(self.state_file),
        }
