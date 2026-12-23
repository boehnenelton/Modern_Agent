#!/usr/bin/env python3
# Domains: [global, python, testing]
"""Unit tests for V10110-PKG137 operator slash commands:
- #1 /checkpoint <label>
- #5 /export [md|bejson] [filename]
- #8 /compact [keep_turns]
- #9 /grep [-F] <pattern> [path]
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from agent_core.action.lib_bejson_modern_agent_bejson_tools import (
    validate_bejson_file,
)
from agent_core.primitives.lib_bejson_modern_agent_atomic_writer import atomic_replace_file_content
from agent_core.action.lib_bejson_modern_agent_workspace_backup import (
    snapshot_before_write,
)
from agent_core.hud.lib_bejson_modern_agent_slash_commands import (
    execute_operator_slash_action,
    parse_operator_slash_command,
)
from agent_core.spi.lib_bejson_modern_agent_interfaces import (
    ProviderMessage,
    ToolCallRequest,
)


def _make_stub_orchestrator(ws_root: Path, session_uuid: str, messages=None):
    ctx = SimpleNamespace(
        workspace_root_path=ws_root,
        working_directory_path=ws_root,
        expected_version=1,
        environment={},
    )
    sm = SimpleNamespace(get_session=lambda sid: ctx)
    return SimpleNamespace(
        session_manager=sm,
        _session_messages={session_uuid: list(messages or [])},
    )


class TestPkg137SlashFeatures(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.ws = Path(self._tmp.name).resolve()
        self.session_uuid = "sess_pkg137_001"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    # --- Feature #1: /checkpoint <label> ---
    def test_checkpoint_parse_and_create_and_list(self) -> None:
        cmd = parse_operator_slash_command("/checkpoint pre_refactor")
        self.assertIsNotNone(cmd)
        assert cmd is not None
        self.assertEqual(cmd.command_type, "slash_action")
        self.assertEqual(cmd.payload["name"], "checkpoint")
        self.assertEqual(cmd.payload["args"], ["pre_refactor"])

        orch = _make_stub_orchestrator(self.ws, self.session_uuid)

        usage = execute_operator_slash_action(
            "checkpoint", [], orchestrator=orch, session_uuid=self.session_uuid
        )
        self.assertIn("Usage: /checkpoint <label>", usage)

        # Create a tracked file + pre-write backup so checkpoint has a file to record
        target = self.ws / "sample.txt"
        target.write_text("v1\n", encoding="utf-8")
        writer = SimpleNamespace(replace_content=lambda dst, data: atomic_replace_file_content(dst, data))
        snapshot_before_write(self.ws, target, "write_file", writer)
        target.write_text("v2\n", encoding="utf-8")

        out = execute_operator_slash_action(
            "checkpoint",
            ["pre_refactor"],
            orchestrator=orch,
            session_uuid=self.session_uuid,
        )
        self.assertIn("pre_refactor", out)

        listed = execute_operator_slash_action(
            "checkpoints", [], orchestrator=orch, session_uuid=self.session_uuid
        )
        self.assertIn("pre_refactor", listed)

    # --- Feature #5: /export [md|bejson] [filename] ---
    def test_export_markdown_and_bejson_and_path_confinement(self) -> None:
        cmd = parse_operator_slash_command("/export bejson demo_log")
        self.assertIsNotNone(cmd)
        assert cmd is not None
        self.assertEqual(cmd.payload["name"], "export")
        self.assertEqual(cmd.payload["args"], ["bejson", "demo_log"])

        msgs = [
            ProviderMessage(actor_role_enum="USER", content_text="Check config"),
            ProviderMessage(
                actor_role_enum="ASSISTANT",
                content_text="Reading config now.",
                tool_calls=(
                    ToolCallRequest(
                        call_identifier="tc_1",
                        tool_name="read_file",
                        arguments={"path": "config.json"},
                    ),
                ),
            ),
            ProviderMessage(
                actor_role_enum="TOOL",
                content_text="ok",
                tool_result_call_identifier="tc_1",
                tool_result_tool_name="read_file",
            ),
        ]
        orch = _make_stub_orchestrator(self.ws, self.session_uuid, msgs)

        # Markdown export
        md_out = execute_operator_slash_action(
            "export", ["md", "session_note"], orchestrator=orch, session_uuid=self.session_uuid
        )
        self.assertIn("exports/session_note.md", md_out)
        md_file = self.ws / "exports" / "session_note.md"
        self.assertTrue(md_file.is_file())
        md_text = md_file.read_text(encoding="utf-8")
        self.assertIn("Check config", md_text)
        self.assertIn("tool_call: `read_file`", md_text)

        # Strict BEJSON 105a export
        bj_out = execute_operator_slash_action(
            "export", ["bejson", "session_data"], orchestrator=orch, session_uuid=self.session_uuid
        )
        self.assertIn("exports/session_data.105a.bejson", bj_out)
        bj_file = self.ws / "exports" / "session_data.105a.bejson"
        self.assertTrue(bj_file.is_file())
        valid, vmsg = validate_bejson_file(bj_file)
        self.assertTrue(valid, vmsg)
        doc = json.loads(bj_file.read_text(encoding="utf-8"))
        self.assertEqual(doc["Format"], "BEJSON")
        self.assertEqual(doc["Format_Version"], "105a")
        self.assertEqual(len(doc["Values"]), 3)

        # Traversal rejected
        bad_out = execute_operator_slash_action(
            "export", ["md", "../escape.md"], orchestrator=orch, session_uuid=self.session_uuid
        )
        self.assertIn("export denied", bad_out)

        # Bad format rejected
        bad_fmt = execute_operator_slash_action(
            "export", ["xml"], orchestrator=orch, session_uuid=self.session_uuid
        )
        self.assertIn("unsupported format", bad_fmt)

    # --- Feature #8: /compact [keep_turns] ---
    def test_compact_reduces_history_and_preserves_tail(self) -> None:
        cmd = parse_operator_slash_command("/compact 2")
        self.assertIsNotNone(cmd)
        assert cmd is not None
        self.assertEqual(cmd.payload["name"], "compact")
        self.assertEqual(cmd.payload["args"], ["2"])

        msgs = [
            ProviderMessage(
                actor_role_enum="USER" if i % 2 == 0 else "ASSISTANT",
                content_text=f"Message number {i} " + ("x" * 200),
            )
            for i in range(10)
        ]
        orch = _make_stub_orchestrator(self.ws, self.session_uuid, msgs)

        # Invalid keep_turns
        bad = execute_operator_slash_action(
            "compact", ["abc"], orchestrator=orch, session_uuid=self.session_uuid
        )
        self.assertIn("invalid keep_turns", bad)

        # Compact keeping last 2
        res = execute_operator_slash_action(
            "compact", ["2"], orchestrator=orch, session_uuid=self.session_uuid
        )
        self.assertIn("10 -> 3 message(s)", res)
        compacted = orch._session_messages[self.session_uuid]
        self.assertEqual(len(compacted), 3)
        self.assertIn("[COMPACTED CONTEXT SUMMARY", compacted[0].content_text)
        self.assertIn("Message number 8", compacted[1].content_text)
        self.assertIn("Message number 9", compacted[2].content_text)

        # Second compact with keep_tail=4 is a no-op
        noop = execute_operator_slash_action(
            "compact", [], orchestrator=orch, session_uuid=self.session_uuid
        )
        self.assertIn("No compaction needed", noop)

    # --- Feature #9: /grep [-F] <pattern> [path] ---
    def test_grep_regex_literal_and_confinement(self) -> None:
        cmd = parse_operator_slash_command("/grep -F foo.bar src")
        self.assertIsNotNone(cmd)
        assert cmd is not None
        self.assertEqual(cmd.payload["name"], "grep")
        self.assertEqual(cmd.payload["args"], ["-F", "foo.bar", "src"])

        (self.ws / "src").mkdir()
        (self.ws / "src" / "app.py").write_text(
            "alpha = 1\nval = 'foo.bar'\nother = 'fooXbar'\n", encoding="utf-8"
        )
        orch = _make_stub_orchestrator(self.ws, self.session_uuid)

        # Regex matches both foo.bar and fooXbar
        rx_out = execute_operator_slash_action(
            "grep", ["foo.bar", "src"], orchestrator=orch, session_uuid=self.session_uuid
        )
        self.assertIn("src/app.py:2:", rx_out)
        self.assertIn("src/app.py:3:", rx_out)

        # Literal -F matches only foo.bar
        lit_out = execute_operator_slash_action(
            "grep", ["-F", "foo.bar", "src"], orchestrator=orch, session_uuid=self.session_uuid
        )
        self.assertIn("src/app.py:2:", lit_out)
        self.assertNotIn("src/app.py:3:", lit_out)

        # Confinement escape denied
        esc_out = execute_operator_slash_action(
            "grep", ["root", "/etc/passwd"], orchestrator=orch, session_uuid=self.session_uuid
        )
        self.assertIn("grep denied", esc_out)


if __name__ == "__main__":
    unittest.main()
