# Domains: [global, python, testing]
"""
test_phase12_constants_and_gates.py | Unit test suite verifying centralized constants, magic number elimination, and configuration gate discriminators | 10107 | 2026-11-23 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
"""
import sys
import unittest
from pathlib import Path

PROJECT_ROOT_PATH = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT_PATH) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT_PATH))

from agent_core.lib_bejson_modern_agent_constants import (
    DEFAULT_CIRCUIT_COOLDOWN_SECONDS,
    DEFAULT_CIRCUIT_FAILURE_THRESHOLD,
    DEFAULT_COMMAND_TIMEOUT_SECONDS,
    DEFAULT_CONFIRMATION_TIMEOUT_SECONDS,
    DEFAULT_INITIAL_BACKOFF_SECONDS,
    DEFAULT_MAX_BACKOFF_SECONDS,
    DEFAULT_MAX_TOOL_ITERATIONS_PER_TURN,
    DEFAULT_PAYLOAD_INLINE_CAP_BYTES,
    DEFAULT_PROBE_BYTE_CAP,
    DEFAULT_PROCESS_GRACE_PERIOD_SECONDS,
    DEFAULT_PROCESS_GROUP_EMPTY_DEADLINE_SECONDS,
    DEFAULT_PROVIDER_AUTH_HEADER_NAME,
    DEFAULT_PROVIDER_BASE_URL,
    DEFAULT_PROVIDER_CREDENTIAL_KEY_REFERENCE,
    DEFAULT_PROVIDER_MAX_RETRIES,
    DEFAULT_PROVIDER_MODEL_NAME,
    DEFAULT_REQUEST_TIMEOUT_SECONDS,
    DEFAULT_SHARD_ROW_CAP,
    DEFAULT_STREAM_DEADLINE_SECONDS,
    DEFAULT_STREAM_LINE_CAP_BYTES,
    DEFAULT_STREAM_NARRATIVE_CAP_BYTES,
    DEFAULT_STREAM_PINNED_CAP_BYTES,
    DISCRIMINATOR_COMPONENT,
    DISCRIMINATOR_EXECUTION,
    DISCRIMINATOR_PROVIDER,
    DISCRIMINATOR_SECURITY,
    DISCRIMINATOR_STORAGE,
    DISCRIMINATOR_SUBSYSTEM,
    GATE_DISCRIMINATOR_FIELD,
    GATE_REGISTRY,
    KNOWN_DISCRIMINATORS,
    RETRYABLE_HTTP_STATUS_CODES,
    get_gate_descriptor,
    get_gates_by_discriminator,
)
from agent_core.primitives.lib_bejson_modern_agent_config import ModularConfig


