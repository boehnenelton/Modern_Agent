# Domains: [global, python, bejson105, libraries_105]
"""
lib_bejson_modern_agent_process_group.py | POSIX process-group supervisor: spawn, single waiter, group termination, escapee sweep | 10102 | 2026-11-10 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | 007bcfbe-153d-48dc-a6cb-c4e7db75db39
Collaborators (inspector, probe channel, recorder) are injected through interfaces.
"""
import asyncio
import contextlib
import ctypes
import logging
import os
import signal
import time
from typing import Dict, List, Optional

from agent_core.lib_bejson_modern_agent_errors import (
    E_AGENT_ESCAPEE_UNVERIFIED, E_AGENT_PROBE_STATE_LOST, E_AGENT_PROCESS_SPAWN_FAIL,
    E_AGENT_PROCESS_TIMEOUT, AgentError,
)
from agent_core.spi.lib_bejson_modern_agent_interfaces import (
    PROCESS_STATE_FAILED, PROCESS_STATE_KILLING, PROCESS_STATE_REAPED, PROCESS_STATE_RUNNING,
    PROCESS_STATE_SPAWNING, PROCESS_STATE_TERMINATING, ProbeChannelInterface, ProcessIdentity,
    ProcessInspectorInterface, ProcessRecorderInterface, ProcessRequest, ProcessResult,
    ProcessSupervisorInterface,
)

VERSION = 10102
LOGGER = logging.getLogger("modern_agent.process")
SNAPSHOT_POLL_SECONDS = 0.1
OUTPUT_DRAIN_SECONDS = 2.0
EXIT_POLL_SECONDS = 0.02
PR_SET_CHILD_SUBREAPER = 36


def enable_child_subreaper() -> bool:
    """Feature-detected: keep reparented orphans discoverable under this process (Linux only)."""
    try:
        libc = ctypes.CDLL(None, use_errno=True)
        return libc.prctl(PR_SET_CHILD_SUBREAPER, 1, 0, 0, 0) == 0
    except (OSError, AttributeError):
        return False


async def wait_for_root_exit(process: asyncio.subprocess.Process) -> int:
    """Return when the root process has exited, without waiting for its pipes to close.

    asyncio's Process.wait() can block until every inherited stdout/stderr pipe is closed on some Python
    versions (observed on 3.12), so a background job that inherited the pipes made a finished command look
    like a timeout. The returncode is set as soon as the child is reaped, so poll that instead.
    """
    while process.returncode is None:
        await asyncio.sleep(EXIT_POLL_SECONDS)
    return process.returncode


class _CappedSink:
    def __init__(self, limit_bytes: int):
        self.limit_bytes = limit_bytes
        self.data = bytearray()
        self.truncated = False

    async def drain(self, stream: asyncio.StreamReader) -> None:
        while True:
            chunk = await stream.read(65536)
            if not chunk:
                return
            room = self.limit_bytes - len(self.data)
            if room > 0:
                self.data.extend(chunk[:room])
            if len(chunk) > room:
                self.truncated = True


