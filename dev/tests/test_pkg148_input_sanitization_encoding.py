# Domains: [global, python, testing]
"""
test_pkg148_input_sanitization_encoding.py | Verification suite for PKG148 input sanitization & output encoding remediations: URL scheme allowlist, Flask workspace_root confinement, X-Request-ID allowlist + security headers, Markdown export dynamic fencing, and launcher ANSI stripping | 10110 | 2026-12-21 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | 7c5a3e18-4b92-4d60-8f13-9a2e4c7b5d81
"""
from __future__ import annotations

import tempfile
import unittest
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List

import advanced_launcher
import flask_wrapper
from agent_core.autonomous.lib_bejson_modern_agent_verifier_judge import RuntimeProbeHarness
from agent_core.hud.lib_bejson_modern_agent_slash_commands import _export_session_transcript
from agent_core.service.lib_bejson_modern_agent_engine_service import ModernAgentEngineService
from agent_core.spi.lib_bejson_modern_agent_interfaces import (
    ACTOR_ROLE_MODEL,
    ACTOR_ROLE_USER,
    ProviderMessage,
    ToolCallRequest,
)


@dataclass
class _StubSession:
    session_uuid: str
    status: str = "ACTIVE"
    turn_count: int = 0


class _StubSessionMgr:
    def __init__(self) -> None:
        self._s: Dict[str, _StubSession] = {}

    def list_active_sessions(self) -> List[_StubSession]:
        return list(self._s.values())


class _StubOrchestrator:
    def __init__(self) -> None:
        self.session_manager = _StubSessionMgr()

    async def start(self) -> None:
        return None

    async def shutdown(self) -> None:
        return None

    async def open_session(self) -> _StubSession:
        s = _StubSession(session_uuid="sess-sec-1")
        self.session_manager._s[s.session_uuid] = s
        return s


class Pkg148InputSanitizationEncodingTests(unittest.TestCase):
    def test_01_runtime_probe_blocks_non_http_url_schemes(self) -> None:
        harness = RuntimeProbeHarness(
            http_probes=[
                {"url": "file:///etc/passwd"},
                {"url": "ftp://example.com/file"},
                {"url": "javascript:alert(1)"},
                {"url": "http://"},
            ]
        )
        results = harness.run()
        self.assertEqual(len(results), 4)
        for res in results:
            self.assertFalse(res.passed)
            self.assertIn("blocked URL scheme", res.stderr)

    def test_02_flask_security_headers_request_id_allowlist_and_workspace_confinement(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td).resolve()
            outside = root.parent
            svc = ModernAgentEngineService(
                project_root=root,
                orchestrator_factory=lambda: _StubOrchestrator(),
                version_tag="V10110-PKG148",
            )
            svc.start()
            try:
                app = flask_wrapper.create_app(service=svc, auto_start=False, allow_unauthenticated=True)
                client = app.test_client()

                # Invalid X-Request-ID with injection characters must be replaced
                resp = client.get("/api/health", headers={"X-Request-ID": "bad id <script>"})
                self.assertEqual(resp.status_code, 200)
                rid = resp.headers.get("X-Request-ID", "")
                self.assertEqual(len(rid), 12)
                self.assertNotIn("<script>", rid)

                # Security headers present on HTML and JSON responses
                html_resp = client.get("/")
                self.assertEqual(html_resp.headers.get("X-Content-Type-Options"), "nosniff")
                self.assertEqual(html_resp.headers.get("X-Frame-Options"), "DENY")
                self.assertEqual(html_resp.headers.get("Referrer-Policy"), "no-referrer")
                self.assertIn("default-src 'self'", html_resp.headers.get("Content-Security-Policy", ""))

                # workspace_root escaping project_root must return 400
                sid = client.post("/api/sessions").get_json()["session_uuid"]
                bad_ws = client.post(
                    f"/api/sessions/{sid}/autonomous",
                    json={"objective": "Test confinement", "workspace_root": str(outside)},
                )
                self.assertEqual(bad_ws.status_code, 400)
                self.assertIn("escapes allowed project root", bad_ws.get_json()["error"])
            finally:
                svc.stop()

    def test_03_markdown_export_dynamic_fencing_and_backtick_sanitization(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            msgs = [
                ProviderMessage(
                    actor_role_enum=ACTOR_ROLE_USER,
                    content_text="Breakout test:\n~~~\n<script>alert(1)</script>\n~~~",
                ),
                ProviderMessage(
                    actor_role_enum=ACTOR_ROLE_MODEL,
                    content_text="Done",
                    tool_calls=(
                        ToolCallRequest(
                            call_identifier="id`injected\nline",
                            tool_name="read`file",
                            arguments={},
                        ),
                    ),
                ),
            ]
            ok, summary = _export_session_transcript(ws, "sess-1", msgs, "md", "safe_export.md")
            self.assertTrue(ok, summary)
            content = (ws / "exports" / "safe_export.md").read_text(encoding="utf-8")
            # Dynamic fence must be longer than ~~~ (at least ~~~~)
            self.assertIn("~~~~text\nBreakout test:", content)
            self.assertIn("\n~~~~\n", content)
            # Backticks and newlines stripped from tool_call metadata
            self.assertIn("- tool_call: `readfile` (`idinjectedline`)", content)

    def test_04_launcher_strips_ansi_osc_and_c0_control_chars(self) -> None:
        dirty = "\x1b[31mRED\x1b[0m\x1b]0;EvilTitle\x07ok\r\n\x00"
        cleaned = advanced_launcher.sanitize_terminal_text(dirty)
        self.assertEqual(cleaned, "REDok")


if __name__ == "__main__":
    unittest.main()
