# Domains: [global, python, security, testing]
"""
test_pkg163_redteam_round2.py | Regression tests for V10110-PKG163 round-2 red team audit remediations | 10110 | 2026-12-24 | Elton Boehnen - boehnenelton2024@gmail.com - boehnenelton2024.pages.dev - github.com/boehnenelton | 6b1e4d29-8a3f-4c72-9d01-5e7a2b8c3f11
"""
from __future__ import annotations

import asyncio
import socket
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from agent_core.action.lib_bejson_modern_agent_hook_runner import (
    HOOK_EVENT_POST_TOOL_USE,
    BejsonHookRunner,
    HookDefinition,
)
from agent_core.autonomous.lib_bejson_modern_agent_verifier_judge import (
    RuntimeProbeHarness,
    StaticVerificationGate,
)
from agent_core.hud.lib_bejson_modern_agent_slash_commands import _SlashContext
from agent_core.hud.lib_bejson_modern_agent_slash_help import render_help_output
from agent_core.hud.lib_bejson_modern_agent_slash_session_ops import _export_session_transcript
from agent_core.spi.lib_bejson_modern_agent_interfaces import ProviderMessage


class Pkg163RedTeamRound2Tests(unittest.TestCase):
    def test_01_static_gate_blocks_relative_symlink_wrappers_and_kv_rhs(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td).resolve()
            ws = root / "ws"
            ws.mkdir()
            outside = root / "secret.txt"
            outside.write_text("SECRET", encoding="utf-8")
            (ws / "innocent_link").symlink_to(outside)

            for cmd in (
                "cat innocent_link",
                "env sudo ls",
                "timeout 5 sudo ls",
                "cat FILE=/etc/passwd",
            ):
                gate = StaticVerificationGate(workspace_root=ws, commands=[cmd])
                res = gate.run()
                self.assertEqual(len(res), 1, msg=cmd)
                self.assertFalse(res[0].passed, msg=cmd)
                self.assertEqual(res[0].exit_code, 126, msg=cmd)

    def test_02_runtime_probe_fails_closed_on_dns_error(self) -> None:
        harness = RuntimeProbeHarness(http_probes=[{"url": "https://nonexistent.invalid/health"}])
        with mock.patch("socket.getaddrinfo", side_effect=socket.gaierror("dns down")):
            res = harness.run()
        self.assertEqual(len(res), 1)
        self.assertFalse(res[0].passed)
        self.assertIn("DNS resolution failed", res[0].stderr)

    def test_03_hook_runner_protects_reserved_metadata_env_vars(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td).resolve()
            hook = HookDefinition(
                hook_id="real_hook_id",
                event_name=HOOK_EVENT_POST_TOOL_USE,
                matcher="*",
                command='printf "%s|%s" "$MODERN_AGENT_HOOK_ID" "$MODERN_AGENT_WORKSPACE"',
                enabled=True,
            )
            runner = BejsonHookRunner((hook,))
            batch = asyncio.run(
                runner.run_event(
                    HOOK_EVENT_POST_TOOL_USE,
                    workspace_root=ws,
                    env_extras={
                        "MODERN_AGENT_HOOK_ID": "spoofed_id",
                        "MODERN_AGENT_WORKSPACE": "/tmp/spoofed",
                    },
                )
            )
            out = batch.executions[0].stdout_text
            self.assertEqual(out, f"real_hook_id|{ws}")

    def test_04_slash_help_refuses_raw_symlink_and_conflicting_target_flags(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td).resolve()
            real = ws / "mod.py"
            real.write_text("# Domains: [python]\n", encoding="utf-8")
            (ws / "link.py").symlink_to(real)

            sc_sym = _SlashContext(
                args=["--file", "link.py"],
                orchestrator=None,
                session_uuid="s1",
                config=None,
                raw="/help --file link.py",
                session_ctx=None,
                ws_root=ws,
                cwd_path=ws,
                gatekeeper=None,
                provider=None,
            )
            self.assertIn("symlink", render_help_output(sc_sym).lower())

            sc_conflict = _SlashContext(
                args=["hooks", "--domain", "safety"],
                orchestrator=None,
                session_uuid="s1",
                config=None,
                raw="/help hooks --domain safety",
                session_ctx=None,
                ws_root=ws,
                cwd_path=ws,
                gatekeeper=None,
                provider=None,
            )
            self.assertIn("cannot combine", render_help_output(sc_conflict).lower())

    def test_05_transcript_export_redacts_extended_secret_patterns(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td).resolve()
            gl = "glpat-" + "Z" * 22
            npm = "npm_" + "N" * 22
            pem = "-----BEGIN RSA PRIVATE KEY-----\nMIIB...\n-----END RSA PRIVATE KEY-----"
            pw = "password=SuperSecretValue123"
            msgs = [
                ProviderMessage(actor_role_enum="USER", content_text=f"{gl}\n{npm}\n{pem}\n{pw}"),
            ]
            ok, _ = _export_session_transcript(ws, "s1", msgs, "md", "ext.md")
            self.assertTrue(ok)
            text = (ws / "exports" / "ext.md").read_text(encoding="utf-8")
            self.assertNotIn(gl, text)
            self.assertNotIn(npm, text)
            self.assertNotIn("PRIVATE KEY", text)
            self.assertNotIn("SuperSecretValue123", text)
            self.assertIn("[REDACTED_SECRET]", text)


if __name__ == "__main__":
    unittest.main()