class PosixProcessSupervisor(ProcessSupervisorInterface):
    def __init__(self, inspector: ProcessInspectorInterface, probe_channel: ProbeChannelInterface,
                 recorder: ProcessRecorderInterface, grace_period_seconds: float = 1.5,
                 group_empty_deadline_seconds: float = 2.0, escapee_sweep_enabled: bool = True,
                 subreaper_enabled: bool = False, shell_executable: str = "bash"):
        self.inspector = inspector
        self.probe_channel = probe_channel
        self.recorder = recorder
        self.grace_period_seconds = grace_period_seconds
        self.group_empty_deadline_seconds = group_empty_deadline_seconds
        self.escapee_sweep_enabled = escapee_sweep_enabled
        self.shell_executable = shell_executable
        self.subreaper_active = enable_child_subreaper() if subreaper_enabled else False

    # ---- group helpers -----------------------------------------------------
    async def wait_for_group_empty(self, process_group_id: int, deadline_seconds: float) -> bool:
        deadline = time.monotonic() + deadline_seconds
        while True:
            members = self.inspector.live_group_members(process_group_id)
            if members is None:
                try:
                    os.killpg(process_group_id, 0)
                except ProcessLookupError:
                    return True
                except PermissionError:
                    pass
            elif not members:
                return True
            if time.monotonic() >= deadline:
                return False
            await asyncio.sleep(0.02)

    def sweep_escapees(self, snapshot_by_pid: Dict[int, ProcessIdentity]) -> int:
        """SIGKILL snapshot members that survived; identity-verified by start ticks (PID-reuse safe)."""
        swept = 0
        for process_id, identity in snapshot_by_pid.items():
            if self.inspector.identity_of(process_id) == identity:
                with contextlib.suppress(ProcessLookupError, PermissionError):
                    os.kill(process_id, signal.SIGKILL)
                    swept += 1
        return swept

    async def terminate_process_group_tree(self, process_group_id: int, root: asyncio.subprocess.Process,
                                           snapshot_by_pid: Dict[int, ProcessIdentity]) -> int:
        """SIGTERM, grace, SIGKILL on the whole group, then escapee sweep. Returns swept count."""
        try:
            os.killpg(process_group_id, signal.SIGTERM)
        except ProcessLookupError:
            pass
        else:
            if not await self.wait_for_group_empty(process_group_id, self.grace_period_seconds):
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(process_group_id, signal.SIGKILL)
        swept = self.sweep_escapees(snapshot_by_pid) if self.escapee_sweep_enabled else 0
        await self.wait_for_group_empty(process_group_id, self.group_empty_deadline_seconds)
        await wait_for_root_exit(root)
        return swept

    # ---- main entry --------------------------------------------------------
    async def run(self, request: ProcessRequest) -> ProcessResult:
        warning_codes: List[int] = []
        probe = self.probe_channel.open(request.command_text)
        process = None
        process_group_id = 0
        identity = None
        drain_tasks: List[asyncio.Future] = []
        wait_task: Optional[asyncio.Future] = None
        snapshot_by_pid: Dict[int, ProcessIdentity] = {}
        try:
            await self.recorder.record(request, PROCESS_STATE_SPAWNING, 0, None)
            try:
                process = await asyncio.create_subprocess_exec(
                    self.shell_executable, *probe.argv_tail,
                    stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE, cwd=str(request.working_directory_path),
                    env=dict(request.environment), start_new_session=True, pass_fds=probe.pass_fds,
                )
            except (OSError, ValueError) as spawn_error:
                await self.recorder.record(request, PROCESS_STATE_FAILED, 0, None)
                raise AgentError(f"spawn failed: {spawn_error}", E_AGENT_PROCESS_SPAWN_FAIL) from spawn_error
            probe.close_child_end()
            process_group_id = process.pid
            identity = self.inspector.identity_of(process.pid)
            await self.recorder.record(request, PROCESS_STATE_RUNNING, process_group_id, identity)

            stdout_sink, stderr_sink = _CappedSink(request.capture_limit_bytes), _CappedSink(request.capture_limit_bytes)
            drain_tasks = [asyncio.ensure_future(stdout_sink.drain(process.stdout)),
                           asyncio.ensure_future(stderr_sink.drain(process.stderr))]
            timed_out = False
            sweep_verified = True
            swept = 0
            wait_task = asyncio.ensure_future(wait_for_root_exit(process))
            deadline = time.monotonic() + request.timeout_seconds
            while not wait_task.done():
                descendants, verified = self.inspector.snapshot_descendants(process.pid)
                sweep_verified = sweep_verified and verified
                snapshot_by_pid.update({member.process_id: member for member in descendants})
                if time.monotonic() >= deadline:
                    timed_out = True
                    break
                await asyncio.wait({wait_task}, timeout=SNAPSHOT_POLL_SECONDS)
            if timed_out or request.reap_group_on_exit:
                await self.recorder.record(request, PROCESS_STATE_TERMINATING, process_group_id, identity)
                swept = await self.terminate_process_group_tree(process_group_id, process, snapshot_by_pid)
                if timed_out:
                    await self.recorder.record(request, PROCESS_STATE_KILLING, process_group_id, identity)
            else:
                await wait_for_root_exit(process)

            await asyncio.wait(drain_tasks, timeout=OUTPUT_DRAIN_SECONDS)
            for drain_task in drain_tasks:
                if not drain_task.done():
                    drain_task.cancel()
            probe_state = await probe.collect(0.5 if timed_out else OUTPUT_DRAIN_SECONDS)
        except BaseException:
            if wait_task is not None and not wait_task.done():
                wait_task.cancel()
            for drain_task in drain_tasks:
                if not drain_task.done():
                    drain_task.cancel()
            if process is not None and process.returncode is None:
                try:
                    await asyncio.shield(self.terminate_process_group_tree(process_group_id, process, snapshot_by_pid))
                except Exception as _exc:
                    LOGGER.debug("suppressed error in %s:%d: %s", __name__, 196, _exc)
                try:
                    await asyncio.shield(self.recorder.record(request, PROCESS_STATE_REAPED, process_group_id, identity))
                except Exception as _exc:
                    LOGGER.debug("suppressed error in %s:%d: %s", __name__, 200, _exc)
            raise
        finally:
            probe.close()
        if not sweep_verified:
            warning_codes.append(E_AGENT_ESCAPEE_UNVERIFIED)
        if not probe_state.captured:
            warning_codes.append(E_AGENT_PROBE_STATE_LOST)
        if timed_out:
            warning_codes.append(E_AGENT_PROCESS_TIMEOUT)
        await self.recorder.record(request, PROCESS_STATE_REAPED, process_group_id, identity)
        LOGGER.info("process finished pid=%s exit=%s timed_out=%s warnings=%s",
                    process.pid, process.returncode, timed_out, warning_codes)
        return ProcessResult(
            exit_code=process.returncode, stdout_bytes=bytes(stdout_sink.data),
            stderr_bytes=bytes(stderr_sink.data),
            output_truncated=stdout_sink.truncated or stderr_sink.truncated,
            timed_out=timed_out, probe_state=probe_state, identity=identity,
            escapees_swept=swept, warning_codes=tuple(warning_codes),
        )
