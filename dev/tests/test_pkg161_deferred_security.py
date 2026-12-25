# Domains: [global, python, security, testing]
"""
test_pkg161_deferred_security.py | Regression tests for V10110-PKG161 deferred security hardening | 10110 | 2026-12-24 | Elton Boehnen - boehnenelton2024@gmail.com - boehnenelton2024.pages.dev - github.com/boehnenelton | 4f2a9c18-6e31-4b75-8d02-9a5c7e1b3f44
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import flask_wrapper
from agent_core.action.lib_bejson_modern_agent_hook_runner import BejsonHookRunner
from agent_core.autonomous.lib_bejson_modern_agent_verifier_judge import StaticVerificationGate
from agent_core.hud.lib_bejson_modern_agent_slash_session_ops import _export_session_transcript
from agent_core.lib_bejson_modern_agent_errors import AgentError
from agent_core.spi.lib_bejson_modern_agent_interfaces import ProviderMessage


class Pkg161DeferredSecurityTests(unittest.TestCase):
    def test_01_flask_main_refuses_tokenless_start_without_explicit_flag(self) -> None:
        with mock.patch.dict(os.environ, {"MODERN_AGENT_API_TOKEN": ""}, clear=False):
            rc = flask_wrapper.main(["--port", "5059"])
        self.assertEqual(rc, 2)

    def test_02_static_verification_gate_blocks_denied_and_escaping_commands(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td).resolve()
            gate = StaticVerificationGate(
                workspace_root=ws,
                commands=["sudo ls", "cat /etc/passwd", "echo hi"],
            )
            res = gate.run()
            self.assertEqual(len(res), 1)
            self.assertFalse(res[0].passed)
            self.assertEqual(res[0].exit_code, 126)
            self.assertIn("deny-list", res[0].stderr)

            gate2 = StaticVerificationGate(workspace_root=ws, commands=["cat /etc/passwd"])
            res2 = gate2.run()
            self.assertEqual(len(res2), 1)
            self.assertFalse(res2[0].passed)
            self.assertEqual(res2[0].exit_code, 126)
            self.assertIn("outside workspace", res2[0].stderr)

    def test_03_hook_runner_strict_mfdb_raises_on_corrupt_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td).resolve()
            bad_manifest = root / "105a.mfdb.bejson"
            bad_manifest.write_text("{corrupt json", encoding="utf-8")
            missing_legacy = root / "hooks.105a.bejson"
            with self.assertRaises(AgentError):
                BejsonHookRunner.from_default(bad_manifest, missing_legacy, strict_mfdb=True)
            # Non-strict preserves fallback behavior
            runner = BejsonHookRunner.from_default(bad_manifest, missing_legacy, strict_mfdb=False)
            self.assertEqual(runner.hooks, ())

    def test_04_transcript_export_redacts_secrets_by_default(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td).resolve()
            secret = "sk-" + "A" * 24
            gh_tok = "ghp_" + "B" * 24
            msgs = [
                ProviderMessage(actor_role_enum="USER", content_text=f"my keys: {secret} and {gh_tok}"),
            ]
            ok_md, _ = _export_session_transcript(ws, "s1", msgs, "md", "out.md")
            self.assertTrue(ok_md)
            md_text = (ws / "exports" / "out.md").read_text(encoding="utf-8")
            self.assertNotIn(secret, md_text)
            self.assertNotIn(gh_tok, md_text)
            self.assertIn("[REDACTED_SECRET]", md_text)

            ok_bj, _ = _export_session_transcript(ws, "s1", msgs, "bejson", "out.105a.bejson")
            self.assertTrue(ok_bj)
            raw_bj = (ws / "exports" / "out.105a.bejson").read_text(encoding="utf-8")
            parsed = json.loads(raw_bj)
            self.assertNotIn(secret, raw_bj)
            self.assertNotIn(gh_tok, raw_bj)
            self.assertIn("[REDACTED_SECRET]", str(parsed["Values"]))


if __name__ == "__main__":
    unittest.main()
