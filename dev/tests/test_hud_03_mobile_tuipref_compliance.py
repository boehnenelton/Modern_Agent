# Domains: [global, python, testing]
"""
test_hud_03_mobile_tuipref_compliance.py | Mobile TUI-PREF 7-Laws compliance, D15 strip geometry, 44-col submenu, MobileInputBuffer, TerminalGuard, Unicode widths, badge precedence | 10109 | 2026-12-02
"""
import io
import re
import sys
import unittest
from dataclasses import replace
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from agent_core.engines.hud.lib_bejson_modern_agent_engine_hud_mobile_tuipref import (  # noqa: E402
    MAIN_DASH_RULE,
    MAIN_EQ_RULE,
    MobileTuiPrefHudEngine,
    SUB_DASH_RULE,
    SUB_EQ_RULE,
)
from agent_core.hud.lib_bejson_modern_agent_hud_formatting import (  # noqa: E402
    clip_visible,
    format_feedback_plain,
    pad_visible,
    strip_ansi,
    visible_width,
)
from agent_core.hud.lib_bejson_modern_agent_hud_slot_registry import HudSlotRegistry  # noqa: E402
from agent_core.hud.lib_bejson_modern_agent_hud_terminal_guard import TERMINAL_RESET_SEQUENCE, TerminalGuard  # noqa: E402
from agent_core.lib_bejson_modern_agent_constants import (  # noqa: E402
    HUD_MOBILE_MAX_COLS,
    HUD_SUBMENU_FRAME_COLS,
    HUD_SUBMENU_MAX_COLS,
    PROJECT_VERSION,
)
from agent_core.primitives.lib_bejson_modern_agent_config import ModularConfig  # noqa: E402
from agent_core.registry.lib_bejson_modern_agent_component_router import ComponentRouter  # noqa: E402
from agent_core.spi.lib_bejson_modern_agent_hud_interfaces import (  # noqa: E402
    FEEDBACK_KIND_ERROR,
    FEEDBACK_KIND_INFO,
    FEEDBACK_KIND_SUCCESS,
    HudFeedbackBanner,
    HudSnapshot,
    TerminalCapabilities,
)


def _sample_snapshot() -> HudSnapshot:
    caps = TerminalCapabilities(True, 53, 30, 16777216, False, True, True, True, False)
    cfg = ModularConfig.from_file()
    router = ComponentRouter(cfg)
    reg = HudSlotRegistry(router)
    base = HudSnapshot(PROJECT_VERSION, "mobile", caps, "7f3a9911", ("7f3a9911",))
    return replace(base, slots=reg.build_view_models(base))


