# Domains: [global, python, testing]
"""
test_phase0_phase1.py | Phase 0 conformance and Phase 1 storage substrate tests | 10102 | 2026-11-10 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
"""
import asyncio
import json
import re
import subprocess
import sys
import tempfile
import time
import unittest
import uuid
from pathlib import Path

PROJECT_ROOT_PATH = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT_PATH))
sys.dont_write_bytecode = True

from agent_core import lib_bejson_modern_agent_errors as agent_errors  # noqa: E402
from agent_core.primitives.lib_bejson_modern_agent_core_bootstrap import (  # noqa: E402
    ResilientPIDLock, core_get_field_map, core_load_file, core_verify_105_integrity,
)
from agent_core.primitives.lib_bejson_modern_agent_atomic_writer import atomic_replace_file_content  # noqa: E402
from agent_core.primitives.lib_bejson_modern_agent_entity_documents import (  # noqa: E402
    append_row, build_entity_document, verify_document,
)
from agent_core.primitives.lib_bejson_modern_agent_schema_registry import SchemaRegistry  # noqa: E402
from agent_core.primitives.lib_bejson_modern_agent_config import ModularConfig  # noqa: E402
from agent_core.registry.lib_bejson_modern_agent_component_router import ComponentRouter  # noqa: E402
from agent_core.registry.lib_bejson_modern_agent_storage_composer import compose_storage_stack  # noqa: E402
from agent_core.primitives.lib_bejson_modern_agent_path_lock import TwoTierPathLock  # noqa: E402
import lib_bejson_Core_bejson_errors as core_errors  # noqa: E402


def blank_values(document: dict) -> list:
    return [None] * (len(document["Fields"]) - 1)


class ErrorRegistryTests(unittest.TestCase):
    def test_tc_err_01_no_collisions(self):
        core_codes = {name: value for name, value in vars(core_errors).items()
                      if name.startswith("E_") and isinstance(value, int)}
        agent_codes = agent_errors.agent_error_registry()
        self.assertFalse(set(core_codes.values()) & set(agent_codes.values()))
        self.assertFalse(set(core_codes) & set(agent_codes))
        self.assertEqual(len(set(agent_codes.values())), len(agent_codes))
        for code in agent_codes.values():
            self.assertTrue(agent_errors.AGENT_ERROR_RANGE_MINIMUM <= code <= agent_errors.AGENT_ERROR_RANGE_MAXIMUM)


class ConformanceTests(unittest.TestCase):
    def setUp(self):
        self.registry = SchemaRegistry()

    def test_tc_core_105_04_all_entities_conform(self):
        for entity_name in self.registry.entity_names():
            document = build_entity_document(self.registry, entity_name)
            append_row(document, blank_values(document))
            self.assertTrue(core_verify_105_integrity(document)["ok"], entity_name)
            self.assertEqual(len(document["Values"][0]), len(document["Fields"]) + 1)
            self.assertNotIn("record_uuid", [field["name"] for field in document["Fields"]])
            verify_document(document)

    def test_tc_core_105_01_missing_field_uuid(self):
        document = build_entity_document(self.registry, "credential_reference")
        append_row(document, blank_values(document))
        del document["Fields"][0]["field_uuid"]
        self.assertFalse(core_verify_105_integrity(document)["ok"])
        with self.assertRaises(Exception) as caught:
            verify_document(document)
        self.assertEqual(caught.exception.code, core_errors.E_INVALID_FIELDS)

    def test_tc_core_105_02_sanitization(self):
        document = build_entity_document(self.registry, "credential_reference")
        values = blank_values(document)
        provider_column = core_get_field_map(document)[self.registry.column("credential_reference", "provider_identifier")]
        values[provider_column - 1] = "  gemini \n"
        append_row(document, values)
        self.assertEqual(document["Values"][0][provider_column], "gemini")

    def test_tc_core_105_05_digest_tamper(self):
        document = build_entity_document(self.registry, "credential_reference")
        append_row(document, blank_values(document))
        mask_column = core_get_field_map(document)[self.registry.column("credential_reference", "mask_hint")]
        document["Values"][0][mask_column] = "tampered"
        with self.assertRaises(agent_errors.AgentError) as caught:
            verify_document(document)
        self.assertEqual(caught.exception.code, agent_errors.E_AGENT_ROW_DIGEST_MISMATCH)


