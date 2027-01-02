#!/usr/bin/env python3
# Domains: [global, python, cli, agent_harness]
"""
Name:            advanced_launcher.py
Family:          Modern_Agent_Design
Description:     Advanced interactive 57-column TUI launcher and multi-mode process
                 orchestrator modeled on Elton Boehnen's BEJSON Positional Telemetry
                 Discipline (#DE2626 BECSS branding, atomic BEJSON 105a config &
                 worker registry via libraries_105 Core ResilientPIDLock + O(1)
                 field_map cache, background heartbeat PID reconciliation, and
                 foreground/background launch modes including Flask Web Wrapper).
Version:         10110-PKG143
Release_Version: 320
Date:            2026-12-20
Author:          Elton Boehnen
RELATIONAL_ID:   5e8d1a4c-7b2f-4e93-9c12-6a4b8f0d3e21
"""
from __future__ import annotations

import argparse
import logging
from logging.handlers import RotatingFileHandler
import os
import re
import signal
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional, Sequence

if sys.version_info < (3, 10):
    sys.stderr.write("ERROR: Python 3.10+ is required.\n")
    sys.exit(20)

PROJECT_VERSION = 10110
PACKAGE_VERSION = 143
VERSION = f"V{PROJECT_VERSION}-PKG{PACKAGE_VERSION}"
AUTHOR = "Elton Boehnen"
RELATIONAL_ID = "f0bd3290-1813-4b0d-8200-edf845bdeeeb"

# --- Self-locating path resolution -----------------------------------------
SCRIPT_PATH = Path(__file__).resolve().parent
RUN_AGENT_SCRIPT = SCRIPT_PATH / "run_agent.py"
FLASK_WRAPPER_SCRIPT = SCRIPT_PATH / "flask_wrapper.py"
HEARTBEAT_RUNNER_SCRIPT = SCRIPT_PATH / "heartbeat_runner.py"
LIB_DIR = SCRIPT_PATH / "lib"
AI_CORE_DIR = LIB_DIR / "AI_Core"
CORE_DIR = LIB_DIR / "Core"
CONFIG_PATH = SCRIPT_PATH / "config" / "launcher_config.105a.bejson"
DATA_DIR = SCRIPT_PATH / "data"
LOG_DIR = SCRIPT_PATH / "logs"
REGISTRY_DIR = DATA_DIR / "registry"
REGISTRY_PATH = REGISTRY_DIR / "launcher_registry.105a.bejson"
LEGACY_REGISTRY_PATH = DATA_DIR / "launcher_registry.105a.bejson"

DATA_DIR.mkdir(parents=True, exist_ok=True)
LOG_DIR.mkdir(parents=True, exist_ok=True)
REGISTRY_DIR.mkdir(parents=True, exist_ok=True)

LAUNCHER_LOG_MAX_BYTES = 1_048_576
SLOT_LOG_MAX_BYTES = 5 * 1024 * 1024
LOGGER = logging.getLogger("modern_agent.launcher")
if not LOGGER.handlers:
    _lh = RotatingFileHandler(LOG_DIR / "launcher.log", maxBytes=LAUNCHER_LOG_MAX_BYTES, backupCount=2, encoding="utf-8")
    _lh.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    LOGGER.addHandler(_lh)
    LOGGER.setLevel(logging.INFO)
    LOGGER.propagate = False

def rotate_slot_log_if_needed(log_file: Path, max_bytes: int = SLOT_LOG_MAX_BYTES) -> bool:
    """Rotate a background worker slot log to .1 when it exceeds max_bytes."""
    try:
        if log_file.is_file() and log_file.stat().st_size >= max_bytes:
            backup = log_file.with_suffix(log_file.suffix + ".1")
            log_file.replace(backup)
            LOGGER.info("Rotated oversized slot log %s -> %s", log_file.name, backup.name)
            return True
    except OSError as exc:
        LOGGER.warning("Slot log rotation failed for %s: %s", log_file, exc)
    return False

for _p in (SCRIPT_PATH, AI_CORE_DIR, CORE_DIR):
    if _p.is_dir() and str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from lib_bejson_AI_Core_core_bridge import (  # noqa: E402
    core_add_record,
    core_field_map,
    core_load,
    core_lock,
    core_new_document,
    core_save,
)
from lib_bejson_AI_Core_env_vault import AIEnvVault  # noqa: E402
from lib_bejson_AI_Core_jit_key_handler import JITKeyHandler  # noqa: E402