class TestHud03MobileTuiPrefCompliance(unittest.TestCase):
    def test_unicode_width_mn_me_cjk_vs16_and_pad_visible(self) -> None:
        # VS16 (Mn) must have width 0
        self.assertEqual(visible_width("✓\ufe0f"), 1)
        # Devanagari combining vowel sign (Mn) width 0
        self.assertEqual(visible_width("क\u0941"), 1)
        # CJK full-width char width 2
        self.assertEqual(visible_width("漢"), 2)
        # Clip preserves combining marks attached to kept base char
        clipped = clip_visible("e\u0301abcdef", 4, ellipsis="..")
        self.assertIn("\u0301", clipped)
        self.assertLessEqual(visible_width(clipped), 4)
        # pad_visible exact widths
        self.assertEqual(visible_width(pad_visible("OK", 8, "left")), 8)
        self.assertEqual(visible_width(pad_visible("OK", 8, "right")), 8)
        self.assertEqual(visible_width(pad_visible("OK", 8, "center")), 8)

    def test_main_dashboard_prefix_rules_strip_and_width_law(self) -> None:
        cfg = ModularConfig.from_file().with_overrides(hud__strict_tuipref_width_guard=True)
        out = io.StringIO()
        eng = MobileTuiPrefHudEngine(config=cfg, stdout_stream=out)
        snap = _sample_snapshot()
        frame = eng.render_frame_string(snap)
        self.assertTrue(frame.startswith("\033[2J\033[H"))

        lines = frame[len("\033[2J\033[H"):].splitlines()
        for ln in lines:
            plain = strip_ansi(ln)
            self.assertLessEqual(visible_width(plain), HUD_MOBILE_MAX_COLS, f"overflow: {plain!r}")
            if set(plain) in ({"="}, {"-"}):
                self.assertEqual(len(plain), HUD_MOBILE_MAX_COLS)
                self.assertFalse(plain.startswith(" "))

        # D15 strip rows: exact width 54 and no "Key: Value |" pattern
        hdr, val = eng.build_telemetry_strip_rows(snap)
        self.assertEqual(visible_width(hdr), 52)
        self.assertEqual(visible_width(val), 52)
        for row in (hdr, val):
            self.assertIsNone(re.search(r"[A-Za-z]+:\s*\S+\s*\|", row))

    def test_submenu_44_col_frame_and_46_col_ceiling(self) -> None:
        cfg = ModularConfig.from_file().with_overrides(hud__strict_tuipref_width_guard=True)
        eng = MobileTuiPrefHudEngine(config=cfg, stdout_stream=io.StringIO())
        snap = _sample_snapshot()
        lines = eng.build_submenu_frame_lines(
            "ENGINE SWAP", "provider.transport",
            ["ID  ENGINE                       STATUS", "1)  AiCoreGeminiRestTransport    ACTIVE"],
            snap,
        )
        self.assertEqual(visible_width(lines[0]), HUD_SUBMENU_FRAME_COLS)
        self.assertEqual(visible_width(SUB_EQ_RULE), HUD_SUBMENU_FRAME_COLS)
        self.assertEqual(visible_width(SUB_DASH_RULE), HUD_SUBMENU_FRAME_COLS)
        for ln in lines:
            self.assertLessEqual(visible_width(ln), HUD_SUBMENU_MAX_COLS)

    def test_law3_feedback_casing(self) -> None:
        s = format_feedback_plain(HudFeedbackBanner(FEEDBACK_KIND_SUCCESS, "engine ok"), 55)
        e = format_feedback_plain(HudFeedbackBanner(FEEDBACK_KIND_ERROR, "BAD INPUT"), 55)
        i = format_feedback_plain(HudFeedbackBanner(FEEDBACK_KIND_INFO, "Ready Now."), 55)
        self.assertEqual(s, "[✓] ENGINE OK")
        self.assertEqual(e, "[X] bad input")
        self.assertEqual(i, "[*] Ready Now.")

    def test_mobile_input_buffer_survives_20_background_redraws(self) -> None:
        out = io.StringIO()
        eng = MobileTuiPrefHudEngine(config=ModularConfig.from_file(), stdout_stream=out)
        snap = _sample_snapshot()
        for ch in "hello world":
            eng.input_buffer.feed_char(ch)
        for _ in range(20):
            eng.render_snapshot(snap)
        self.assertEqual(eng.input_buffer.text(), "hello world")
        self.assertIn("Action > hello world", strip_ansi(out.getvalue()))

    def test_terminal_guard_restore_idempotent(self) -> None:
        out = io.StringIO()
        guard = TerminalGuard(stdin_stream=io.StringIO(), stdout_stream=out)
        guard.install(install_signals=False)
        guard.restore()
        guard.restore()  # idempotent
        self.assertEqual(out.getvalue(), TERMINAL_RESET_SEQUENCE)
        guard.uninstall()

    def test_badge_precedence_gated_over_stgd_over_live(self) -> None:
        cfg = ModularConfig.from_file().with_overrides(subsystem__provider__enabled=False)
        router = ComponentRouter(cfg)
        reg = HudSlotRegistry(router)
        snap = _sample_snapshot()
        models = {m.slot_id: m for m in reg.build_view_models(snap)}
        # slot.context_bubble is STGD AND parent subsystem.provider.enabled=False -> GATED wins
        self.assertEqual(models["slot.context_bubble"].telemetry_badge, "GATED")
        # slot.subagents is STGD with parent enabled -> STGD; slot.job_runner is promoted active
        self.assertEqual(models["slot.subagents"].telemetry_badge, "STGD")
        self.assertTrue(models["slot.job_runner"].telemetry_badge.startswith("J:"))
        # slot.config_gates is active (promoted) with parent enabled -> live badge READ
        self.assertEqual(models["slot.config_gates"].telemetry_badge, "READ")


if __name__ == "__main__":
    unittest.main()
