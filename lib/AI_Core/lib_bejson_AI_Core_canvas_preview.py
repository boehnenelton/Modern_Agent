"""
Library:         lib_bejson_AI_Core_canvas_preview.py
Family:          AI_Core
Module Purpose:  Tier 2 Web Preview Canvas context injector and outbound command/block extractor.
                 When canvas_preview_enabled is True in ai_global_config.105a.bejson (or per-request),
                 injects the Web Preview Canvas usage protocol into the AI system context and parses
                 :::tool:render_canvas / :::tool:clear_canvas directives and HTML/SVG code blocks.
Architecture:    BEJSON 105 Multi-AI Gateway (Tier 2: Model Features & Gates)
Version:         1.0.0
Release_Version: 320
Date:            2026-12-17
Author:          Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton
Format_Creator:  Elton Boehnen
RELATIONAL_ID:   7c4e91a2-5b83-4f16-a209-3d8f1c6e4b77
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any, Dict, List, Optional

VERSION = "1.0.0"
_LOGGER = logging.getLogger("lib_bejson_AI_Core_canvas_preview")

CANVAS_PREVIEW_CONFIG_KEY = "canvas_preview_enabled"
CANVAS_CONTEXT_MARKER = "WEB PREVIEW CANVAS (LIVE PREVIEW)"

_TOOL_DIRECTIVE_RE = re.compile(
    r":::tool:(render_canvas|clear_canvas)\s*(\{[\s\S]*?\})\s*:::",
    re.IGNORECASE,
)
_FENCED_WEB_BLOCK_RE = re.compile(
    r"```(html|htm|svg)\s*\n([\s\S]*?)```",
    re.IGNORECASE,
)


def build_canvas_preview_context(include_fenced_hint: bool = True) -> str:
    """Build the system-context instructions teaching the AI how to drive the Web Preview Canvas."""
    lines = [
        f"{CANVAS_CONTEXT_MARKER}:",
        "The user's client has an interactive, sandboxed Web Preview Canvas tab enabled.",
        "When the user asks for a web page, UI prototype, interactive widget, chart, SVG diagram, or live visual preview, "
        "emit a self-contained HTML/CSS/JS document using this exact directive:",
        ":::tool:render_canvas",
        "{",
        '  "title": "Short Preview Title",',
        '  "html": "<!DOCTYPE html><html><head><meta charset=\\"utf-8\\"><style>...</style></head><body>...</body></html>"',
        "}",
        ":::",
        "Additional canvas commands:",
        "- :::tool:clear_canvas {}::: (clears and resets the Web Preview Canvas)",
        "Rules for canvas output:",
        "- Keep HTML self-contained (inline <style> and <script>; avoid external CDN dependencies when possible).",
        "- Escape JSON strings properly inside :::tool:render_canvas { ... }::: so the payload parses cleanly.",
    ]
    if include_fenced_hint:
        lines.append(
            "- Standard fenced ```html or ```svg code blocks can also be sent to the canvas on demand by the user."
        )
    return "\n".join(lines)


def is_canvas_preview_enabled(
    request_payload: Optional[Dict[str, Any]] = None,
    config_manager: Optional[Any] = None,
) -> bool:
    """Resolve whether Canvas Live Preview is enabled via per-request override or global config."""
    if isinstance(request_payload, dict) and CANVAS_PREVIEW_CONFIG_KEY in request_payload:
        override = request_payload.get(CANVAS_PREVIEW_CONFIG_KEY)
        if override is not None:
            return bool(override)
    if config_manager is not None:
        getter = getattr(config_manager, "is_canvas_preview_enabled", None)
        if callable(getter):
            return bool(getter())
        get_setting = getattr(config_manager, "get_setting", None)
        if callable(get_setting):
            return bool(get_setting(CANVAS_PREVIEW_CONFIG_KEY, False))
    return False


def inject_canvas_preview_context(
    request_payload: Dict[str, Any],
    config_manager: Optional[Any] = None,
    force: Optional[bool] = None,
) -> Dict[str, Any]:
    """
    Idempotently inject Web Preview Canvas instructions into request_payload['system_instruction']
    when canvas_preview_enabled is active. Returns a shallow copy of request_payload.
    """
    out = dict(request_payload)
    enabled = bool(force) if force is not None else is_canvas_preview_enabled(out, config_manager)
    out["_canvas_preview_enabled"] = enabled
    if not enabled:
        return out

    existing_sys = str(out.get("system_instruction", "") or "").strip()
    if CANVAS_CONTEXT_MARKER not in existing_sys:
        canvas_block = build_canvas_preview_context()
        out["system_instruction"] = (
            f"{existing_sys}\n\n{canvas_block}".strip() if existing_sys else canvas_block
        )
    return out


def _parse_canvas_args(raw_json: str) -> Dict[str, Any]:
    """Parse JSON arguments from a canvas tool directive with graceful fallback for malformed quotes."""
    try:
        parsed = json.loads(raw_json)
        if isinstance(parsed, dict):
            return parsed
    except (json.JSONDecodeError, TypeError) as exc:
        _LOGGER.debug("Canvas directive JSON parse fallback triggered: %s", exc)

    html_match = re.search(
        r'"(?:html|content)"\s*:\s*"([\s\S]*)"\s*(?:,\s*"title"|\})',
        raw_json,
    )
    title_match = re.search(r'"title"\s*:\s*"([^"]*)"', raw_json)
    out: Dict[str, Any] = {}
    if title_match:
        out["title"] = title_match.group(1)
    if html_match:
        raw_html = html_match.group(1)
        out["html"] = (
            raw_html.replace('\\"', '"')
            .replace("\\n", "\n")
            .replace("\\t", "\t")
            .replace("\\\\", "\\")
        )
    return out


def extract_canvas_preview_payload(text: str, enabled: bool = True) -> Dict[str, Any]:
    """
    Extract :::tool:render_canvas / :::tool:clear_canvas commands and fenced HTML/SVG blocks
    from an AI response string.
    """
    raw_text = str(text or "")
    if not enabled:
        return {
            "enabled": False,
            "action": "none",
            "html": "",
            "title": "",
            "bytes": 0,
            "commands": [],
            "code_blocks": [],
            "clean_text": raw_text,
        }

    commands: List[Dict[str, Any]] = []
    latest_action = "none"
    latest_html = ""
    latest_title = ""

    for match in _TOOL_DIRECTIVE_RE.finditer(raw_text):
        tool_name = match.group(1).lower().strip()
        args = _parse_canvas_args(match.group(2))
        if tool_name == "render_canvas":
            html_str = str(args.get("html") or args.get("content") or "")
            title_str = str(args.get("title") or "").strip()
            commands.append({
                "tool": "render_canvas",
                "title": title_str,
                "html": html_str,
                "bytes": len(html_str.encode("utf-8")),
            })
            latest_action = "render"
            latest_html = html_str
            latest_title = title_str
        elif tool_name == "clear_canvas":
            commands.append({
                "tool": "clear_canvas",
                "title": "",
                "html": "",
                "bytes": 0,
            })
            latest_action = "clear"
            latest_html = ""
            latest_title = ""

    code_blocks: List[Dict[str, Any]] = []
    for match in _FENCED_WEB_BLOCK_RE.finditer(raw_text):
        lang = match.group(1).lower().strip()
        code = match.group(2).strip()
        if code:
            code_blocks.append({
                "language": lang,
                "html": code,
                "bytes": len(code.encode("utf-8")),
            })

    clean_text = _TOOL_DIRECTIVE_RE.sub("", raw_text).strip()

    return {
        "enabled": True,
        "action": latest_action,
        "html": latest_html,
        "title": latest_title,
        "bytes": len(latest_html.encode("utf-8")) if latest_html else 0,
        "commands": commands,
        "code_blocks": code_blocks,
        "clean_text": clean_text,
    }


# Name_Case Aliases
Build_Canvas_Preview_Context = build_canvas_preview_context
Is_Canvas_Preview_Enabled = is_canvas_preview_enabled
Inject_Canvas_Preview_Context = inject_canvas_preview_context
Extract_Canvas_Preview_Payload = extract_canvas_preview_payload