# --- Style & Palette (#DE2626 BECSS Terminal Accent) -----------------------
_USE_COLOR = sys.stdout.isatty() and not os.environ.get("NO_COLOR")
RED = "\033[38;2;222;38;38m" if _USE_COLOR else ""
WHITE = "\033[97m" if _USE_COLOR else ""
DIM = "\033[2m" if _USE_COLOR else ""
GREEN = "\033[38;2;90;200;120m" if _USE_COLOR else ""
YELLOW = "\033[38;2;230;190;60m" if _USE_COLOR else ""
RESET = "\033[0m" if _USE_COLOR else ""

DIV_MAIN = "=" * 57
DIV_SUB = "-" * 57

LAUNCHER_CONFIG_FIELDS = [
    ("default_mode", "string"),
    ("flask_host", "string"),
    ("flask_port", "integer"),
    ("hud_format", "string"),
    ("heartbeat_interval_sec", "number"),
]

DEFAULT_LAUNCHER_CONFIG: Dict[str, Any] = {
    "default_mode": "auto",
    "flask_host": "127.0.0.1",
    "flask_port": 5050,
    "hud_format": "text",
    "heartbeat_interval_sec": 2.0,
}

# Runtime process table: slot_id ("1".."9") -> worker metadata dict
_workers: Dict[str, Dict[str, Any]] = {}
_lock = threading.Lock()
_registry_save_lock = threading.Lock()
_print_lock = threading.Lock()

_launcher_beats = 0
_launcher_interval = 2.0
_launcher_stop = threading.Event()
_key_handler = JITKeyHandler(vault=AIEnvVault())


# --- Console Helpers -------------------------------------------------------

_ANSI_AND_CTRL_RE = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\)|[78])|[\x00-\x1f\x7f]")


def sanitize_terminal_text(text: str) -> str:
    """Strip ANSI/OSC escape sequences and C0 control chars before terminal rendering."""
    return _ANSI_AND_CTRL_RE.sub("", str(text or ""))


def clear_screen() -> None:
    """Clear terminal unless TUI_NO_CLEAR=1 or stdout is non-interactive."""
    if os.environ.get("TUI_NO_CLEAR") == "1" or not sys.stdout.isatty():
        return
    sys.stdout.write("\033[2J\033[H")
    sys.stdout.flush()


def typewrite(text: str, color: str = WHITE, delay: float = 0.004, end: str = "\n") -> None:
    """Print banner text with subtle typewriter effect on interactive TTYs."""
    with _print_lock:
        sys.stdout.write(color)
        for ch in text:
            sys.stdout.write(ch)
            sys.stdout.flush()
            if sys.stdout.isatty():
                time.sleep(delay)
        sys.stdout.write(RESET + end)
        sys.stdout.flush()


def line(text: str = "", color: str = WHITE) -> None:
    """Thread-safe colored single-line write."""
    with _print_lock:
        sys.stdout.write(f"{color}{text}{RESET}\n")
        sys.stdout.flush()


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except (OSError, ProcessLookupError):
        return False


def _count_vault_keys() -> str:
    try:
        pairs = _key_handler.resolve_keys(provider="geminiinteractions")
        return f"{len(pairs)}KEY"
    except Exception as exc:
        LOGGER.warning("Vault key count probe failed: %s", exc)
        return "0KEY"


def _count_active_engines() -> str:
    try:
        from agent_core.primitives.lib_bejson_modern_agent_config import ModularConfig

        cfg = ModularConfig.from_file()
        active = sum(
            1
            for sub in cfg.subsystems.values()
            if sub.enabled
            for comp in sub.components.values()
            if comp.enabled
        )
        return f"{active}ENG"
    except Exception as exc:
        LOGGER.warning("Active engine count probe failed: %s", exc)
        return "--ENG"


# --- Atomic BEJSON 105a Config & Registry Persistence ----------------------
def save_launcher_config(cfg: Dict[str, Any]) -> None:
    """Persist launcher defaults atomically to config/launcher_config.105a.bejson."""
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    doc = core_new_document(
        "105a",
        "ModernAgentLauncherConfig",
        LAUNCHER_CONFIG_FIELDS,
        Tool_Name="modern-agent-advanced-launcher",
        Tool_Version=VERSION,
    )
    core_add_record(
        doc,
        {
            "default_mode": str(cfg.get("default_mode", DEFAULT_LAUNCHER_CONFIG["default_mode"])),
            "flask_host": str(cfg.get("flask_host", DEFAULT_LAUNCHER_CONFIG["flask_host"])),
            "flask_port": max(1024, min(65535, int(cfg.get("flask_port", DEFAULT_LAUNCHER_CONFIG["flask_port"])))),
            "hud_format": str(cfg.get("hud_format", DEFAULT_LAUNCHER_CONFIG["hud_format"])),
            "heartbeat_interval_sec": max(0.5, float(cfg.get("heartbeat_interval_sec", 2.0))),
        },
    )
    with core_lock(CONFIG_PATH):
        core_save(CONFIG_PATH, doc)


