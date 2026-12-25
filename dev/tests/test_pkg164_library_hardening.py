# Domains: [global, python, security, testing]
"""
test_pkg164_library_hardening.py | Regression tests for V10110-PKG164 library-first concurrency, leak, bottleneck, and logging fixes | 10110 | 2026-12-24 | Elton Boehnen - boehnenelton2024@gmail.com - boehnenelton2024.pages.dev - github.com/boehnenelton | d61bdb13-f39d-4cb0-892c-f3b88e3d1814
"""
from __future__ import annotations

import logging
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from agent_core.action.lib_bejson_modern_agent_tool_handlers_search import search_workspace_text
from agent_core.hud.lib_bejson_modern_agent_hud_logging_bridge import HudLoggingBridgeHandler
from agent_core.hud.lib_bejson_modern_agent_slash_session_ops import (
    _export_session_transcript,
    _redact_export_text,
)
from agent_core.primitives.lib_bejson_modern_agent_core_bootstrap import (
    bejson_safe_join,
    local_guard_is_public_address,
    local_guard_redact_secrets,
)
from agent_core.provider.lib_bejson_modern_agent_action_tags import _compile_fence_closing_re
from agent_core.spi.lib_bejson_modern_agent_interfaces import ProviderMessage


class _BrokenBus:
    def emit_nowait(self, _evt: object) -> None:
        raise RuntimeError("bus down")


class Pkg164LibraryHardeningTests(unittest.TestCase):
    def test_01_bootstrap_reexports_vendored_guards(self) -> None:
        self.assertFalse(local_guard_is_public_address("127.0.0.1"))
        self.assertFalse(local_guard_is_public_address("10.0.0.5"))
        self.assertTrue(callable(local_guard_redact_secrets))
        with tempfile.TemporaryDirectory() as td:
            root = Path(td).resolve()
            with self.assertRaises(ValueError):
                bejson_safe_join(str(root), "../escape.txt")

    def test_02_export_redacts_quoted_and_unquoted_secrets_without_truncating(self) -> None:
        long_prefix = "x" * 2500
        sample = (
            f"{long_prefix}\n"
            'api_key="supersecret12345"\n'
            "password='mysupersecretpass'\n"
            'secret: "topsecretvalue99"\n'
            "token=abcd1234efgh5678\n"
        )
        redacted = _redact_export_text(sample)
        self.assertGreater(len(redacted), 2400)
        for leak in ("supersecret12345", "mysupersecretpass", "topsecretvalue99", "abcd1234efgh5678"):
            self.assertNotIn(leak, redacted)

    def test_03_export_uses_resilient_pid_lock_and_writes_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td).resolve()
            msgs = [ProviderMessage(actor_role_enum="USER", content_text="hello world")]
            with mock.patch(
                "agent_core.hud.lib_bejson_modern_agent_slash_session_ops.ResilientPIDLock"
            ) as lock_cls:
                lock_inst = lock_cls.return_value
                lock_inst.acquire.return_value = True
                ok, _ = _export_session_transcript(ws, "s1", msgs, "md", "locked.md")
                self.assertTrue(ok)
                lock_inst.acquire.assert_called_once()
                lock_inst.release.assert_called_once()

    def test_04_logging_bridge_tracks_drops_and_calls_handle_error(self) -> None:
        handler = HudLoggingBridgeHandler(bus=_BrokenBus())
        rec = logging.LogRecord("t", logging.WARNING, __file__, 1, "msg", (), None)
        with mock.patch.object(handler, "handleError") as he:
            handler.emit(rec)
            he.assert_called_once_with(rec)
        self.assertEqual(handler.dropped_count, 1)

    def test_05_search_prunes_skipped_dirs_and_fence_regex_cached(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td).resolve()
            (ws / ".git").mkdir()
            (ws / ".git" / "ignored.txt").write_text("NEEDLE_XYZ", encoding="utf-8")
            (ws / "good.txt").write_text("NEEDLE_XYZ", encoding="utf-8")
            ok, out = search_workspace_text(ws, ws, "NEEDLE_XYZ", ".")
            self.assertTrue(ok)
            self.assertIn("good.txt", out)
            self.assertNotIn(".git", out)
        r1 = _compile_fence_closing_re("`", 3)
        r2 = _compile_fence_closing_re("`", 3)
        self.assertIs(r1, r2)


if __name__ == "__main__":
    unittest.main()
