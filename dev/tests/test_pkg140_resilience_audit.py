#!/usr/bin/env python3
# Domains: [global, python, testing]
"""
PKG140 (#07 Error Handling & Resilience Audit) Regression Tests.

Verifies all 7 resilience remediations across agent_core/ and run_agent.py:
  1. Interactions chain state atomic write + warning on corrupt JSON.
  2. Context bubble core necessities atomic write.
  3. VaultCredentialResolver sanitized AgentError on corrupt secureenv_file.json + warning on unreadable definitions.json.
  4. run_agent.main() top-level KeyboardInterrupt (130) & sanitized Exception handler (EXIT_ENVIRONMENT_FAILURE = 20).
  5. MultiSessionOrchestrator._hydrate_messages_from_turns() & MultiSessionManager.list_active_sessions() warning on corrupt shards/sessions.
  6. HudController._on_event() warning on replay ledger append failure.
  7. pull_free_models() HTTPError close() + bounded jittered retry backoff.
"""

from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from agent_core.lib_bejson_modern_agent_errors import (
    AgentError,
    E_AGENT_AUTH_MISSING,
    EXIT_ENVIRONMENT_FAILURE,
)
from agent_core.hud.lib_bejson_modern_agent_hud_controller import HUD_EVENT_SESSION_CREATED
from agent_core.engines.provider.lib_bejson_modern_agent_engine_provider_aicore_interactions import (
    AiCoreInteractionsTransportEngine,
)
from agent_core.provider.lib_bejson_modern_agent_context_bubble import (
    CORE_NECESSITY_FILENAME,
    setup_modern_agent_context_bubble,
)
from agent_core.provider.lib_bejson_modern_agent_credentials import VaultCredentialResolver
from agent_core.provider.lib_bejson_modern_agent_free_models import pull_free_models
from agent_core.event_loop.lib_bejson_modern_agent_event_loop import MultiSessionOrchestrator
from agent_core.session.lib_bejson_modern_agent_session_manager import MultiSessionManager
from agent_core.hud.lib_bejson_modern_agent_hud_controller import HudController
from agent_core.spi.lib_bejson_modern_agent_hud_interfaces import (
    HudEvent,
    HudSnapshot,
    TerminalCapabilities,
)
import run_agent


