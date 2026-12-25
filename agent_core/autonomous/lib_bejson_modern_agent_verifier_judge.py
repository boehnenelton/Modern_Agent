# Domains: [global, python, agent_harness, automation]
"""
lib_bejson_modern_agent_verifier_judge.py | Deterministic Build/Static Gate, Live Runtime Probe Harness, and Goal Evaluator Judge for Modern_Agent's continuous autonomous loop | 10110 | 2026-12-20 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | 0fa7f2cc-e17a-4139-8025-caeb2615d737
"""
from __future__ import annotations

import hashlib
import ipaddress
import socket
import logging
import os
import shlex
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence

from agent_core.action.lib_bejson_modern_agent_confinement_helpers import (
    DENIED_COMMAND_SUBSTRINGS,
    DENIED_SHELL_EXECUTABLES,
    resolve_confined_path,
)
from agent_core.primitives.lib_bejson_modern_agent_core_bootstrap import (
    local_guard_build_guarded_opener,
    local_guard_is_public_address,
)
from agent_core.autonomous.lib_bejson_modern_agent_autonomous_schemas import GoalContract
from agent_core.lib_bejson_modern_agent_errors import AgentError

VERSION = 10110
LOGGER = logging.getLogger("modern_agent.autonomous.verifier")

_SENSITIVE_ENV_FRAGMENTS = ("API_KEY", "SECRET", "TOKEN", "PASSWORD", "CREDENTIAL", "PRIVATE_KEY")


def compute_error_signature(text: str) -> str:
    """Compute a stable 16-hex signature for normalized failure output (for stagnation detection)."""
    normalized = " ".join((text or "").strip().lower().split())[:2048]
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:16]


def _scrubbed_env() -> Dict[str, str]:
    """Return a copy of os.environ with secret/API-key variables stripped for safe verification runs."""
    clean: Dict[str, str] = {}
    for key, val in os.environ.items():
        upper = key.upper()
        if any(frag in upper for frag in _SENSITIVE_ENV_FRAGMENTS):
            continue
        clean[key] = val
    return clean


@dataclass
class CheckResult:
    """Outcome of a single deterministic static or runtime check."""

    name: str
    passed: bool
    exit_code: int
    stdout: str = ""
    stderr: str = ""
    error_signature: str = ""


@dataclass
class JudgeVerdict:
    """Structured PASS/FAIL verdict emitted by the Goal Evaluator Judge."""

    status: str  # "PASS" or "FAIL"
    passed_criteria: List[str] = field(default_factory=list)
    failed_criteria: List[str] = field(default_factory=list)
    failure_delta: str = ""
    error_signature: str = ""
    static_results: List[Dict[str, Any]] = field(default_factory=list)
    probe_results: List[Dict[str, Any]] = field(default_factory=list)


