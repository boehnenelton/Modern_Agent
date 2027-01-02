#!/usr/bin/env python3
# Domains: [global, python, automation, agent_harness]
"""
heartbeat_runner.py | Standalone CLI for Modern_Agent's native heartbeat watchdog, fail-closed killswitch, and autonomous /goal loop | V10110-PKG159 | 2026-12-20 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | 6b48ec4c-379b-4cc9-8f04-b23dc73ed0ca
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path
from typing import Optional, Sequence

SCRIPT_PATH = Path(__file__).resolve().parent
if str(SCRIPT_PATH) not in sys.path:
    sys.path.insert(0, str(SCRIPT_PATH))

from agent_core.service.lib_bejson_modern_agent_engine_service import ModernAgentEngineService  # noqa: E402
from agent_core.service.lib_bejson_modern_agent_heartbeat import (  # noqa: E402
    DEFAULT_HEARTBEAT_INTERVAL_SEC,
    DEFAULT_IDLE_TIMEOUT_SEC,
    DEFAULT_MAX_TURNS,
    ModernAgentHeartbeatRunner,
    read_heartbeat_state,
    read_killswitch_state,
    write_killswitch_state,
)

VERSION = "V10110-PKG159"
DEFAULT_STATE_FILE = SCRIPT_PATH / "data" / "heartbeat_state.105a.bejson"
DEFAULT_KILLSWITCH_FILE = SCRIPT_PATH / "data" / "heartbeat_killswitch.105a.bejson"


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    """Parse CLI arguments for the native Modern_Agent heartbeat runner."""
    parser = argparse.ArgumentParser(
        description="Modern_Agent Native Heartbeat Watchdog & Autonomous Goal Runner",
    )
    parser.add_argument("-v", "--version", action="version", version=f"heartbeat_runner.py {VERSION}")
    parser.add_argument("--goal", type=str, default="", help="Autonomous multi-turn goal to execute")
    parser.add_argument("--session", type=str, default="", help="Optional existing session UUID")
    parser.add_argument("--max-turns", type=int, default=DEFAULT_MAX_TURNS, help="Maximum turns for goal execution")
    parser.add_argument(
        "--interval",
        type=float,
        default=DEFAULT_HEARTBEAT_INTERVAL_SEC,
        help="Heartbeat pulse interval in seconds",
    )
    parser.add_argument(
        "--idle-timeout",
        type=float,
        default=DEFAULT_IDLE_TIMEOUT_SEC,
        help="Idle timeout in seconds for watchdog mode",
    )
    parser.add_argument("--status", action="store_true", help="Print current BEJSON 105a heartbeat + killswitch status")
    parser.add_argument("--halt", type=str, nargs="?", const="Operator CLI HALT", default=None, help="Arm killswitch")
    parser.add_argument("--resume", action="store_true", help="Disarm killswitch")
    parser.add_argument("--autonomous", action="store_true", help="Run full 8-state autonomous FSM with verification gate & VFS rollback")
    parser.add_argument("--check", action="append", default=[], help="Deterministic verification command (repeatable)")
    parser.add_argument("--criteria", action="append", default=[], help="GoalContract acceptance criterion (repeatable)")
    parser.add_argument("--workspace", type=str, default="", help="Workspace path for autonomous VFS checkpoints & checks")
    parser.add_argument("--stagnation-threshold", type=int, default=3, help="Identical failures before VFS rollback")
    parser.add_argument("--log-level", choices=("DEBUG", "INFO", "WARNING", "ERROR"), default="INFO", help="Structured stderr log level")
    parser.add_argument("--json", action="store_true", dest="json_output", help="Emit JSON output")
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Run the native Modern_Agent heartbeat CLI."""
    args = parse_args(argv)
    logging.basicConfig(
        level=getattr(logging, args.log_level, logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        stream=sys.stderr,
    )

    if args.halt is not None:
        ks = write_killswitch_state(DEFAULT_KILLSWITCH_FILE, armed=True, reason=args.halt, updated_by="cli")
        print(json.dumps(ks, indent=2) if args.json_output else f"Killswitch ARMED (HALT): {ks['reason']}")
        return 0

    if args.resume:
        ks = write_killswitch_state(
            DEFAULT_KILLSWITCH_FILE,
            armed=False,
            reason="Disarmed via CLI",
            updated_by="cli",
        )
        print(json.dumps(ks, indent=2) if args.json_output else f"Killswitch DISARMED (RUN): {ks['reason']}")
        return 0

    if args.autonomous and not args.goal.strip():
        print("Error: --autonomous requires a non-empty --goal", file=sys.stderr)
        return 2

    if args.status or not args.goal.strip():
        payload = {
            "version": VERSION,
            "state_file": str(DEFAULT_STATE_FILE),
            "heartbeat": read_heartbeat_state(DEFAULT_STATE_FILE),
            "killswitch": read_killswitch_state(DEFAULT_KILLSWITCH_FILE),
        }
        if args.json_output:
            print(json.dumps(payload, indent=2))
        else:
            hb = payload["heartbeat"]
            ks = payload["killswitch"]
            print(f"Modern_Agent Heartbeat ({VERSION})")
            print(f"  Status:     {hb.get('status', 'IDLE')} (turns={hb.get('turn_count', 0)}, beats={hb.get('beat_count', 0)})")
            print(f"  Killswitch: {ks.get('mode', 'RUN')} (armed={ks.get('armed', False)}) - {ks.get('reason', '')}")
            if hb.get("goal_text"):
                print(f"  Goal:       {hb.get('goal_text')}")
            if hb.get("next_step"):
                print(f"  Next Step:  {hb.get('next_step')}")
        return 0

    with ModernAgentEngineService(version_tag=VERSION) as service:
        runner = ModernAgentHeartbeatRunner(
            service,
            state_file=DEFAULT_STATE_FILE,
            killswitch_file=DEFAULT_KILLSWITCH_FILE,
            interval_sec=args.interval,
            idle_timeout_sec=args.idle_timeout,
            max_turns=args.max_turns,
        )
        runner.start_watchdog()
        try:
            if args.autonomous:
                result = service.run_autonomous_goal(
                    args.goal.strip(),
                    session_uuid=args.session.strip() or None,
                    acceptance_criteria=list(args.criteria or []),
                    check_commands=list(args.check or []),
                    workspace_root=Path(args.workspace) if args.workspace.strip() else None,
                    max_iterations=args.max_turns,
                    stagnation_threshold=args.stagnation_threshold,
                )
            else:
                result = runner.run_goal(
                    args.goal.strip(),
                    session_uuid=args.session.strip() or None,
                    max_turns=args.max_turns,
                )
        finally:
            runner.stop_watchdog(reason="Goal run finished")

    if args.json_output:
        print(json.dumps(result, indent=2))
    else:
        print(f"Goal Status: {result['status']} (turns={result['turns']}, beats={result['beats']}, elapsed={result['elapsed_sec']}s)")
        if result.get("last_reply"):
            print(result["last_reply"])
    return 0 if result["status"] == "COMPLETE" else 1


if __name__ == "__main__":
    raise SystemExit(main())