class Pkg140ResilienceAuditTests(unittest.TestCase):
    def test_01_interactions_chain_state_atomic_write_and_corrupt_warning(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            eng = AiCoreInteractionsTransportEngine.__new__(AiCoreInteractionsTransportEngine)
            eng.model_name = "gemini-3.8-flash"
            eng.session_store_dir = tmp_path

            with mock.patch(
                "agent_core.engines.provider.lib_bejson_modern_agent_engine_provider_aicore_interactions.atomic_replace_file_content"
            ) as mock_atomic:
                eng.save_chain_state("sess-1", {"previous_interaction_id": "int-1", "effective_model": "gemini-3.8-flash", "turn_count": 1})
                mock_atomic.assert_called_once()
                target_arg, payload_arg = mock_atomic.call_args[0]
                self.assertEqual(target_arg.name, "interactions_chain_state.json")
                self.assertIsInstance(payload_arg, bytes)

            logger_name = "agent_core.engines.provider.lib_bejson_modern_agent_engine_provider_aicore_interactions"
            # Corrupt JSON should log a warning and reset cleanly
            corrupt_path = eng._chain_state_path("sess-corrupt")
            corrupt_path.write_text("{not-valid-json", encoding="utf-8")
            with self.assertLogs(logger_name, level="WARNING") as cm:
                state = eng.load_chain_state("sess-corrupt")
            self.assertIsNone(state["previous_interaction_id"])
            self.assertEqual(state["turn_count"], 0)
            self.assertTrue(any("failed to read interactions chain state" in msg for msg in cm.output))

            # Non-dict JSON should also log a warning and reset
            list_path = eng._chain_state_path("sess-list")
            list_path.write_text("[1, 2, 3]", encoding="utf-8")
            with self.assertLogs(logger_name, level="WARNING") as cm2:
                state2 = eng.load_chain_state("sess-list")
            self.assertIsNone(state2["previous_interaction_id"])
            self.assertTrue(any("not a JSON object" in msg for msg in cm2.output))

    def test_02_context_bubble_core_necessities_uses_atomic_writer(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            context_dir = root / "context"
            config_dir = root / "config"
            profiles_dir = root / "profiles"

            with mock.patch(
                "agent_core.provider.lib_bejson_modern_agent_context_bubble.atomic_replace_file_content"
            ) as mock_atomic:
                setup_modern_agent_context_bubble(
                    context_dir=context_dir,
                    config_dir=config_dir,
                    profiles_dir=profiles_dir,
                )
                mock_atomic.assert_called_once()
                target_arg, payload_arg = mock_atomic.call_args[0]
                self.assertEqual(target_arg.name, CORE_NECESSITY_FILENAME)
                self.assertIsInstance(payload_arg, bytes)

    def test_03_credentials_sanitizes_corrupt_vault_and_warns_on_bad_definitions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            corrupt_vault = root / "secureenv_file.json"
            secret_marker = "SUPER_SECRET_LEAK_MARKER_XYZ987"
            corrupt_vault.write_text(f'{{"broken": "{secret_marker}', encoding="utf-8")

            resolver = VaultCredentialResolver(
                key_reference="GEMINI_API_KEY",
                header_name="x-goog-api-key",
                secureenv_path=corrupt_vault,
            )
            with self.assertLogs("modern_agent.provider.credentials", level="WARNING") as cm:
                with self.assertRaises(AgentError) as ctx:
                    resolver.resolve()
            self.assertEqual(ctx.exception.code, E_AGENT_AUTH_MISSING)
            self.assertNotIn(secret_marker, str(ctx.exception))
            self.assertTrue(any("failed to load secureenv store" in msg for msg in cm.output))

            # Unreadable definitions.json candidate should log warning and continue
            bad_defs = root / "definitions.json"
            bad_defs.write_text("{corrupt-defs", encoding="utf-8")
            resolver2 = VaultCredentialResolver(
                key_reference="GEMINI_API_KEY",
                header_name="x-goog-api-key",
                secureenv_path=None,
            )
            with mock.patch.object(resolver2, "_locate_definitions_candidates", return_value=[bad_defs]), \
                 mock.patch("agent_core.provider.lib_bejson_modern_agent_credentials.core_load_file", side_effect=OSError("permission denied")), \
                 mock.patch.dict("os.environ", {"SECUREENV_FILE": ""}, clear=False), \
                 mock.patch("agent_core.provider.lib_bejson_modern_agent_credentials._candidate_env_roots", return_value=[]):
                with self.assertLogs("modern_agent.provider.credentials", level="WARNING") as cm2:
                    found = resolver2._locate_secureenv_path()
            self.assertIsNone(found)
            self.assertTrue(any("skipping unreadable definitions candidate" in msg for msg in cm2.output))

    def test_04_run_agent_main_catches_unexpected_error_and_keyboard_interrupt(self) -> None:
        fake_config = SimpleNamespace(
            data_directory=Path("/tmp"),
            config_file=Path("/tmp/config.json"),
        )
        with mock.patch.object(run_agent.ModularConfig, "from_file", return_value=fake_config), \
             mock.patch.object(run_agent, "run_conversation", side_effect=RuntimeError("internal secret path /etc/foo")):
            buf = io.StringIO()
            with self.assertLogs("modern_agent.run", level="ERROR") as cm, \
                 mock.patch("sys.stdout", buf):
                rc = run_agent.main(["--prompt", "hello"])
            self.assertEqual(rc, EXIT_ENVIRONMENT_FAILURE)
            out = buf.getvalue()
            self.assertIn("Unexpected internal error (RuntimeError)", out)
            self.assertNotIn("Traceback", out)
            self.assertNotIn("/etc/foo", out)
            self.assertTrue(any("unhandled runtime error in run_agent.main" in msg for msg in cm.output))

        with mock.patch.object(run_agent.ModularConfig, "from_file", return_value=fake_config), \
             mock.patch.object(run_agent, "run_conversation", side_effect=KeyboardInterrupt()):
            buf2 = io.StringIO()
            with mock.patch("sys.stdout", buf2):
                rc2 = run_agent.main(["--prompt", "hello"])
            self.assertEqual(rc2, 130)
            self.assertIn("Interrupted.", buf2.getvalue())

    def test_05_corrupt_turns_shard_and_registry_session_log_warnings(self) -> None:
        # 5a: MultiSessionOrchestrator._hydrate_messages_from_turns
        loop = MultiSessionOrchestrator.__new__(MultiSessionOrchestrator)
        failing_shard_store = SimpleNamespace(
            load_shards=mock.Mock(side_effect=OSError("disk read failed"))
        )
        loop.session_manager = SimpleNamespace(
            hydrate_messages=mock.Mock(side_effect=NotImplementedError()),
            shard_store=failing_shard_store,
        )
        with self.assertLogs("modern_agent.orchestrator", level="WARNING") as cm:
            msgs = loop._hydrate_messages_from_turns("sess-broken")
        self.assertEqual(msgs, [])
        self.assertTrue(any("failed to load TURNS shards" in msg for msg in cm.output))

        # 5b: MultiSessionManager.list_active_sessions
        mgr = MultiSessionManager.__new__(MultiSessionManager)
        with tempfile.TemporaryDirectory() as tmp:
            reg_path = Path(tmp) / "sessions.105.bejson"
            reg_path.write_text("{}", encoding="utf-8")
            mgr.session_registry_path = reg_path
            mgr._load_registry_document = mock.Mock(return_value={"Values": [["bad-uuid-1"]]})
            mgr.get_session = mock.Mock(side_effect=AgentError("corrupt session row", E_AGENT_AUTH_MISSING))
            with self.assertLogs("modern_agent.session", level="WARNING") as cm2:
                sessions = mgr.list_active_sessions()
            self.assertEqual(sessions, [])
            self.assertTrue(any("skipping unreadable session bad-uuid-1" in msg for msg in cm2.output))

    def test_06_hud_controller_logs_warning_on_replay_ledger_failure(self) -> None:
        ctrl = HudController.__new__(HudController)
        ctrl.snapshot = HudSnapshot(version_tag="test", viewport_mode="compact", capabilities=SimpleNamespace(cols=80, rows=24), active_session_uuid="", known_session_uuids=())
        ctrl.slot_registry = None
        ctrl.bridge = None
        ctrl.replay_ledger = SimpleNamespace(
            append_event=mock.Mock(side_effect=OSError("ledger full"))
        )
        ctrl.scheduler = SimpleNamespace(maybe_render=mock.Mock())
        ctrl.renderer = SimpleNamespace()

        evt = HudEvent(event_type=HUD_EVENT_SESSION_CREATED, ts_monotonic=1.0, ts_utc="2026-12-20T00:00:00Z", event_seq=1, session_uuid="s-1", tier_origin="test", payload={"session_uuid": "s-1"})
        with self.assertLogs("modern_agent.hud.controller", level="WARNING") as cm:
            ctrl._on_event(evt)
        self.assertTrue(any("hud replay ledger append failed" in msg for msg in cm.output))
        ctrl.scheduler.maybe_render.assert_called_once()

    def test_07_pull_free_models_closes_http_error_and_applies_jittered_backoff(self) -> None:
        closed_flags = []

        class _TrackableHTTPError(urllib.error.HTTPError):
            def close(self) -> None:
                closed_flags.append(True)
                super().close()

        attempts = {"count": 0}
        valid_payload = json.dumps({
            "data": [
                {
                    "id": "openrouter/free-model",
                    "name": "Free Model",
                    "context_length": 8192,
                    "pricing": {"prompt": "0", "completion": "0"},
                }
            ]
        }).encode("utf-8")

        def flaky_fetcher(url: str, timeout: float) -> bytes:
            attempts["count"] += 1
            if attempts["count"] == 1:
                raise _TrackableHTTPError(url, 503, "Service Unavailable", {}, io.BytesIO(b"busy"))
            return valid_payload

        sleeps = []
        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "free_models.105a.bejson"
            with mock.patch("agent_core.provider.lib_bejson_modern_agent_free_models.time.sleep", side_effect=sleeps.append), \
                 mock.patch("agent_core.provider.lib_bejson_modern_agent_free_models.random.uniform", return_value=0.05):
                result = pull_free_models(
                    output_path=out_path,
                    fetcher=flaky_fetcher,
                    max_attempts=3,
                    backoff_seconds=0.2,
                )
            self.assertEqual(result["free_count"], 1)
            self.assertTrue(out_path.is_file())
            self.assertEqual(closed_flags, [True])
            self.assertEqual(len(sleeps), 1)
            self.assertAlmostEqual(sleeps[0], 0.25, places=6)


if __name__ == "__main__":
    unittest.main()