class StaticVerificationGate:
    """Executes deterministic build, lint, or unit-test commands inside workspace_root."""

    def __init__(
        self,
        workspace_root: Path | str,
        commands: Sequence[str] = (),
        *,
        timeout_sec: float = 120.0,
    ) -> None:
        self.workspace_root = Path(workspace_root).resolve()
        self.commands = [str(c).strip() for c in commands if str(c).strip()]
        self.timeout_sec = max(1.0, float(timeout_sec))

    _WRAPPER_EXECUTABLES = frozenset({"env", "timeout", "nice", "nohup", "command", "exec"})

    def _validate_path_token(self, token: str) -> Optional[str]:
        if token.startswith("~"):
            return f"blocked command: home-directory path {token!r} escapes workspace"
        if token.startswith("/") or ".." in Path(token).parts:
            try:
                resolve_confined_path(self.workspace_root, self.workspace_root, token)
            except AgentError as exc:
                return f"blocked command: {exc}"
        elif token and not token.startswith("-"):
            try:
                rel_cand = self.workspace_root / token
                if rel_cand.is_symlink():
                    resolve_confined_path(self.workspace_root, self.workspace_root, token)
            except AgentError as exc:
                return f"blocked command: {exc}"
            except OSError as exc:
                LOGGER.debug("relative symlink check skipped for %r: %s", token, exc)
        return None

    def _validate_command(self, cmd_str: str) -> Optional[str]:
        for forbidden in DENIED_COMMAND_SUBSTRINGS:
            if forbidden in cmd_str:
                return f"blocked command: contains denied pattern {forbidden!r}"
        try:
            argv = shlex.split(cmd_str)
        except ValueError as exc:
            return f"blocked command: unparseable syntax ({exc})"
        if not argv:
            return "blocked command: empty command"
        idx = 0
        while idx < len(argv):
            tok = argv[idx]
            if "=" in tok and not tok.startswith("-"):
                _, _, rhs = tok.partition("=")
                err = self._validate_path_token(rhs)
                if err:
                    return err
                idx += 1
                continue
            exe_name = Path(tok).name
            if exe_name in DENIED_SHELL_EXECUTABLES:
                return f"blocked command: executable {exe_name!r} is on the deny-list"
            if exe_name in self._WRAPPER_EXECUTABLES:
                idx += 1
                while idx < len(argv) and (argv[idx].startswith("-") or ("=" in argv[idx] and not argv[idx].startswith("-"))):
                    if "=" in argv[idx] and not argv[idx].startswith("-"):
                        _, _, rhs = argv[idx].partition("=")
                        err = self._validate_path_token(rhs)
                        if err:
                            return err
                    idx += 1
                if exe_name == "timeout" and idx < len(argv) and argv[idx][:1].isdigit():
                    idx += 1
                continue
            break
        for token in argv[idx + 1:]:
            if "=" in token and not token.startswith("-"):
                _, _, rhs = token.partition("=")
                err = self._validate_path_token(rhs)
                if err:
                    return err
                continue
            err = self._validate_path_token(token)
            if err:
                return err
        return None

    def run(self) -> List[CheckResult]:
        """Run configured commands sequentially, short-circuiting on the first failure."""
        results: List[CheckResult] = []
        env = _scrubbed_env()
        for cmd_str in self.commands:
            block_reason = self._validate_command(cmd_str)
            if block_reason:
                results.append(
                    CheckResult(
                        name=cmd_str,
                        passed=False,
                        exit_code=126,
                        stderr=block_reason,
                        error_signature=compute_error_signature(f"blocked_cmd:{cmd_str}"),
                    )
                )
                break
            try:
                argv = shlex.split(cmd_str)
                proc = subprocess.run(
                    argv,
                    cwd=str(self.workspace_root),
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=self.timeout_sec,
                    check=False,
                )
                passed = proc.returncode == 0
                sig = "" if passed else compute_error_signature(f"{cmd_str}\n{proc.stderr}\n{proc.stdout}")
                res = CheckResult(
                    name=cmd_str,
                    passed=passed,
                    exit_code=int(proc.returncode),
                    stdout=proc.stdout[-2000:],
                    stderr=proc.stderr[-2000:],
                    error_signature=sig,
                )
            except subprocess.TimeoutExpired:
                res = CheckResult(
                    name=cmd_str,
                    passed=False,
                    exit_code=124,
                    stderr=f"Command timed out after {self.timeout_sec}s",
                    error_signature=compute_error_signature(f"timeout:{cmd_str}"),
                )
            except OSError as exc:
                res = CheckResult(
                    name=cmd_str,
                    passed=False,
                    exit_code=127,
                    stderr=str(exc),
                    error_signature=compute_error_signature(f"oserror:{cmd_str}:{exc}"),
                )
            results.append(res)
            if not res.passed:
                break
        return results


class RuntimeProbeHarness:
    """Runs live HTTP endpoint probes or custom callable runtime probes."""

    _MAX_PROBE_BODY_BYTES = 1 * 1024 * 1024

    def __init__(
        self,
        http_probes: Sequence[Dict[str, Any]] = (),
        custom_probes: Sequence[Callable[[], CheckResult]] = (),
        *,
        timeout_sec: float = 10.0,
        allow_private_hosts: bool = False,
    ) -> None:
        self.http_probes = list(http_probes)
        self.custom_probes = list(custom_probes)
        self.timeout_sec = max(0.5, float(timeout_sec))
        self.allow_private_hosts = bool(allow_private_hosts)

    @staticmethod
    def _is_blocked_ip(host: str) -> Optional[str]:
        if not host:
            return "empty host"
        try:
            infos = socket.getaddrinfo(host, None)
        except OSError as exc:
            return f"blocked probe target: DNS resolution failed for {host!r} ({exc})"
        for info in infos:
            ip_str = str(info[4][0])
            if not local_guard_is_public_address(ip_str):
                return f"blocked non-public probe target IP {ip_str}"
        return None

    def run(self) -> List[CheckResult]:
        """Execute all configured HTTP and custom runtime probes."""
        results: List[CheckResult] = []
        for probe in self.http_probes:
            url = str(probe.get("url", "")).strip()
            expected_status = int(probe.get("expected_status", 200))
            expected_substring = str(probe.get("contains", "") or "")
            if not url:
                continue
            parsed_url = urllib.parse.urlparse(url)
            if parsed_url.scheme.lower() not in ("http", "https") or not parsed_url.netloc:
                err_msg = f"blocked URL scheme: only http/https with host allowed (got {parsed_url.scheme!r})"
                results.append(
                    CheckResult(
                        name=f"http:{url}",
                        passed=False,
                        exit_code=1,
                        stderr=err_msg,
                        error_signature=compute_error_signature(f"blocked_scheme:{url}"),
                    )
                )
                continue
            if not self.allow_private_hosts:
                blocked_reason = self._is_blocked_ip(parsed_url.hostname or "")
                if blocked_reason:
                    results.append(
                        CheckResult(
                            name=f"http:{url}",
                            passed=False,
                            exit_code=1,
                            stderr=blocked_reason,
                            error_signature=compute_error_signature(f"blocked_ip:{url}"),
                        )
                    )
                    continue
            try:
                req = urllib.request.Request(url, method="GET")
                opener = local_guard_build_guarded_opener(allow_private=self.allow_private_hosts)
                with opener.open(req, timeout=self.timeout_sec) as resp:
                    status = int(resp.status)
                    body = resp.read(self._MAX_PROBE_BODY_BYTES).decode("utf-8", errors="replace")
                ok = (status == expected_status) and (not expected_substring or expected_substring in body)
                err_msg = "" if ok else f"status={status} expected={expected_status}"
                results.append(
                    CheckResult(
                        name=f"http:{url}",
                        passed=ok,
                        exit_code=0 if ok else 1,
                        stdout=body[:500],
                        stderr=err_msg,
                        error_signature="" if ok else compute_error_signature(f"{url}:{err_msg}"),
                    )
                )
            except (urllib.error.URLError, OSError) as exc:
                results.append(
                    CheckResult(
                        name=f"http:{url}",
                        passed=False,
                        exit_code=1,
                        stderr=str(exc),
                        error_signature=compute_error_signature(f"{url}:{exc}"),
                    )
                )

        for fn in self.custom_probes:
            try:
                results.append(fn())
            except Exception as exc:  # noqa: BLE001
                results.append(
                    CheckResult(
                        name=getattr(fn, "__name__", "custom_probe"),
                        passed=False,
                        exit_code=1,
                        stderr=str(exc),
                        error_signature=compute_error_signature(f"probe_exc:{exc}"),
                    )
                )
        return results