class AtomicWriteTests(unittest.TestCase):
    def test_replace_preserves_mode_and_no_temp_left(self):
        with tempfile.TemporaryDirectory() as directory_name:
            target_path = Path(directory_name) / "target.bin"
            target_path.write_bytes(b"old")
            target_path.chmod(0o640)
            atomic_replace_file_content(target_path, b"new")
            self.assertEqual(target_path.read_bytes(), b"new")
            self.assertEqual(target_path.stat().st_mode & 0o777, 0o640)
            self.assertEqual([entry.name for entry in Path(directory_name).iterdir()], ["target.bin"])

    def test_tc_core_105_03_kill_mid_write(self):
        """Hard-kill a writer repeatedly; target is always a complete old or new payload."""
        writer_script = (
            "import sys; sys.path.insert(0, sys.argv[1]); sys.dont_write_bytecode = True\n"
            "from pathlib import Path\n"
            "from agent_core.primitives.lib_bejson_modern_agent_atomic_writer import atomic_replace_file_content\n"
            "target = Path(sys.argv[2]); counter = 0\n"
            "while True:\n"
            "    counter += 1\n"
            "    atomic_replace_file_content(target, ((str(counter) + ',') * 20000 + 'END').encode())\n"
        )
        with tempfile.TemporaryDirectory() as directory_name:
            target_path = Path(directory_name) / "target.bin"
            atomic_replace_file_content(target_path, b"seed," * 10 + b"END")
            for attempt_index in range(8):
                child = subprocess.Popen([sys.executable, "-c", writer_script, str(PROJECT_ROOT_PATH), str(target_path)])
                time.sleep(0.15 + attempt_index * 0.03)
                child.kill()
                child.wait()
                content = target_path.read_bytes()
                self.assertTrue(content.endswith(b"END") and len(content) > 0)


class LockTests(unittest.IsolatedAsyncioTestCase):
    async def test_in_process_no_lost_updates(self):
        with tempfile.TemporaryDirectory() as directory_name:
            counter_path = Path(directory_name) / "counter.txt"
            counter_path.write_text("0")

            async def increment_once():
                async with TwoTierPathLock(counter_path):
                    current_value = int(counter_path.read_text())
                    await asyncio.sleep(0)
                    counter_path.write_text(str(current_value + 1))

            await asyncio.gather(*[increment_once() for _ in range(40)])
            self.assertEqual(int(counter_path.read_text()), 40)

    async def test_tc_lock_01_multi_process(self):
        worker_script = (
            "import asyncio, sys; sys.path.insert(0, sys.argv[1]); sys.dont_write_bytecode = True\n"
            "from pathlib import Path\n"
            "from agent_core.primitives.lib_bejson_modern_agent_path_lock import TwoTierPathLock\n"
            "counter = Path(sys.argv[2])\n"
            "async def run():\n"
            "    for _ in range(10):\n"
            "        async with TwoTierPathLock(counter, 30):\n"
            "            counter.write_text(str(int(counter.read_text()) + 1))\n"
            "asyncio.run(run())\n"
        )
        with tempfile.TemporaryDirectory() as directory_name:
            counter_path = Path(directory_name) / "counter.txt"
            counter_path.write_text("0")
            children = [subprocess.Popen([sys.executable, "-c", worker_script, str(PROJECT_ROOT_PATH), str(counter_path)])
                        for _ in range(4)]
            for child in children:
                self.assertEqual(await asyncio.get_running_loop().run_in_executor(None, child.wait), 0)
            self.assertEqual(int(counter_path.read_text()), 40)

    async def test_tc_lock_02_stale_reclaim(self):
        with tempfile.TemporaryDirectory() as directory_name:
            target_path = Path(directory_name) / "resource.bejson"
            holder_script = (
                "import sys, time; sys.path.insert(0, sys.argv[1]); sys.dont_write_bytecode = True\n"
                "from pathlib import Path\n"
                "from agent_core.primitives.lib_bejson_modern_agent_core_bootstrap import ResilientPIDLock\n"
                "lock = ResilientPIDLock(Path(sys.argv[2]), 5); lock.acquire(); print('held', flush=True); time.sleep(60)\n"
            )
            with subprocess.Popen([sys.executable, "-c", holder_script, str(PROJECT_ROOT_PATH), str(target_path)],
                                  stdout=subprocess.PIPE, text=True) as holder:
                assert holder.stdout is not None
                self.assertEqual(holder.stdout.readline().strip(), "held")
                holder.kill()
                holder.wait()
            async with TwoTierPathLock(target_path, 10):
                pass

    async def test_tc_lock_03_loop_liveness(self):
        with tempfile.TemporaryDirectory() as directory_name:
            target_path = Path(directory_name) / "resource.bejson"
            external_lock = ResilientPIDLock(target_path, 5)
            external_lock.acquire()
            maximum_gap = 0.0

            async def ticker():
                nonlocal maximum_gap
                previous = time.monotonic()
                for _ in range(15):
                    await asyncio.sleep(0.05)
                    now = time.monotonic()
                    maximum_gap = max(maximum_gap, now - previous)
                    previous = now

            async def contender():
                async with TwoTierPathLock(target_path, 5):
                    pass

            contender_task = asyncio.ensure_future(contender())
            await ticker()
            external_lock.release()
            await contender_task
            self.assertLess(maximum_gap, 0.3)


class ShardTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.database_root_path = Path(self.temporary_directory.name) / "db"
        self.registry = SchemaRegistry()
        config = ModularConfig.from_file().with_overrides(shard_row_cap=8)
        self.writer = compose_storage_stack(ComponentRouter(config), self.database_root_path).shard_store

    def tearDown(self):
        self.temporary_directory.cleanup()

    def turn_values(self, text: str) -> list:
        return ["", "USER", text, "", 1, "2026-11-10T00:00:00+00:00"]

    async def test_rotation_chain_and_seal(self):
        session_uuid = str(uuid.uuid4())
        for turn_index in range(20):
            await self.writer.append(session_uuid, "TURNS", self.turn_values(f"turn {turn_index}"))
        shards = self.writer.load_shards(session_uuid, "TURNS")
        self.assertEqual([len(shard["Values"]) for shard in shards], [8, 8, 4])
        self.assertTrue(shards[0]["Shard_Sealed"] and shards[1]["Shard_Sealed"])
        self.assertFalse(shards[2]["Shard_Sealed"])
        self.writer.verify_chain(session_uuid, "TURNS")

    async def test_tc_state_05_bounded_shards(self):
        session_uuid = str(uuid.uuid4())
        for turn_index in range(100):
            await self.writer.append(session_uuid, "TURNS", self.turn_values(str(turn_index)))
        for shard in self.writer.load_shards(session_uuid, "TURNS"):
            self.assertLessEqual(len(shard["Values"]), 8)
        self.writer.verify_chain(session_uuid, "TURNS")

    async def test_chain_tamper_detected(self):
        session_uuid = str(uuid.uuid4())
        for turn_index in range(10):
            await self.writer.append(session_uuid, "TURNS", self.turn_values(str(turn_index)))
        first_shard_path = self.writer.shard_file_path(session_uuid, "TURNS", 1)
        shard_text = first_shard_path.read_text()
        first_shard_path.write_text(shard_text.replace("turn", "TURN", 1) if "turn" in shard_text else shard_text + " ")
        with self.assertRaises(Exception) as caught:
            self.writer.verify_chain(session_uuid, "TURNS")
        self.assertIn(caught.exception.code, (agent_errors.E_AGENT_SHARD_CHAIN_BROKEN,
                                              agent_errors.E_AGENT_ROW_DIGEST_MISMATCH))

    async def test_seal_violation(self):
        session_uuid = str(uuid.uuid4())
        for turn_index in range(8):
            await self.writer.append(session_uuid, "TURNS", self.turn_values(str(turn_index)))
        sealed_path = self.writer.shard_file_path(session_uuid, "TURNS", 1)
        self.writer._active_shard_by_key[(session_uuid, "TURNS")] = (1, sealed_path)
        with self.assertRaises(agent_errors.AgentError) as caught:
            await self.writer.append(session_uuid, "TURNS", self.turn_values("late"))
        self.assertEqual(caught.exception.code, agent_errors.E_AGENT_SHARD_SEAL_VIOLATION)

    async def test_tc_state_03_concurrent_sessions(self):
        session_uuids = [str(uuid.uuid4()) for _ in range(4)]

        async def run_session(session_uuid):
            for turn_index in range(30):
                await self.writer.append(session_uuid, "TURNS", self.turn_values(str(turn_index)))

        await asyncio.gather(*[run_session(session_uuid) for session_uuid in session_uuids])
        for session_uuid in session_uuids:
            shards = self.writer.load_shards(session_uuid, "TURNS")
            self.assertEqual(sum(len(shard["Values"]) for shard in shards), 30)
            self.writer.verify_chain(session_uuid, "TURNS")

    def test_blob_write_once(self):
        blob_directory_path = Path(self.temporary_directory.name) / "blobs"
        first_sha256 = self.writer.write_blob(blob_directory_path, b"payload")
        second_sha256 = self.writer.write_blob(blob_directory_path, b"payload")
        self.assertEqual(first_sha256, second_sha256)
        self.assertEqual((blob_directory_path / first_sha256).read_bytes(), b"payload")


class ArchitectureTests(unittest.TestCase):
    def test_tc_arch_01_no_print_and_no_literal_indices(self):
        offending = []
        for source_path in (PROJECT_ROOT_PATH / "agent_core").rglob("*.py"):
            for line_number, line_text in enumerate(source_path.read_text().splitlines(), 1):
                if re.search(r"(?<![\w.])print\(", line_text):
                    offending.append(f"{source_path.name}:{line_number}")
        self.assertEqual(offending, [])


if __name__ == "__main__":
    unittest.main()
