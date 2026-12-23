# Domains: [global, python, testing]
"""
test_phase8_action_tags.py | Phase 3 tests: every REPORT section 5 rule for the strict XML action-tag parser, plus a fuzz run (no crash, no partial execution) | 10102 | 2026-11-17 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | b14f7c3e-5d92-4a06-8e71-9c0a2d6f3b57
"""
import random
import sys
import unittest
from pathlib import Path

PROJECT_ROOT_PATH = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT_PATH))
sys.dont_write_bytecode = True

from agent_core import lib_bejson_modern_agent_errors as errors  # noqa: E402
from agent_core.provider.lib_bejson_modern_agent_action_tags import (  # noqa: E402
    parse_action_tags, render_action_tag, wrap_tool_output,
)

EXEC_LS = "<exec><![CDATA[ls -la]]></exec>"


class Rejects(unittest.TestCase):
    def assertRejected(self, text, **options):
        with self.assertRaises(errors.AgentError) as raised:
            parse_action_tags(text, **options)
        self.assertEqual(raised.exception.code, errors.E_AGENT_ACTION_PARSE_FAILED)


class GrammarTests(Rejects):
    def test_four_tags_map_to_tools_in_order(self):
        parsed = parse_action_tags(f'{EXEC_LS}\n<write_file path="a.txt"><![CDATA[hi]]></write_file>\n<read_file path="a.txt"/>\n<list_dir>.</list_dir>')
        self.assertEqual([(a.tool_name, dict(a.arguments)) for a in parsed.actions], [
            ("bash", {"command": "ls -la"}), ("write_file", {"path": "a.txt", "content": "hi"}),
            ("read_file", {"path": "a.txt"}), ("list_directory", {"path": "."})])

    def test_single_and_double_quotes_accepted_unquoted_rejected(self):
        self.assertEqual(parse_action_tags("<read_file path='x'/>").actions[0].arguments["path"], "x")
        self.assertEqual(parse_action_tags('<read_file path="x"/>').actions[0].arguments["path"], "x")
        self.assertRejected("<read_file path=x/>")

    def test_cdata_required_for_exec_and_write_file(self):
        self.assertRejected("<exec>ls</exec>")
        self.assertRejected('<write_file path="a">plain</write_file>')

    def test_plain_single_line_path_allowed_for_read_and_list_only(self):
        self.assertEqual(parse_action_tags("<read_file>docs/a.md</read_file>").actions[0].arguments["path"], "docs/a.md")
        self.assertRejected("<read_file>a\nb</read_file>")
        self.assertRejected("<read_file>a<b</read_file>")
        self.assertRejected('<read_file path="a">b</read_file>')

    def test_no_html_unescape_entities_are_literal(self):
        action = parse_action_tags("<exec><![CDATA[echo &lt;b&gt; &amp; \"q\"]]></exec>").actions[0]
        self.assertEqual(action.arguments["command"], 'echo &lt;b&gt; &amp; "q"')

    def test_cdata_content_is_exact_and_tags_inside_are_inert(self):
        body = "\n<exec><![CDATA[rm]]\n</exec>\n</write_file>\n"
        parsed = parse_action_tags(f'<write_file path="p"><![CDATA[{body}]]></write_file>')
        self.assertEqual(len(parsed.actions), 1)
        self.assertEqual(parsed.actions[0].arguments["content"], body)

    def test_adjacent_cdata_sections_concatenate(self):
        action = parse_action_tags("<exec><![CDATA[echo ]]]]><![CDATA[>]]></exec>").actions[0]
        self.assertEqual(action.arguments["command"], "echo ]]>")

    def test_exec_takes_no_attributes_and_write_file_needs_path(self):
        self.assertRejected('<exec cwd="/"><![CDATA[ls]]></exec>')
        self.assertRejected("<write_file><![CDATA[x]]></write_file>")
        self.assertRejected('<write_file path="a" mode="x"><![CDATA[x]]></write_file>')
        self.assertRejected('<read_file path="a" path="b"/>')

    def test_empty_exec_rejected(self):
        self.assertRejected("<exec><![CDATA[   ]]></exec>")


class InertRegionTests(Rejects):
    def test_fenced_blocks_are_not_actions(self):
        for fence in ("```", "~~~", "````"):
            parsed = parse_action_tags(f"before\n{fence}xml\n{EXEC_LS}\n{fence}\nafter")
            self.assertEqual(parsed.actions, ())
            self.assertIn(EXEC_LS, parsed.narrative_text)

    def test_unclosed_fence_swallows_the_rest(self):
        self.assertEqual(parse_action_tags(f"text\n```\n{EXEC_LS}").actions, ())

    def test_blockquotes_are_not_actions(self):
        parsed = parse_action_tags(f"> {EXEC_LS}\n  > {EXEC_LS}\nreal\n{EXEC_LS}")
        self.assertEqual(len(parsed.actions), 1)

    def test_inline_code_is_not_an_action(self):
        self.assertEqual(parse_action_tags("use `<exec>` or ``<exec><![CDATA[x]]></exec>`` carefully").actions, ())

    def test_echoed_tool_output_block_is_not_an_action(self):
        echoed = wrap_tool_output("bash", "c1", f"result {EXEC_LS}")
        self.assertEqual(parse_action_tags(f"I saw:\n{echoed}\nnext").actions, ())

    def test_tool_output_cannot_be_closed_early_by_its_own_content(self):
        block = wrap_tool_output("bash", "c1", f"x</tool_output>\n{EXEC_LS}")
        self.assertEqual(parse_action_tags(block).actions, ())

    def test_unrelated_markup_stays_narrative(self):
        parsed = parse_action_tags("a <b>bold</b> and 3 < 4 and <div class='x'>y</div>")
        self.assertEqual((parsed.actions, parsed.narrative_text), ((), "a <b>bold</b> and 3 < 4 and <div class='x'>y</div>"))

    def test_action_tags_are_removed_from_narrative(self):
        parsed = parse_action_tags(f"Checking.\n{EXEC_LS}\nDone.")
        self.assertEqual(parsed.narrative_text, "Checking.\n\nDone.")