def load_launcher_config() -> Dict[str, Any]:
    """Load launcher config from BEJSON 105a, bootstrapping defaults on first run."""
    if not CONFIG_PATH.is_file():
        cfg = dict(DEFAULT_LAUNCHER_CONFIG)
        save_launcher_config(cfg)
        return cfg
    try:
        with core_lock(CONFIG_PATH):
            doc = core_load(CONFIG_PATH)
        fmap = core_field_map(doc)
        cfg = dict(DEFAULT_LAUNCHER_CONFIG)
        values = doc.get("Values") or []
        if values:
            row = values[-1]
            for key in DEFAULT_LAUNCHER_CONFIG:
                if key in fmap and fmap[key] < len(row) and row[fmap[key]] is not None:
                    cfg[key] = row[fmap[key]]
        return cfg
    except Exception as exc:
        LOGGER.warning("Launcher config load failed, using defaults: %s", exc)
        return dict(DEFAULT_LAUNCHER_CONFIG)


def save_registry() -> None:
    """Persist supervised process slots atomically to data/launcher_registry.105a.bejson (serialized, CON-01)."""
    with _registry_save_lock:
        _save_registry_locked()


def _save_registry_locked() -> None:
    doc = core_new_document(
        "105a",
        "ModernAgentLauncherRegistry",
        [
            ("slot_id", "string"),
            ("pid", "integer"),
            ("mode", "string"),
            ("port", "integer"),
            ("label", "string"),
            ("started_iso", "string"),
            ("log_file", "string"),
            ("last_status", "string"),
        ],
        Launcher_Version=VERSION,
        Launcher_Beats=_launcher_beats,
    )
    with _lock:
        items = sorted(_workers.items(), key=lambda kv: int(kv[0]))
    for slot_id, info in items:
        core_add_record(
            doc,
            {
                "slot_id": str(slot_id),
                "pid": int(info.get("pid", 0)),
                "mode": str(info.get("mode", "")),
                "port": int(info.get("port", 0)),
                "label": str(info.get("label", "")),
                "started_iso": str(info.get("started", datetime.now().isoformat())),
                "log_file": str(info.get("log_file", "")),
                "last_status": str(info.get("last_status", "STOP")),
            },
        )
    try:
        with core_lock(REGISTRY_PATH):
            core_save(REGISTRY_PATH, doc)
    except Exception as exc:
        line(f" [Error] Registry write failed: {exc}", RED)


def reconcile_registry_on_start() -> None:
    """Load prior worker slots from BEJSON 105a registry (data/registry/) and verify live PIDs."""
    source_path = REGISTRY_PATH
    if not source_path.is_file():
        if LEGACY_REGISTRY_PATH.is_file():
            source_path = LEGACY_REGISTRY_PATH
        else:
            return
    try:
        with core_lock(source_path):
            doc = core_load(source_path)
        fmap = core_field_map(doc)
        for row in doc.get("Values") or []:
            slot_id = str(row[fmap["slot_id"]])
            pid = int(row[fmap["pid"]])
            alive = _pid_alive(pid)
            status = "RUNNING" if alive else str(row[fmap["last_status"]])
            if not alive and status == "RUNNING":
                status = "DONE"
            _workers[slot_id] = {
                "pid": pid if alive else 0,
                "mode": str(row[fmap["mode"]]),
                "port": int(row[fmap["port"]]),
                "label": str(row[fmap["label"]]),
                "started": str(row[fmap["started_iso"]]),
                "log_file": str(row[fmap["log_file"]]),
                "last_status": status,
                "proc": None,
            }
    except Exception as exc:
        LOGGER.warning("Registry reconcile failed: %s", exc)
    save_registry()


def _launcher_heartbeat_loop() -> None:
    global _launcher_beats
    while not _launcher_stop.is_set():
        _launcher_beats += 1
        changed = False
        with _lock:
            for info in _workers.values():
                pid = int(info.get("pid", 0))
                if pid > 0 and not _pid_alive(pid):
                    info["pid"] = 0
                    if info.get("last_status") == "RUNNING":
                        info["last_status"] = "DONE"
                    changed = True
        if changed or (_launcher_beats % 5 == 0):
            save_registry()
        _launcher_stop.wait(timeout=_launcher_interval)


