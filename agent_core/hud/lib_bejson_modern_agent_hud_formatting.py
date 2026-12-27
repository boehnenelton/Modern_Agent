# Domains: [global, python, bejson105, libraries_105]
"""
lib_bejson_modern_agent_hud_formatting.py | Zero-drift ANSI-aware display width, clipping, padding, and Law 3 feedback formatting (M1) | 10109 | 2026-12-02 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
"""
from __future__ import annotations

import re
import unicodedata

from agent_core.spi.lib_bejson_modern_agent_hud_interfaces import (
    FEEDBACK_KIND_ERROR,
    FEEDBACK_KIND_SUCCESS,
    HudFeedbackBanner,
)

VERSION = 10109

ANSI_ESCAPE_RE = re.compile(
    r"\x1b(?:"
    r"\[[0-?]*[ -/]*[@-~]"
    r"|\][^\x07\x1b]*(?:\x07|\x1b\\)"
    r"|[PX^_][^\x07\x1b]*(?:\x07|\x1b\\)"
    r"|[@-Z\\-_a-z]"
    r"|[78]"
    r")"
    r"|\x9b[0-?]*[ -/]*[@-~]"
    r"|[\x90\x9d\x9e\x9f][^\x07\x9c]*(?:\x07|\x9c)"
    r"|[\x80-\x9f]|\x1b"
)
_ZERO_WIDTH_CATEGORIES = frozenset({"Mn", "Me", "Cc", "Cf"})

RED_TRUECOLOR = "\033[38;2;222;38;38m"
RED_FALLBACK = "\033[1;31m"
BOLD_WHITE = "\033[1;37m"
DIM_GRAY = "\033[90m"
YELLOW = "\033[33m"
RESET = "\033[0m"


def strip_ansi(text: str) -> str:
    return ANSI_ESCAPE_RE.sub("", text)


def _char_width(ch: str) -> int:
    if unicodedata.category(ch) in _ZERO_WIDTH_CATEGORIES:
        return 0
    return 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1


def visible_width(text: str) -> int:
    """Display column width; known limitation: ZWJ emoji sequences count per component."""
    return sum(_char_width(ch) for ch in strip_ansi(text))


def clip_visible(text: str, max_cols: int, ellipsis: str = "..") -> str:
    plain = strip_ansi(text).replace("\r", " ").replace("\n", " ")
    if visible_width(plain) <= max_cols:
        return plain
    ell_w = visible_width(ellipsis)
    target = max(0, max_cols - ell_w)
    out = []
    acc = 0
    for ch in plain:
        w = _char_width(ch)
        if w == 0:
            if out:
                out.append(ch)
            continue
        if acc + w > target:
            break
        out.append(ch)
        acc += w
    return "".join(out) + (ellipsis if max_cols >= ell_w else "")


def pad_visible(text: str, width: int, align: str = "left") -> str:
    clipped = clip_visible(text, width)
    pad = max(0, width - visible_width(clipped))
    if align == "right":
        return (" " * pad) + clipped
    if align == "center":
        left = pad // 2
        return (" " * left) + clipped + (" " * (pad - left))
    return clipped + (" " * pad)


TRUECOLOR_DEPTH_THRESHOLD = 16777216


def accent_ansi(color_depth: int, force_16: bool = False) -> str:
    if color_depth <= 0:
        return ""
    if not force_16 and color_depth >= TRUECOLOR_DEPTH_THRESHOLD:
        return RED_TRUECOLOR
    return RED_FALLBACK


def format_feedback_plain(banner: HudFeedbackBanner, max_width: int) -> str:
    """Law 3 casing: SUCCESS=[✓] ALL CAPS | ERROR=[X] lowercase | INFO=[*] mixed case."""
    raw = str(banner.raw_message or "")
    if banner.kind == FEEDBACK_KIND_SUCCESS:
        text = f"[✓] {raw.upper()}"
    elif banner.kind == FEEDBACK_KIND_ERROR:
        text = f"[X] {raw.lower()}"
    else:
        text = f"[*] {raw}"
    return clip_visible(text, max_width)


def format_feedback_ansi(banner: HudFeedbackBanner, max_width: int, color_depth: int = 16777216, force_16: bool = False) -> str:
    plain = format_feedback_plain(banner, max_width)
    if color_depth <= 0:
        return plain
    if banner.kind == FEEDBACK_KIND_SUCCESS:
        return f"{BOLD_WHITE}{plain}{RESET}"
    if banner.kind == FEEDBACK_KIND_ERROR:
        return f"{accent_ansi(color_depth, force_16)}{plain}{RESET}"
    return plain