class ConstantsAndGatesTests(unittest.TestCase):

    def test_constants_integrity(self):
        """Verify baseline values of critical centralized constants."""
        self.assertEqual(DEFAULT_SHARD_ROW_CAP, 256)
        self.assertEqual(DEFAULT_PAYLOAD_INLINE_CAP_BYTES, 65536)
        self.assertEqual(DEFAULT_PROBE_BYTE_CAP, 1048576)
        self.assertEqual(DEFAULT_MAX_TOOL_ITERATIONS_PER_TURN, 16)
        self.assertEqual(DEFAULT_PROVIDER_MAX_RETRIES, 3)
        self.assertEqual(DEFAULT_CONFIRMATION_TIMEOUT_SECONDS, 10.0)
        self.assertEqual(DEFAULT_COMMAND_TIMEOUT_SECONDS, 30.0)
        self.assertEqual(DEFAULT_REQUEST_TIMEOUT_SECONDS, 30.0)
        self.assertEqual(DEFAULT_STREAM_DEADLINE_SECONDS, 300.0)
        self.assertEqual(DEFAULT_PROCESS_GRACE_PERIOD_SECONDS, 1.5)
        self.assertEqual(DEFAULT_PROCESS_GROUP_EMPTY_DEADLINE_SECONDS, 2.0)
        self.assertIn(503, RETRYABLE_HTTP_STATUS_CODES)
        self.assertIn(429, RETRYABLE_HTTP_STATUS_CODES)
        self.assertEqual(GATE_DISCRIMINATOR_FIELD, "discriminator")

    def test_known_discriminators(self):
        """Verify discriminator definitions and set completeness."""
        expected = {
            DISCRIMINATOR_SUBSYSTEM,
            DISCRIMINATOR_COMPONENT,
            DISCRIMINATOR_SECURITY,
            DISCRIMINATOR_PROVIDER,
            DISCRIMINATOR_STORAGE,
            DISCRIMINATOR_EXECUTION,
        }
        self.assertEqual(KNOWN_DISCRIMINATORS, expected)

    def test_gate_registry_coverage(self):
        """Verify all gates in GATE_REGISTRY have valid discriminators and descriptors."""
        self.assertGreaterEqual(len(GATE_REGISTRY), 30)
        for key, desc in GATE_REGISTRY.items():
            self.assertEqual(key, desc.key)
            self.assertIn(desc.discriminator, KNOWN_DISCRIMINATORS)
            self.assertIsInstance(desc.default_enabled, bool)
            self.assertTrue(desc.description)

    def test_get_gates_by_discriminator(self):
        """Verify filtering gate definitions by discriminator category."""
        subsystem_gates = get_gates_by_discriminator(DISCRIMINATOR_SUBSYSTEM)
        self.assertIn("subsystem.storage.enabled", subsystem_gates)
        self.assertIn("subsystem.process.enabled", subsystem_gates)
        self.assertIn("subsystem.session.enabled", subsystem_gates)

        security_gates = get_gates_by_discriminator(DISCRIMINATOR_SECURITY)
        self.assertIn("gate.security.path_confinement_enabled", security_gates)
        self.assertIn("gate.security.denied_commands_guard_enabled", security_gates)
        self.assertIn("process_escapee_sweep_enabled", security_gates)

        storage_gates = get_gates_by_discriminator(DISCRIMINATOR_STORAGE)
        self.assertIn("gate.storage.shard_sealing_enabled", storage_gates)
        self.assertIn("gate.storage.two_tier_locking_enabled", storage_gates)

        with self.assertRaises(ValueError):
            get_gates_by_discriminator("UNKNOWN_CATEGORY")

    def test_modular_config_loading_with_discriminator(self):
        """Verify ModularConfig loads the discriminator column from config.json."""
        config = ModularConfig.from_file()
        self.assertGreaterEqual(len(config._settings), 40)
        self.assertEqual(config.discriminator_for("subsystem.storage.enabled"), DISCRIMINATOR_SUBSYSTEM)
        self.assertEqual(config.discriminator_for("component.storage.sanitizer.enabled"), DISCRIMINATOR_COMPONENT)
        self.assertEqual(config.discriminator_for("gate.security.path_confinement_enabled"), DISCRIMINATOR_SECURITY)
        self.assertEqual(config.discriminator_for("gate.storage.shard_sealing_enabled"), DISCRIMINATOR_STORAGE)
        self.assertEqual(config.discriminator_for("gate.execution.tool_loop_bound_enforced"), DISCRIMINATOR_EXECUTION)

    def test_modular_config_gate_querying(self):
        """Verify gate_enabled and gates_by_discriminator methods."""
        config = ModularConfig.from_file()
        self.assertTrue(config.gate_enabled("subsystem.storage.enabled"))
        self.assertTrue(config.gate_enabled("gate.security.path_confinement_enabled"))
        self.assertFalse(config.gate_enabled("containment_require_namespace_sandbox"))

        # Fallback to GATE_REGISTRY default for unconfigured gate
        self.assertTrue(config.gate_enabled("component.storage.row_digest.enabled"))

        # Fallback to explicit default for completely unknown gate
        self.assertTrue(config.gate_enabled("unknown.gate.test", default=True))
        self.assertFalse(config.gate_enabled("unknown.gate.test", default=False))

        # Query all security gates
        sec_gates = config.gates_by_discriminator(DISCRIMINATOR_SECURITY)
        self.assertIn("gate.security.path_confinement_enabled", sec_gates)
        self.assertTrue(sec_gates["gate.security.path_confinement_enabled"])

    def test_modular_config_overrides_preserves_discriminators(self):
        """Verify overrides update values and preserve discriminators."""
        base_config = ModularConfig.from_file()
        overridden = base_config.with_overrides(
            gate__security__path_confinement_enabled=False,
            shard_row_cap=128,
        )
        self.assertFalse(overridden.gate_enabled("gate.security.path_confinement_enabled"))
        self.assertEqual(overridden.get("shard_row_cap"), 128)
        self.assertEqual(overridden.discriminator_for("gate.security.path_confinement_enabled"), DISCRIMINATOR_SECURITY)


if __name__ == "__main__":
    unittest.main()
