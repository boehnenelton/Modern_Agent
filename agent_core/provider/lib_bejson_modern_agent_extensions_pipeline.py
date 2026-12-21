# Domains: [global, python, data_bejson, libraries_105]
"""
lib_bejson_modern_agent_extensions_pipeline.py | Bridge wiring vendored lib/AI_Extensions plugins (pre_whitespace_normalizer, post_think_stripper, render_plain_text) into provider I/O | 10109 | 2026-12-17 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | 2a8c6e41-5f3b-4d90-b71e-8c4f2a9d1e63
"""
from __future__ import annotations

import logging
import sys
from typing import Any, Dict, List

from agent_core.primitives.lib_bejson_modern_agent_core_bootstrap import PROJECT_ROOT_PATH

VERSION = 10109
LOGGER = logging.getLogger("modern_agent.ai_extensions_pipeline")

_EXT_ROOT = PROJECT_ROOT_PATH / "lib" / "AI_Extensions"
_CORE_ROOT = PROJECT_ROOT_PATH / "lib" / "Core"
_AICORE_ROOT = PROJECT_ROOT_PATH / "lib" / "AI_Core"


def _ensure_paths() -> None:
    for p in (
        _CORE_ROOT,
        _AICORE_ROOT,
        _EXT_ROOT,
        _EXT_ROOT / "pre_whitespace_normalizer",
        _EXT_ROOT / "post_think_stripper",
        _EXT_ROOT / "render_plain_text",
    ):
        s = str(p)
        if p.is_dir() and s not in sys.path:
            sys.path.insert(0, s)


class VendoredExtensionsPipeline:
    """Runs vendored lib/AI_Extensions pre-, post-, and render-stage plugins safely."""

    def __init__(self, enabled: bool = True) -> None:
        self.enabled = bool(enabled)
        self._pre_plugins: List[Any] = []
        self._post_plugins: List[Any] = []
        self._render_plugins: List[Any] = []
        self._loaded_ids: List[str] = []
        if self.enabled:
            self._load_vendored_plugins()

    def _load_vendored_plugins(self) -> None:
        _ensure_paths()
        try:
            from lib_bejson_AI_Extensions_pre_whitespace_normalizer import (  # type: ignore
                WhitespaceNormalizer,
            )
            self._pre_plugins.append(WhitespaceNormalizer())
            self._loaded_ids.append("pre_whitespace_normalizer")
        except Exception as exc:
            LOGGER.debug("pre_whitespace_normalizer unavailable: %s", exc)

        try:
            from lib_bejson_AI_Extensions_post_think_stripper import (  # type: ignore
                ThinkStripper,
            )
            self._post_plugins.append(ThinkStripper())
            self._loaded_ids.append("post_think_stripper")
        except Exception as exc:
            LOGGER.debug("post_think_stripper unavailable: %s", exc)

        try:
            from lib_bejson_AI_Extensions_render_plain_text import (  # type: ignore
                PlainTextRenderer,
            )
            self._render_plugins.append(PlainTextRenderer())
            self._loaded_ids.append("render_plain_text")
        except Exception as exc:
            LOGGER.debug("render_plain_text unavailable: %s", exc)

    @property
    def loaded_plugin_ids(self) -> tuple:
        return tuple(self._loaded_ids)

    def run_pre(self, prompt_text: str) -> str:
        if not self.enabled or not prompt_text:
            return prompt_text
        payload: Dict[str, Any] = {"prompt": prompt_text, "text": prompt_text}
        for plugin in self._pre_plugins:
            try:
                out = plugin.process(payload)
                if isinstance(out, dict):
                    payload = out
            except Exception as exc:
                LOGGER.debug("pre plugin %s skipped: %s", getattr(plugin, "plugin_id", plugin), exc)
        return str(payload.get("prompt", payload.get("text", prompt_text)))

    def run_post(self, response_text: str, render_plain: bool = False) -> str:
        if not self.enabled or not response_text:
            return response_text
        payload: Dict[str, Any] = {"text": response_text, "response_text": response_text}
        for plugin in self._post_plugins:
            try:
                out = plugin.process(payload)
                if isinstance(out, dict):
                    payload = out
            except Exception as exc:
                LOGGER.debug("post plugin %s skipped: %s", getattr(plugin, "plugin_id", plugin), exc)
        if render_plain:
            for plugin in self._render_plugins:
                try:
                    out = plugin.process(payload)
                    if isinstance(out, dict):
                        payload = out
                except Exception as exc:
                    LOGGER.debug("render plugin %s skipped: %s", getattr(plugin, "plugin_id", plugin), exc)
        if render_plain and "rendered_output" in payload:
            return str(payload["rendered_output"])
        return str(payload.get("text", payload.get("response_text", response_text)))