# --- Launch & Process Supervision Operations -------------------------------
def _next_slot_id() -> str:
    with _lock:
        for i in range(1, 10):
            key = str(i)
            if key not in _workers:
                return key
        for i in range(1, 10):
            key = str(i)
            if _workers.get(key, {}).get("pid", 0) == 0:
                return key
        return "1"


def _watch_worker(slot_id: str, proc: subprocess.Popen[bytes]) -> None:
    rc = proc.wait()
    with _lock:
        info = _workers.get(slot_id)
        if info and info.get("pid") == proc.pid:
            info["pid"] = 0
            info["last_status"] = "DONE" if rc == 0 else f"EXIT({rc})"
    save_registry()


def build_mode_command(
    mode: str,
    *,
    prompt: str = "",
    host: str = "127.0.0.1",
    port: int = 5050,
    hud_format: str = "text",
    max_turns: int = 20,
) -> list[str]:
    """Build the subprocess argv for a requested launch mode."""
    if mode == "heartbeat":
        cmd = [sys.executable, str(HEARTBEAT_RUNNER_SCRIPT), "--max-turns", str(max_turns)]
        if prompt:
            cmd.extend(["--goal", prompt])
        else:
            cmd.append("--status")
        return cmd
    if mode == "flask":
        return [
            sys.executable,
            str(FLASK_WRAPPER_SCRIPT),
            "--host",
            host,
            "--port",
            str(port),
        ]
    cmd = [sys.executable, str(RUN_AGENT_SCRIPT)]
    if mode == "plain":
        if prompt:
            cmd.extend(["--prompt", prompt])
        return cmd
    if mode in ("auto", "mobile", "desktop", "textual", "headless"):
        hud_arg = "desktop-textual" if mode == "textual" else mode
        cmd.extend(["--hud", hud_arg, "--hud-format", hud_format])
        if prompt:
            cmd.extend(["--prompt", prompt])
        return cmd
    raise ValueError(f"Unsupported launch mode: {mode}")


def run_foreground_mode(
    mode: str,
    *,
    prompt: str = "",
    host: Optional[str] = None,
    port: Optional[int] = None,
) -> str:
    """Launch a Modern_Agent mode in the foreground and return an exit status summary."""
    cfg = load_launcher_config()
    eff_host = host or str(cfg.get("flask_host", "127.0.0.1"))
    eff_port = int(port or cfg.get("flask_port", 5050))
    eff_fmt = str(cfg.get("hud_format", "text"))
    cmd = build_mode_command(mode, prompt=prompt, host=eff_host, port=eff_port, hud_format=eff_fmt)
    clear_screen()
    rc = subprocess.call(cmd, cwd=str(SCRIPT_PATH))
    return f"Foreground {mode} exited (rc={rc})."


def spawn_background_mode(
    mode: str,
    *,
    label: str = "",
    prompt: str = "",
    host: Optional[str] = None,
    port: Optional[int] = None,
    slot_override: Optional[str] = None,
    max_turns: int = 20,
) -> str:
    """Spawn a supervised background process (Flask wrapper or headless worker) in a tracked slot."""
    cfg = load_launcher_config()
    eff_host = host or str(cfg.get("flask_host", "127.0.0.1"))
    eff_port = int(port or cfg.get("flask_port", 5050)) if mode == "flask" else 0
    eff_fmt = "ndjson" if mode == "headless" else str(cfg.get("hud_format", "text"))
    slot_id = slot_override or _next_slot_id()

    with _lock:
        existing = _workers.get(slot_id)
        if existing and _pid_alive(int(existing.get("pid", 0))):
            return f"Slot #{slot_id} already RUNNING (PID {existing['pid']})."

    cmd = build_mode_command(
        mode,
        prompt=prompt,
        host=eff_host,
        port=eff_port or 5050,
        hud_format=eff_fmt,
        max_turns=max_turns,
    )
    log_file = LOG_DIR / f"launcher_slot_{slot_id}.log"
    rotate_slot_log_if_needed(log_file)
    with open(log_file, "ab") as lf:
        lf.write(f"\n=== spawned slot #{slot_id} ({mode}) at {datetime.now().isoformat()} ===\n".encode())
        proc = subprocess.Popen(
            cmd,
            cwd=str(SCRIPT_PATH),
            stdout=lf,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            start_new_session=True,
        )

    eff_label = label or (f"{eff_host}:{eff_port}" if mode == "flask" else (prompt[:19] or mode))
    with _lock:
        _workers[slot_id] = {
            "pid": proc.pid,
            "mode": mode,
            "port": eff_port,
            "label": eff_label,
            "started": datetime.now().isoformat(),
            "log_file": str(log_file),
            "last_status": "RUNNING",
            "proc": proc,
        }
    save_registry()
    threading.Thread(target=_watch_worker, args=(slot_id, proc), daemon=True).start()
    return f"Slot #{slot_id} spawned ({mode}, PID {proc.pid})."