class GoalEvaluatorJudge:
    """Evaluates GoalContract acceptance criteria against deterministic static and runtime telemetry."""

    def evaluate(
        self,
        contract: GoalContract,
        *,
        static_results: Sequence[CheckResult],
        probe_results: Sequence[CheckResult],
        agent_reply: str,
        agent_claimed_complete: bool,
    ) -> JudgeVerdict:
        """Produce a strict PASS/FAIL JudgeVerdict grounded in objective verification outputs."""
        failed_static = [r for r in static_results if not r.passed]
        failed_probes = [r for r in probe_results if not r.passed]

        static_dicts = [
            {
                "name": r.name,
                "passed": r.passed,
                "exit_code": r.exit_code,
                "stderr": r.stderr[:400],
                "error_signature": r.error_signature,
            }
            for r in static_results
        ]
        probe_dicts = [
            {
                "name": r.name,
                "passed": r.passed,
                "exit_code": r.exit_code,
                "stderr": r.stderr[:400],
                "error_signature": r.error_signature,
            }
            for r in probe_results
        ]

        if failed_static:
            first = failed_static[0]
            delta = f"Static gate failed on '{first.name}' (exit={first.exit_code}): {(first.stderr or first.stdout)[:320]}"
            return JudgeVerdict(
                status="FAIL",
                passed_criteria=[],
                failed_criteria=list(contract.acceptance_criteria) or [first.name],
                failure_delta=delta,
                error_signature=first.error_signature or compute_error_signature(delta),
                static_results=static_dicts,
                probe_results=probe_dicts,
            )

        if failed_probes:
            first = failed_probes[0]
            delta = f"Runtime probe failed on '{first.name}': {first.stderr[:320]}"
            return JudgeVerdict(
                status="FAIL",
                passed_criteria=[],
                failed_criteria=list(contract.acceptance_criteria) or [first.name],
                failure_delta=delta,
                error_signature=first.error_signature or compute_error_signature(delta),
                static_results=static_dicts,
                probe_results=probe_dicts,
            )

        has_objective_checks = bool(static_results or probe_results)
        if not has_objective_checks and not agent_claimed_complete:
            delta = "No objective checks configured and agent has not signaled [GOAL_STATUS: COMPLETE]."
            return JudgeVerdict(
                status="FAIL",
                passed_criteria=[],
                failed_criteria=list(contract.acceptance_criteria) or ["Agent completion tag"],
                failure_delta=delta,
                error_signature=compute_error_signature(f"incomplete:{agent_reply[:200]}"),
                static_results=static_dicts,
                probe_results=probe_dicts,
            )

        return JudgeVerdict(
            status="PASS",
            passed_criteria=list(contract.acceptance_criteria) or ["All static/runtime checks passed"],
            failed_criteria=[],
            failure_delta="",
            error_signature="",
            static_results=static_dicts,
            probe_results=probe_dicts,
        )
