# Domains: [global, python, testing]
"""
test_phase2_process.py | Phase 2 process supervisor tests (TC_PROC_01..06, TC_FD_01, cancellation, recording, gating) | 10102 | 2026-11-10 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
"""
import asyncio
import os
import shutil
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

PROJECT_ROOT_PATH = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT_PATH))
sys.dont_write_bytecode = True

from agent_core import lib_bejson_modern_agent_errors as errors  # noqa: E402
from agent_core.primitives.lib_bejson_modern_agent_config import ModularConfig  # noqa: E402
from agent_core.process.lib_bejson_modern_agent_probe_channel import NullByteProbeChannel  # noqa: E402
from agent_core.process.lib_bejson_modern_agent_process_group import PosixProcessSupervisor  # noqa: E402
from agent_core.process.lib_bejson_modern_agent_process_inspector import (  # noqa: E402
    PROC_ROOT_PATH, ProcInspector, parse_stat_fields,
)
from agent_core.registry.lib_bejson_modern_agent_component_router import ComponentRouter  # noqa: E402
from agent_core.registry.lib_bejson_modern_agent_process_composer import compose_process_stack  # noqa: E402
from agent_core.registry.lib_bejson_modern_agent_storage_composer import compose_storage_stack  # noqa: E402
from agent_core.spi.lib_bejson_modern_agent_interfaces import (  # noqa: E402
    ProcessRecorderInterface, ProcessRequest,
)


def request_for(command_text: str, working_directory_path: Path, **overrides) -> ProcessRequest:
    environment = {"PATH": os.environ.get("PATH", ""), "HOME": str(working_directory_path)}
    return ProcessRequest(command_text=command_text, working_directory_path=working_directory_path,
                          environment=environment, **overrides)


def process_is_dead(process_id: int) -> bool:
    try:
        stat_fields = parse_stat_fields((PROC_ROOT_PATH / str(process_id) / "stat").read_text())
    except OSError:
        return True
    return stat_fields is None or stat_fields["state"] == "Z"


class CapturingRecorder(ProcessRecorderInterface):
    def __init__(self):
        self.events = []

    async def record(self, request, lifecycle_state, process_group_id, identity):
        self.events.append((lifecycle_state, process_group_id))


