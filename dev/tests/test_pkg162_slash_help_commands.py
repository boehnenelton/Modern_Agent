# Domains: [global, python, hud, testing]
"""
test_pkg162_slash_help_commands.py | Regression tests for /commands and flag-aware /help (--domain, --flag, --file, --search, --examples) | 10110 | 2026-12-24 | Elton Boehnen - boehnenelton2024@gmail.com - boehnenelton2024.pages.dev - github.com/boehnenelton | 3a7c8d12-5e90-4b21-8f4a-1d9c6e2b7a55
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from agent_core.hud.lib_bejson_modern_agent_slash_commands import (
    execute_operator_slash_action,
    parse_operator_slash_command,
)


class Pkg162SlashHelpCommandsTests(unittest.TestCase):
    def test_01_parse_commands_and_help_flags(self) -> None:
        parsed_cmds = parse_operator_slash_command("/commands --domain safety")
        self.assertIsNotNone(parsed_cmds)
        assert parsed_cmds is not None
        self.assertEqual(parsed_cmds.command_type, "slash_action")
        self.assertEqual(parsed_cmds.payload["name"], "commands")
        self.assertEqual(parsed_cmds.payload["args"], ["--domain", "safety"])

        parsed_help = parse_operator_slash_command("/help --domain bejson --examples")
        self.assertIsNotNone(parsed_help)
        assert parsed_help is not None
        self.assertEqual(parsed_help.payload["name"], "help")
        self.assertEqual(parsed_help.payload["args"], ["--domain", "bejson", "--examples"])

    def test_02_help_detail_domain_flag_search_examples(self) -> None:
        default_out = execute_operator_slash_action("help", [])
        self.assertIn("--domain", default_out)
        self.assertIn("/commands", default_out)

        detail_out = execute_operator_slash_action("help", ["hooks"])
        self.assertIn("/hooks [domain=governance]", detail_out)
        self.assertIn("config/hooks/105a.mfdb.bejson", detail_out)

        dom_out = execute_operator_slash_action("help", ["--domain", "governance"])
        self.assertIn("/hooks", dom_out)
        self.assertIn("/domains", dom_out)
        self.assertNotIn("/grep", dom_out)

        flag_out = execute_operator_slash_action("help", ["--flag", "-F"])
        self.assertIn("/grep", flag_out)
        self.assertNotIn("/hooks", flag_out)

        search_out = execute_operator_slash_action("help", ["--search", "rollback"])
        self.assertIn("/rollback", search_out)
        self.assertIn("/checkpoint", search_out)

        ex_out = execute_operator_slash_action("help", ["--domain", "bejson", "--examples"])
        self.assertIn("ex:", ex_out)
        self.assertIn("/validate", ex_out)

    def test_03_help_file_reads_header_and_blocks_escape(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td).resolve()
            ws = root / "ws"
            ws.mkdir()
            sample = ws / "data_mod.py"
            sample.write_text("# Domains: [python, bejson105]\n", encoding="utf-8")

            class _StubOrch:
                def __init__(self, workspace: Path) -> None:
                    self._ws = workspace

            # Verify confinement rejection
            out_escape = execute_operator_slash_action("help", ["--file", "../../etc/passwd"])
            self.assertIn("denied", out_escape.lower())

            # Verify existing repo file header detection
            out_repo = execute_operator_slash_action("help", ["--file", "flask_wrapper.py"])
            self.assertIn("file=flask_wrapper.py", out_repo)
            self.assertIn("security", out_repo)

    def test_04_commands_grouped_domain_and_flat(self) -> None:
        grouped = execute_operator_slash_action("commands", [])
        self.assertIn("[core]", grouped)
        self.assertIn("[governance]", grouped)
        self.assertIn("[bejson]", grouped)

        filtered = execute_operator_slash_action("commands", ["--domain", "bejson"])
        self.assertIn("/validate", filtered)
        self.assertIn("/checklist", filtered)
        self.assertNotIn("/grep", filtered)

        flat = execute_operator_slash_action("commands", ["--domain", "hud", "--flat"])
        self.assertEqual(flat.strip(), "/hud")

        bad = execute_operator_slash_action("commands", ["--bogus"])
        self.assertIn("unknown option", bad.lower())


if __name__ == "__main__":
    unittest.main()