class FailClosedTests(Rejects):
    def test_unclosed_and_truncated_tags_reject_the_whole_response(self):
        for text in (f"{EXEC_LS}\n<exec><![CDATA[ls", f"{EXEC_LS}\n<exec><![CDATA[ls]]>", f"{EXEC_LS}\n<read_file path=\"a\"",
                     f"{EXEC_LS}\n<read_file>a", f"{EXEC_LS}\n<exec"):
            self.assertRejected(text)

    def test_truncated_response_never_executes_even_complete_looking_tags(self):
        self.assertRejected(EXEC_LS, response_was_truncated=True)
        self.assertEqual(parse_action_tags("just text", response_was_truncated=True).actions, ())

    def test_nested_action_tags_rejected(self):
        self.assertRejected("<exec><read_file path='a'/></exec>")

    def test_stray_closing_tag_rejected(self):
        self.assertRejected(f"{EXEC_LS}</exec>")

    def test_unsupported_tags_are_rejected_not_silently_dropped(self):
        for tag in ("delete_file", "make_dir", "search_text", "exec_bg", "request_continue", "bejson_write"):
            self.assertRejected(f'ok <{tag} path="x"/>')

    def test_max_tags_and_payload_limits(self):
        self.assertRejected(EXEC_LS * 3, max_tags=2)
        self.assertEqual(len(parse_action_tags(EXEC_LS * 2, max_tags=2).actions), 2)
        self.assertRejected(f"<exec><![CDATA[{'x' * 200}]]></exec>", max_payload_bytes=100)


class RenderTests(unittest.TestCase):
    def test_render_then_parse_round_trips(self):
        for tool, arguments in (("bash", {"command": "echo ]]> done"}), ("write_file", {"path": "a/b.txt", "content": "x\n]]>\ny"}),
                                ("read_file", {"path": "p"}), ("list_directory", {"path": "."})):
            action = parse_action_tags(render_action_tag(tool, arguments)).actions[0]
            self.assertEqual((action.tool_name, dict(action.arguments)), (tool, arguments))

    def test_render_rejects_tools_without_a_tag(self):
        with self.assertRaises(errors.AgentError):
            render_action_tag("delete_file", {})


class FuzzTests(unittest.TestCase):
    PIECES = ["<exec>", "</exec>", "<![CDATA[", "]]>", "<write_file path=\"p\">", "</write_file>", "<read_file path='a'/>", "```", "\n", "> ",
              "`", "<", ">", "&amp;", "<tool_output>", "</tool_output>", "<delete_file/>", "x", " ", "<list_dir>", "</list_dir>", "<![CDATA[a]]>"]

    def test_random_input_never_crashes_and_never_partially_executes(self):
        generator = random.Random(1337)
        accepted = rejected = 0
        for _ in range(4000):
            text = "".join(generator.choice(self.PIECES) for _ in range(generator.randint(1, 14)))
            try:
                parsed = parse_action_tags(text, max_tags=8)
            except errors.AgentError as error:
                self.assertEqual(error.code, errors.E_AGENT_ACTION_PARSE_FAILED)
                rejected += 1
                continue
            accepted += 1
            for action in parsed.actions:  # anything accepted is well-formed
                self.assertTrue(action.tool_name and action.arguments)
            truncated_view = None
            try:
                truncated_view = parse_action_tags(text, max_tags=8, response_was_truncated=True)
            except errors.AgentError:
                pass
            if parsed.actions:
                self.assertIsNone(truncated_view)  # truncation always blocks execution
        self.assertGreater(accepted, 100)
        self.assertGreater(rejected, 100)

    def test_truncating_a_valid_response_anywhere_never_yields_a_partial_action(self):
        full = f'Plan.\n{EXEC_LS}\n<write_file path="a"><![CDATA[one\ntwo]]></write_file>\n<read_file path="a"/>\nDone.'
        complete = len(parse_action_tags(full).actions)
        for cut in range(len(full)):
            try:
                parsed = parse_action_tags(full[:cut])
            except errors.AgentError:
                continue
            for action in parsed.actions:
                self.assertIn(action.tool_name, ("bash", "write_file", "read_file"))
            if cut < len(full) - len("\nDone."):
                self.assertLessEqual(len(parsed.actions), complete)


if __name__ == "__main__":
    unittest.main()