_TERM_ESCAPE_RE = re.compile(
    r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\)|[PX^_][^\x07\x1b]*(?:\x07|\x1b\\)|[@-Z\\-_a-z]|[78])"
    r"|\x9b[0-?]*[ -/]*[@-~]"
    r"|[\x90\x9d\x9e\x9f][^\x07\x9c]*(?:\x07|\x9c)"
    r"|[\x80-\x9f]|\x1b|\r"
)


def _sanitize_terminal_text(text: str) -> str:
    """Strip ANSI/OSC/DCS/C1 terminal control sequences from untrusted log or registry text."""
    return _TERM_ESCAPE_RE.sub("", str(text or ""))


def _is_expected_worker_pid(pid: int) -> bool:
    """Verify pid is not our own process group and matches a Modern_Agent worker cmdline where /proc is available."""
    try:
        pgid = os.getpgid(pid)
        if pgid in (0, 1, os.getpgid(0)):
            return False
    except OSError:
        return False
    cmdline_path = Path(f"/proc/{pid}/cmdline")
    if cmdline_path.is_file():
        try:
            cmdline = cmdline_path.read_bytes().decode("utf-8", errors="replace").replace("\x00", " ")
            if cmdline and not any(tok in cmdline for tok in ("run_agent.py", "flask_wrapper.py", "heartbeat_runner.py", "advanced_launcher.py", "python")):
                return False
        except OSError:
            return False
    return True


