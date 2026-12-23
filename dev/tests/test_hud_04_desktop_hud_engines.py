# Domains: [global, python, testing]
"""
test_hud_04_desktop_hud_engines.py | DECSTBM margins, 15-cell meter thresholds, W=100 vs W=130 chrome, rows<12 fallback, Textual fallback, <16ms p95 render, 50ms ESC/Alt disambiguation | 10109 | 2026-12-02
"""
import io
import sys
import time
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from agent_core.engines.hud.lib_bejson_modern_agent_engine_hud_desktop_decstbm import (  # noqa: E402
    DesktopDecstbmHudEngine,
    build_context_meter,
    disambiguate_escape_sequence,
)
from agent_core.engines.hud.lib_bejson_modern_agent_engine_hud_desktop_textual import (  # noqa: E402
    DesktopTextualHudEngine,
)
from agent_core.hud.lib_bejson_modern_agent_hud_formatting import (  # noqa: E402
    BOLD_WHITE,
    RED_TRUECOLOR,
    YELLOW,
    strip_ansi,
)
from agent_core.lib_bejson_modern_agent_constants import PROJECT_VERSION  # noqa: E402
from agent_core.primitives.lib_bejson_modern_agent_config import ModularConfig  # noqa: E402
from agent_core.registry.lib_bejson_modern_agent_component_router import ComponentRouter  # noqa: E402
from agent_core.registry.lib_bejson_modern_agent_hud_composer import resolve_hud_renderer  # noqa: E402
from agent_core.spi.lib_bejson_modern_agent_hud_interfaces import (  # noqa: E402
    HudContextMetrics,
    HudSnapshot,
    TerminalCapabilities,
)


def _snap(cols: int, rows: int, pct: float = 42.0) -> HudSnapshot:
    caps = TerminalCapabilities(True, cols, rows, 16777216, True, True, True, False, False)
    return HudSnapshot(
        PROJECT_VERSION, "desktop", caps, "sess-desk-1", ("sess-desk-1",),
        context_metrics=HudContextMetrics(used_percentage=pct),
    )


class TestHud04DesktopHudEngines(unittest.TestCase):
    def test_decstbm_margins_save_restore_and_wide_vs_narrow_chrome(self) -> None:
        cfg = ModularConfig.from_file()
        eng = DesktopDecstbmHudEngine(capabilities=_snap(130, 30).capabilities, config=cfg, stdout_stream=io.StringIO())
        frame_wide = eng.render_frame_string(_snap(130, 30))
        self.assertIn("\033[?2026h", frame_wide)
        self.assertIn("\0337", frame_wide)
        self.assertIn("\033[4;27r", frame_wide)
        self.assertIn("\0338", frame_wide)
        self.assertIn("\033[?2026l", frame_wide)
        self.assertIn("│", frame_wide)

        frame_narrow = eng.render_frame_string(_snap(100, 24))
        self.assertIn("\033[4;21r", frame_narrow)
        self.assertIn("╭─", frame_narrow)
        self.assertIn("╰─", frame_narrow)

    def test_15_cell_context_meter_thresholds(self) -> None:
        for pct, expected_color in (
            (0, BOLD_WHITE),
            (59, BOLD_WHITE),
            (60, YELLOW),
            (89, YELLOW),
            (90, RED_TRUECOLOR),
            (100, RED_TRUECOLOR),
        ):
            bar = build_context_meter(pct, segments=15, color_depth=16777216)
            self.assertIn(expected_color, bar)
            plain = strip_ansi(bar)
            inner = plain[plain.index("[") + 1 : plain.index("]")]
            self.assertEqual(len(inner), 15)

    def test_rows_below_12_degrades_to_mobile_via_fallbacks(self) -> None:
        cfg = ModularConfig.from_file()
        router = ComponentRouter(cfg)
        short_caps = TerminalCapabilities(True, 100, 10, 256, False, True, True, False, False)
        renderer = resolve_hud_renderer(router, "desktop", capabilities=short_caps)
        self.assertEqual(renderer.engine_mode_id(), "mobile")

    def test_textual_absent_or_alt_never_degrades_to_desktop(self) -> None:
        cfg = ModularConfig.from_file()
        router = ComponentRouter(cfg)
        caps = TerminalCapabilities(True, 120, 30, 16777216, True, True, True, False, False)
        eng_never = DesktopTextualHudEngine(capabilities=caps, config=cfg, alt_screen_mode="never")
        self.assertFalse(eng_never.health_check().healthy)
        renderer = resolve_hud_renderer(router, "desktop-textual", capabilities=caps, alt_screen_mode="never")
        self.assertEqual(renderer.engine_mode_id(), "desktop")

    def test_render_latency_p95_under_16ms(self) -> None:
        cfg = ModularConfig.from_file()
        eng = DesktopDecstbmHudEngine(capabilities=_snap(120, 30).capabilities, config=cfg, stdout_stream=io.StringIO())
        s = _snap(120, 30, 75.0)
        timings = []
        for _ in range(100):
            t0 = time.perf_counter()
            eng.render_frame_string(s)
            timings.append((time.perf_counter() - t0) * 1000.0)
        timings.sort()
        p95 = timings[94]
        self.assertLess(p95, 16.0, f"p95 render latency {p95:.2f}ms >= 16ms")

    def test_50ms_esc_vs_alt_m_disambiguation(self) -> None:
        self.assertEqual(disambiguate_escape_sequence(b"\x1b", b"m", 0.010), "alt_m")
        self.assertEqual(disambiguate_escape_sequence(b"\x1b", b"M", 0.049), "alt_m")
        self.assertEqual(disambiguate_escape_sequence(b"\x1b", b"m", 0.080), "bare_esc")
        self.assertEqual(disambiguate_escape_sequence(b"\x1b", None, 0.055), "bare_esc")


if __name__ == "__main__":
    unittest.main()