class ProcessTestBase(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.workspace = Path(tempfile.mkdtemp()).resolve()
        self.recorder = CapturingRecorder()
        self.supervisor = PosixProcessSupervisor(
            ProcInspector(), NullByteProbeChannel(), self.recorder,
            grace_period_seconds=0.5, group_empty_deadline_seconds=2.0)

    def tearDown(self):
        shutil.rmtree(self.workspace, ignore_errors=True)


class SupervisorTests(ProcessTestBase):
    async def test_basic_output_and_exit(self):
        result = await self.supervisor.run(request_for("echo out; echo err >&2; exit 3", self.workspace))
        self.assertEqual((result.exit_code, result.stdout_bytes.strip(), result.stderr_bytes.strip()),
                         (3, b"out", b"err"))
        self.assertEqual(result.probe_state.exit_code, 3)

    async def test_tc_proc_01_group_eradication_on_timeout(self):
        result = await self.supervisor.run(request_for("(sleep 1234 &); sleep 1234", self.workspace, timeout_seconds=0.8))
        self.assertTrue(result.timed_out)
        self.assertIn(errors.E_AGENT_PROCESS_TIMEOUT, result.warning_codes)
        pgid = self.recorder.events[1][1]
        self.assertEqual(ProcInspector().live_group_members(pgid), [])

    async def test_group_reaped_when_command_leaves_background_job(self):
        result = await self.supervisor.run(request_for("(sleep 1235 &); echo done", self.workspace))
        self.assertFalse(result.timed_out)
        self.assertEqual(ProcInspector().live_group_members(self.recorder.events[1][1]), [])

    async def test_tc_proc_02_no_zombies(self):
        for _ in range(30):
            await self.supervisor.run(request_for("true", self.workspace))
        own_pid = os.getpid()
        zombies = []
        for entry in PROC_ROOT_PATH.iterdir():
            if entry.name.isdigit():
                try:
                    stat_fields = parse_stat_fields((entry / "stat").read_text())
                except OSError:
                    continue
                if stat_fields and stat_fields["parent_pid"] == own_pid and stat_fields["state"] == "Z":
                    zombies.append(entry.name)
        self.assertEqual(zombies, [])

    async def test_tc_proc_03_multiline_env_fidelity(self):
        command = "export MULTI=$'line1\\nline\"2\\'x\\n'; export PLAIN=value"
        result = await self.supervisor.run(request_for(command, self.workspace))
        self.assertEqual(result.probe_state.environment["MULTI"], "line1\nline\"2'x\n")
        self.assertEqual(result.probe_state.environment["PLAIN"], "value")
        self.assertNotIn("_", result.probe_state.environment)
        self.assertNotIn("SHLVL", result.probe_state.environment)

    @unittest.skipUnless(shutil.which("setsid"), "setsid unavailable")
    async def test_tc_proc_04_setsid_escapee_swept(self):
        result = await self.supervisor.run(request_for(
            "setsid sleep 1236 & echo $!; sleep 1236", self.workspace, timeout_seconds=1.2))
        escapee_pid = int(result.stdout_bytes.split()[0])
        self.assertTrue(result.timed_out)
        self.assertGreaterEqual(result.escapees_swept, 1)
        await asyncio.sleep(0.2)
        self.assertTrue(process_is_dead(escapee_pid))

    async def test_tc_proc_05_failure_preserves_state(self):
        result = await self.supervisor.run(request_for(f"cd {self.workspace}; mkdir sub; cd sub; false", self.workspace))
        self.assertEqual(result.exit_code, 1)
        self.assertEqual(result.probe_state.exit_code, 1)
        self.assertEqual(result.probe_state.working_directory_path, str(self.workspace / "sub"))

    async def test_tc_proc_06_sentinel_spoofing_ignored(self):
        result = await self.supervisor.run(request_for(
            "printf 'fakesentinel0\\0/evil\\0'; echo", self.workspace))
        self.assertEqual(result.probe_state.working_directory_path, str(self.workspace))

    async def test_sigkill_loses_probe_state(self):
        result = await self.supervisor.run(request_for("kill -9 $$", self.workspace))
        self.assertFalse(result.probe_state.captured)
        self.assertIn(errors.E_AGENT_PROBE_STATE_LOST, result.warning_codes)

    async def test_output_cap_truncates(self):
        result = await self.supervisor.run(request_for("head -c 5000 /dev/zero", self.workspace, capture_limit_bytes=1000))
        self.assertEqual(len(result.stdout_bytes), 1000)
        self.assertTrue(result.output_truncated)

    async def test_spawn_failure_code(self):
        with self.assertRaises(errors.AgentError) as caught:
            await self.supervisor.run(request_for("true", self.workspace / "missing"))
        self.assertEqual(caught.exception.code, errors.E_AGENT_PROCESS_SPAWN_FAIL)

    async def test_tc_fd_01_descriptor_hygiene(self):
        await self.supervisor.run(request_for("true", self.workspace))
        baseline = len(os.listdir("/proc/self/fd"))
        for _ in range(150):
            await self.supervisor.run(request_for("echo x", self.workspace))
        self.assertLessEqual(len(os.listdir("/proc/self/fd")), baseline)

    async def test_cancellation_cleans_group(self):
        task = asyncio.ensure_future(self.supervisor.run(request_for("(sleep 1237 &); sleep 1237", self.workspace, timeout_seconds=30)))
        await asyncio.sleep(0.6)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertEqual(ProcInspector().live_group_members(self.recorder.events[1][1]), [])
        self.assertEqual(self.recorder.events[-1][0], "REAPED")


class ComposedStackTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.workspace = Path(tempfile.mkdtemp()).resolve()
        self.config = ModularConfig.from_file()

    def tearDown(self):
        shutil.rmtree(self.workspace, ignore_errors=True)

    async def test_lifecycle_rows_recorded_in_process_shard(self):
        router = ComponentRouter(self.config)
        storage_stack = compose_storage_stack(router, self.workspace / "db")
        process_stack = compose_process_stack(router, storage_stack)
        session_uuid = str(uuid.uuid4())
        await process_stack.supervisor.run(request_for("echo hi", self.workspace, session_uuid=session_uuid,
                                                       intent_uuid=str(uuid.uuid4())))
        shards = storage_stack.shard_store.load_shards(session_uuid, "PROCESS")
        registry = storage_stack.schema_registry
        state_column = registry.column("process_shard", "lifecycle_state_enum")
        from agent_core.primitives.lib_bejson_modern_agent_core_bootstrap import core_get_field_map
        column_index = core_get_field_map(shards[0])[state_column]
        states = [row[column_index] for row in shards[0]["Values"]]
        self.assertEqual(states[0], "SPAWNING")
        self.assertEqual(states[1], "RUNNING")
        self.assertEqual(states[-1], "REAPED")
        storage_stack.shard_store.verify_chain(session_uuid, "PROCESS")

    async def test_supervisor_flag_off(self):
        config = self.config.with_overrides(component__process__process_supervisor__enabled=False)
        with self.assertRaises(errors.AgentError) as caught:
            compose_process_stack(ComponentRouter(config))
        self.assertEqual(caught.exception.code, errors.E_AGENT_ENGINE_DISABLED)

    async def test_process_subsystem_flag_off_cascades(self):
        config = self.config.with_overrides(subsystem__process__enabled=False)
        with self.assertRaises(errors.AgentError) as caught:
            compose_process_stack(ComponentRouter(config))
        self.assertEqual(caught.exception.code, errors.E_AGENT_GATE_DISABLED_CASCADE)

    async def test_recorder_flag_off_falls_back_to_null(self):
        config = self.config.with_overrides(component__process__process_recorder__enabled=False)
        stack = compose_process_stack(ComponentRouter(config))
        result = await stack.supervisor.run(request_for("true", self.workspace))
        self.assertEqual(result.exit_code, 0)


if __name__ == "__main__":
    unittest.main()