def kill_worker(slot_id: str) -> str:
    """Stop a single background process slot using SIGTERM followed by SIGKILL fallback."""
    with _lock:
        info = _workers.get(slot_id)
    if not info:
        return f"Slot #{slot_id} not found."
    pid = int(info.get("pid", 0))
    if not _pid_alive(pid):
        with _lock:
            info["pid"] = 0
            if info.get("last_status") == "RUNNING":
                info["last_status"] = "STOP"
        save_registry()
        return f"Slot #{slot_id} is not running."

    if not _is_expected_worker_pid(pid):
        with _lock:
            info["pid"] = 0
            info["last_status"] = "STOP"
        save_registry()
        return f"Slot #{slot_id} PID {pid} failed process-group safety check; refusing killpg."

    try:
        os.killpg(os.getpgid(pid), signal.SIGTERM)
    except (ProcessLookupError, PermissionError):
        pass
    for _ in range(20):
        if not _pid_alive(pid):
            break
        time.sleep(0.1)
    if _pid_alive(pid) and _is_expected_worker_pid(pid):
        try:
            os.killpg(os.getpgid(pid), signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass

    with _lock:
        info["pid"] = 0
        info["last_status"] = "KILLED"
    save_registry()
    return f"Slot #{slot_id} stopped (PID {pid})."


def kill_all_workers() -> str:
    """Terminate all active background worker slots."""
    with _lock:
        active = [sid for sid, inf in _workers.items() if _pid_alive(int(inf.get("pid", 0)))]
    if not active:
        return "No active background workers to stop."
    for sid in active:
        kill_worker(sid)
    return f"Stopped {len(active)} background worker(s)."


def tail_worker_log(slot_id: str, lines_count: int = 24) -> None:
    """Display the last N lines of a worker slot's log file."""
    with _lock:
        info = _workers.get(slot_id)
    line(f"\n{DIV_MAIN}", RED)
    line(f" LAST {lines_count} LINES: SLOT #{slot_id}", RED)
    line(DIV_SUB, DIM)
    if not info or not Path(info.get("log_file", "")).is_file():
        line(" No log file generated yet.", DIM)
    else:
        log_lines = Path(info["log_file"]).read_text(errors="replace").splitlines()[-lines_count:]
        for l_row in log_lines:
            line(f" {_sanitize_terminal_text(l_row)[:55]}", DIM)
    line(DIV_MAIN, RED)


def run_diagnostics() -> str:
    """Run built-in config and engine diagnostics non-destructively."""
    line(f"\n{DIV_MAIN}", RED)
    line(" MODERN_AGENT DIAGNOSTICS", RED)
    line(DIV_SUB, DIM)
    rc1 = subprocess.call([sys.executable, str(RUN_AGENT_SCRIPT), "--version"], cwd=str(SCRIPT_PATH))
    rc2 = subprocess.call([sys.executable, str(RUN_AGENT_SCRIPT), "--list-engines"], cwd=str(SCRIPT_PATH))
    line(DIV_MAIN, RED)
    return f"Diagnostics finished (rc={rc1}/{rc2})."


# --- Render 57-Column Unified TUI Menu -------------------------------------
def render_menu(last_msg: str = "Ready.") -> None:
    """Render one 57-column BEJSON Positional Telemetry TUI frame."""
    clear_screen()
    cfg = load_launcher_config()
    with _lock:
        snapshot = {k: dict(v) for k, v in _workers.items()}

    up_count = sum(1 for v in snapshot.values() if _pid_alive(int(v.get("pid", 0))))
    total_count = len(snapshot)
    port_str = f":{int(cfg.get('flask_port', 5050))}"
    vault_str = _count_vault_keys()
    eng_str = _count_active_engines()

    # Header Strip (57 columns)
    line(DIV_MAIN, RED)
    header_left = "MODERN AGENT LAUNCHER"
    header_right = "data/registry/..105a.bejson"
    print(f" {RED}{header_left:<24}{RESET} {DIM}{header_right:>30}{RESET}")
    line(DIV_SUB, DIM)

    # Band 1: Telemetry Strip (Fields in RED -> Values in WHITE)
    print(f" {RED}{'RUN/ALL':<8} {'BEATS':<7} {'PORT':<7} {'VAULT':<7} {'SLOTS':<8} {'VER':<14}{RESET}")
    print(f" {f'{up_count}/{total_count}':<8} {_launcher_beats:<7} {port_str:<7} {vault_str:<7} {eng_str:<8} {VERSION:<14}")
    line(DIV_SUB, DIM)

    # Band 2: Unified Positional Process Table (57 columns)
    print(f" {RED}{'ID':<3} {'STATE':<7} {'PID':<6} {'MODE':<8} {'PORT':<5} {'UP':<6} {'LABEL':<15}{RESET}")
    if not snapshot:
        print(f" {DIM}--  IDLE    --     --       --    --:--  No BG procs    {RESET}")
    else:
        for sid in sorted(snapshot.keys(), key=int):
            info = snapshot[sid]
            pid = int(info.get("pid", 0))
            alive = _pid_alive(pid)
            raw_state = str(info.get("last_status", "STOP"))
            if alive:
                st_col = f"{GREEN}{'RUN':<7}{RESET}"
                pid_str = f"{pid:<6}"
                try:
                    uptime = max(0, int((datetime.now() - datetime.fromisoformat(info["started"])).total_seconds()))
                    mins, secs = divmod(uptime, 60)
                    up_str = f"{mins:02d}:{secs:02d}"
                except Exception:
                    up_str = "--:--"
            else:
                st_lbl = raw_state[:7]
                st_col = (
                    f"{GREEN}{st_lbl:<7}{RESET}"
                    if st_lbl == "DONE"
                    else (f"{YELLOW}{st_lbl:<7}{RESET}" if st_lbl in ("KILLED",) else f"{DIM}{st_lbl:<7}{RESET}")
                )
                pid_str = f"{DIM}{'--':<6}{RESET}"
                up_str = f"{DIM}{'--:--':<6}{RESET}"

            mode_str = sanitize_terminal_text(str(info.get("mode", "")))[:8]
            p_val = int(info.get("port", 0))
            p_str = f"{p_val:<5}" if p_val > 0 else f"{'--':<5}"
            lbl_str = sanitize_terminal_text(str(info.get("label", "")))[:15]
            print(f" {int(sid):02d}  {st_col} {pid_str} {mode_str:<8} {p_str} {up_str:<6} {lbl_str:<15}")

    line(DIV_MAIN, RED)

    # Band 3: Decoupled 3-Column Action Grid (<= 57 columns)
    def fmt_col(key_str: str, desc: str, col_w: int) -> str:
        tag = f"[{RED}{key_str}{RESET}]"
        rem = col_w - (len(key_str) + 3)
        return f"{tag} {desc:<{rem}}"

    print(f" {fmt_col('1', 'Plain CLI', 19)}{fmt_col('2', 'HUD Auto', 18)}{fmt_col('3', 'HUD Mobile', 18)}")
    print(f" {fmt_col('4', 'HUD Desktop', 19)}{fmt_col('5', 'HUD Textual', 18)}{fmt_col('6', 'Flask (FG)', 18)}")
    print(f" {fmt_col('7', 'Spawn Flask', 19)}{fmt_col('8', 'Headless BG', 18)}{fmt_col('9', 'Replay HUD', 18)}")
    print(f" {fmt_col('L', 'Tail Log', 19)}{fmt_col('K', 'Kill One', 18)}{fmt_col('Z', 'Kill All', 18)}")
    print(f" {fmt_col('P', 'Set Port', 19)}{fmt_col('D', 'Diagnostics', 18)}{fmt_col('R', 'Refresh', 18)}")
    print(f" {fmt_col('E', 'Inspect 105a', 19)}{fmt_col('Q', 'Quit (Keep)', 18)}{fmt_col('X', 'Quit & Kill', 18)}")

    line(DIV_MAIN, RED)
    print(f" {RED}[LAST]{RESET} {sanitize_terminal_text(last_msg)[:48]}")


# --- CLI Argument Parsing --------------------------------------------------
def parse_cli_arguments(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    """Parse non-interactive and interactive CLI flags for the launcher."""
    parser = argparse.ArgumentParser(
        description="Modern_Agent 57-Column Interactive TUI Launcher & Multi-Mode Orchestrator",
    )
    parser.add_argument("-v", "--version", action="version", version=f"advanced_launcher.py {VERSION} (Release 320)")
    parser.add_argument("--about", action="store_true", help="Display launcher metadata and exit")
    parser.add_argument("--status", action="store_true", help="Display non-interactive worker status and exit")
    parser.add_argument("--render-once", action="store_true", help="Render one 57-column frame and exit")
    parser.add_argument(
        "--mode",
        choices=("plain", "auto", "mobile", "desktop", "textual", "headless", "flask", "heartbeat"),
        default=None,
        help="Launch a specific mode directly in the foreground",
    )
    parser.add_argument("--spawn-flask", action="store_true", help="Spawn Flask wrapper in background slot and exit")
    parser.add_argument("--spawn-headless", type=str, default=None, help="Spawn headless worker for prompt and exit")
    parser.add_argument("--spawn-heartbeat", type=str, default=None, help="Spawn autonomous heartbeat goal worker and exit")
    parser.add_argument("--max-turns", type=int, default=20, help="Max turns for heartbeat goal mode")
    parser.add_argument("--prompt", type=str, default="", help="Optional initial prompt for CLI/HUD/headless modes")
    parser.add_argument("--host", type=str, default=None, help="Flask bind host override")
    parser.add_argument("--port", type=int, default=None, help="Flask bind port override")
    return parser.parse_args(argv)


# --- Main Interactive Loop -------------------------------------------------
def main(argv: Optional[Sequence[str]] = None) -> int:
    """Entry point for Modern_Agent advanced multi-mode launcher."""
    global _launcher_interval
    args = parse_cli_arguments(argv)

    if args.about:
        print(f"Modern_Agent Advanced Launcher {VERSION} (BEJSON Release 320)")
        print(f"Author:        {AUTHOR}")
        print(f"Relational ID: {RELATIONAL_ID}")
        print(f"Config:        {CONFIG_PATH} (BEJSON 105a + ResilientPIDLock)")
        print(f"Registry:      {REGISTRY_PATH} (BEJSON 105a + ResilientPIDLock)")
        print(f"Vault Status:  {_count_vault_keys()} | Engines: {_count_active_engines()}")
        return 0

    reconcile_registry_on_start()

    if args.spawn_flask:
        print(spawn_background_mode("flask", host=args.host, port=args.port))
        return 0

    if args.spawn_headless:
        print(spawn_background_mode("headless", prompt=args.spawn_headless.strip()))
        return 0

    if args.spawn_heartbeat:
        print(spawn_background_mode("heartbeat", prompt=args.spawn_heartbeat.strip()))
        return 0

    if args.mode:
        print(run_foreground_mode(args.mode, prompt=args.prompt, host=args.host, port=args.port))
        return 0

    if args.status:
        print(f"Modern_Agent Launcher Status ({VERSION} | Vault: {_count_vault_keys()} | {_count_active_engines()}):")
        if not _workers:
            print("  No tracked background processes.")
        for sid, info in sorted(_workers.items(), key=lambda kv: int(kv[0])):
            pid = int(info.get("pid", 0))
            st = "RUNNING" if _pid_alive(pid) else str(info.get("last_status", "STOP"))
            print(f"  [{sid}] {st:<8} PID:{pid:<6} MODE:{info['mode']:<8} PORT:{info['port']:<5} {info['label'][:32]}")
        return 0

    if args.render_once:
        render_menu(last_msg="Snapshot rendered.")
        return 0

    cfg = load_launcher_config()
    _launcher_interval = max(0.5, float(cfg.get("heartbeat_interval_sec", 2.0)))
    hb_thread = threading.Thread(target=_launcher_heartbeat_loop, daemon=True)
    hb_thread.start()

    clear_screen()
    typewrite(f"== MODERN_AGENT ADVANCED LAUNCHER [{VERSION}] ==", color=RED, delay=0.004)
    last_status = "Launcher initialized. Ready."

    try:
        while True:
            render_menu(last_msg=last_status)
            try:
                raw_input = input(f" {RED}Action > {RESET}").strip()
            except (KeyboardInterrupt, EOFError):
                print()
                break

            if not raw_input:
                last_status = "Refreshed."
                continue

            cmd = raw_input.lower()

            if cmd == "1":
                last_status = run_foreground_mode("plain")
            elif cmd == "2":
                last_status = run_foreground_mode("auto")
            elif cmd == "3":
                last_status = run_foreground_mode("mobile")
            elif cmd == "4":
                last_status = run_foreground_mode("desktop")
            elif cmd == "5":
                last_status = run_foreground_mode("textual")
            elif cmd == "6":
                last_status = run_foreground_mode("flask")
            elif cmd == "7":
                last_status = spawn_background_mode("flask")
            elif cmd == "8":
                prompt_txt = input(f" {RED}Headless Prompt > {RESET}").strip()
                last_status = spawn_background_mode("headless", prompt=prompt_txt) if prompt_txt else "Cancelled."
            elif cmd == "9":
                ledger = input(f" {RED}Replay .105a.bejson Path > {RESET}").strip()
                if ledger:
                    rc = subprocess.call(
                        [sys.executable, str(RUN_AGENT_SCRIPT), "--hud-replay", ledger],
                        cwd=str(SCRIPT_PATH),
                    )
                    input(f"\n {DIM}Press [Enter] to return to menu...{RESET}")
                    last_status = f"HUD replay exited (rc={rc})."
                else:
                    last_status = "Cancelled."
            elif cmd == "d":
                last_status = run_diagnostics()
                input(f"\n {DIM}Press [Enter] to return to menu...{RESET}")
            elif cmd == "r":
                last_status = f"Refreshed (launcher beat #{_launcher_beats})."
            elif cmd.startswith("l") and len(cmd) > 1 and cmd[1:].isdigit():
                tail_worker_log(cmd[1:])
                input(f"\n {DIM}Press [Enter] to return to menu...{RESET}")
                last_status = f"Tailed log for slot #{cmd[1:]}."
            elif cmd == "l":
                sub = input(f" {RED}Tail log for slot ID? {RESET}").strip()
                if sub in _workers:
                    tail_worker_log(sub)
                    input(f"\n {DIM}Press [Enter] to return to menu...{RESET}")
                    last_status = f"Tailed log for slot #{sub}."
                else:
                    last_status = "Invalid slot ID."
            elif cmd.startswith("k") and len(cmd) > 1 and cmd[1:].isdigit():
                last_status = kill_worker(cmd[1:])
            elif cmd == "k":
                sub = input(f" {RED}Kill which slot ID? {RESET}").strip()
                last_status = kill_worker(sub)
            elif cmd == "z":
                last_status = kill_all_workers()
            elif cmd == "p":
                val = input(f" {RED}Flask Port (1024-65535) > {RESET}").strip()
                try:
                    port_num = int(val)
                    if not (1024 <= port_num <= 65535):
                        raise ValueError("out of range")
                    c = load_launcher_config()
                    c["flask_port"] = port_num
                    save_launcher_config(c)
                    last_status = f"Default Flask port set to {port_num}."
                except ValueError:
                    last_status = "Invalid port number."
            elif cmd == "e":
                line(f"\n{DIV_MAIN}", RED)
                line(" BEJSON 105a LAUNCHER REGISTRY (data/registry/)", RED)
                line(DIV_SUB, DIM)
                if REGISTRY_PATH.is_file():
                    with core_lock(REGISTRY_PATH):
                        print(f"{DIM}{_sanitize_terminal_text(REGISTRY_PATH.read_text(encoding='utf-8'))}{RESET}")
                else:
                    line(" Registry file not yet created.", DIM)
                line(DIV_MAIN, RED)
                input(f"\n {DIM}Press [Enter] to return to menu...{RESET}")
                last_status = "Inspected BEJSON 105a registry."
            elif cmd == "q":
                clear_screen()
                line("[System] Leaving active background workers running. Goodbye.", RED)
                break
            elif cmd == "x":
                clear_screen()
                kill_all_workers()
                line("[System] All background workers terminated cleanly. Goodbye.", RED)
                break
            else:
                last_status = f"Unknown command: '{raw_input[:16]}'"
    finally:
        _launcher_stop.set()
        save_registry()

    return 0


if __name__ == "__main__":
    sys.exit(main())
