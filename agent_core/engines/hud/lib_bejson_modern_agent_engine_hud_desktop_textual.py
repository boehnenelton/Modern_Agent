# Domains: [global, python, bejson105, libraries_105]
"""
lib_bejson_modern_agent_engine_hud_desktop_textual.py | Optional Textual Desktop HUD renderer (>=100 cols, textual>=8.0.0 / pin 8.2.8, Policy 8.1 TCSS) | 10109 | 2026-12-17 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | 61e51a5b-aeca-4479-b137-559b418b58c0
"""
from __future__ import annotations
import logging
_AST_AUDIT_LOG = logging.getLogger(__name__)

import asyncio
import importlib
import importlib.metadata
import importlib.util
from typing import Any, Awaitable, Callable, Optional, Tuple

from agent_core.lib_bejson_modern_agent_constants import (
    HUD_ALTSCREEN_NEVER,
    HUD_DESKTOP_TEXTUAL_MIN_COLS,
    HUD_STATE_DISPLAY_MAP,
    HUD_TEXTUAL_MIN_VERSION,
    HUD_VIEWPORT_DESKTOP_TEXTUAL,
)
from agent_core.hud.lib_bejson_modern_agent_slash_commands import parse_operator_slash_command
from agent_core.spi.lib_bejson_modern_agent_hud_interfaces import (
    HudCommand,
    HudEngineInterface,
    HudSnapshot,
    TerminalCapabilities,
)
from agent_core.spi.lib_bejson_modern_agent_interfaces import EngineHealthReport

VERSION = 10109

POLICY_8_1_TCSS = """
Screen {
    background: #000000;
    color: #FFFFFF;
}
#header-bar {
    background: #000000;
    color: #FFFFFF;
    border-bottom: solid #DE2626;
    height: 3;
}
#accent-title {
    color: #DE2626;
    text-style: bold;
}
#transcript-pane {
    height: 1fr;
    padding: 0 1;
}
#status-bar {
    height: 2;
    border-top: solid #DE2626;
    color: #FFFFFF;
}
#prompt-input {
    dock: bottom;
}
"""


def _parse_version(ver: str) -> Tuple[int, ...]:
    parts = []
    for tok in str(ver).split("."):
        digits = "".join(ch for ch in tok if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts)


def format_textual_snapshot_sections(snapshot: HudSnapshot) -> Tuple[str, str, str]:
    """Pure formatter producing (header_text, transcript_text, status_text) for Textual widgets."""
    state_info = HUD_STATE_DISPLAY_MAP.get(snapshot.agent_state, ("IDLE", "idle", "READY"))
    sess = (snapshot.active_session_uuid or "none")[:8]
    header = (
        f"MODERN AGENT HUD [{snapshot.version_tag}] | {state_info[1].upper()} | "
        f"SESS:{sess} | {snapshot.active_model_name} | "
        f"CTX:{int(round(snapshot.context_metrics.used_percentage))}% | ENG:{snapshot.active_provider_engine}"
    )
    lines = [f"[{role} {ts}] {text}" for role, ts, text in snapshot.transcript[-40:]]
    transcript = "\n".join(lines) if lines else "Ready. Enter a prompt or /hud /engines /sessions /slots /exit."
    if snapshot.pending_confirmation is not None:
        p = snapshot.pending_confirmation
        status = f"[!] CONFIRM {p.risk_level} {p.tool_name}: y {p.confirm_nonce} / n | {p.sanitized_args_preview}"
    else:
        status = (
            f"GATE:{snapshot.gatekeeper_status} | LOOP:{snapshot.tool_iteration_current}/{snapshot.tool_iteration_max} | "
            f"SHARD:{snapshot.context_metrics.active_shard_index:04d} | {snapshot.feedback.raw_message}"
        )
    return header, transcript, status


class DesktopTextualHudEngine(HudEngineInterface):
    """Optional Textual Desktop HUD engine; degrades via .fallbacks when textual is absent or cols < 100."""

    def __init__(
        self,
        capabilities: Optional[TerminalCapabilities] = None,
        config=None,
        alt_screen_mode: str = "default",
        **ignored,
    ):
        self._capabilities = capabilities
        self._config = config
        self._alt_screen_mode = str(alt_screen_mode or "default").lower()
        self._app: Any = None
        self._app_task: Optional[asyncio.Task] = None
        self._command_sink: Optional[Callable[[HudCommand], Awaitable[None]]] = None
        self._last_snapshot: Optional[HudSnapshot] = None

    def engine_mode_id(self) -> str:
        return HUD_VIEWPORT_DESKTOP_TEXTUAL

    def capabilities(self) -> Tuple[str, ...]:
        return ("desktop_textual", "tcss_policy_8_1", "alt_screen")

    def has_active_input_reader(self) -> bool:
        return self._app is not None

    def health_check(self) -> EngineHealthReport:
        if self._alt_screen_mode == HUD_ALTSCREEN_NEVER:
            return EngineHealthReport(
                healthy=False,
                engine_name=type(self).__name__,
                reason_text="alt_screen_mode is never",
                capabilities=self.capabilities(),
            )
        if self._capabilities is not None and self._capabilities.cols < HUD_DESKTOP_TEXTUAL_MIN_COLS:
            return EngineHealthReport(
                healthy=False,
                engine_name=type(self).__name__,
                reason_text=f"cols {self._capabilities.cols} < {HUD_DESKTOP_TEXTUAL_MIN_COLS}",
                capabilities=self.capabilities(),
            )
        if importlib.util.find_spec("textual") is None:
            return EngineHealthReport(
                healthy=False,
                engine_name=type(self).__name__,
                reason_text="textual package not installed",
                capabilities=self.capabilities(),
            )
        try:
            installed_ver = importlib.metadata.version("textual")
        except Exception:
            installed_ver = "0.0.0"
        if _parse_version(installed_ver) < _parse_version(HUD_TEXTUAL_MIN_VERSION):
            return EngineHealthReport(
                healthy=False,
                engine_name=type(self).__name__,
                reason_text=f"textual {installed_ver} < {HUD_TEXTUAL_MIN_VERSION}",
                capabilities=self.capabilities(),
            )
        return EngineHealthReport(
            healthy=True,
            engine_name=type(self).__name__,
            capabilities=self.capabilities(),
        )

    def _parse_input_to_command(self, raw_text: str) -> Optional[HudCommand]:
        text = raw_text.strip()
        if not text:
            return None
        snap = self._last_snapshot
        if snap is not None and snap.pending_confirmation is not None and not text.startswith("/"):
            return HudCommand("confirm_decision", {"raw_input": text})
        if text.startswith("/"):
            return parse_operator_slash_command(text, snap)
        sid = snap.active_session_uuid if snap is not None else ""
        return HudCommand("prompt", {"text": text, "session_uuid": sid})

    def _build_textual_app(self, initial_snapshot: HudSnapshot) -> Any:
        textual_app_mod = importlib.import_module("textual.app")
        AppBase = getattr(textual_app_mod, "App")
        widgets_mod = None
        try:
            widgets_mod = importlib.import_module("textual.widgets")
        except Exception:
            widgets_mod = None
        StaticWidget = getattr(widgets_mod, "Static", None) if widgets_mod else None
        InputWidget = getattr(widgets_mod, "Input", None) if widgets_mod else None
        engine_ref = self

        class _ModernAgentTextualApp(AppBase):
            CSS = POLICY_8_1_TCSS

            def compose(self) -> Any:
                header, transcript, status = format_textual_snapshot_sections(initial_snapshot)
                if StaticWidget is not None:
                    yield StaticWidget(header, id="header-bar")
                    yield StaticWidget(transcript, id="transcript-pane")
                    yield StaticWidget(status, id="status-bar")
                if InputWidget is not None:
                    yield InputWidget(placeholder="Prompt or /hud /engines /sessions /exit", id="prompt-input")

            def apply_snapshot(self, snapshot: HudSnapshot) -> None:
                header, transcript, status = format_textual_snapshot_sections(snapshot)
                query_one = getattr(self, "query_one", None)
                if not callable(query_one):
                    return
                for wid, content in (
                    ("#header-bar", header),
                    ("#transcript-pane", transcript),
                    ("#status-bar", status),
                ):
                    try:
                        widget = query_one(wid)
                        update_fn = getattr(widget, "update", None)
                        if callable(update_fn):
                            update_fn(content)
                    except Exception as _exc:
                        _AST_AUDIT_LOG.debug("suppressed error in %s:%d: %s", __name__, 207, _exc)

            async def on_input_submitted(self, event: Any) -> None:
                val = str(getattr(event, "value", ""))
                inp = getattr(event, "input", None)
                if inp is not None:
                    try:
                        inp.value = ""
                    except Exception as _exc:
                        _AST_AUDIT_LOG.debug("suppressed error in %s:%d: %s", __name__, 216, _exc)
                cmd = engine_ref._parse_input_to_command(val)
                if cmd is not None and engine_ref._command_sink is not None:
                    await engine_ref._command_sink(cmd)

        return _ModernAgentTextualApp()

    async def hud_start(
        self,
        initial_snapshot: HudSnapshot,
        command_sink: Callable[[HudCommand], Awaitable[None]],
    ) -> None:
        self._command_sink = command_sink
        self._last_snapshot = initial_snapshot
        self._app = self._build_textual_app(initial_snapshot)
        self._app_task = asyncio.create_task(self._app.run_async(inline=False))

    def render_snapshot(self, snapshot: HudSnapshot) -> None:
        self._last_snapshot = snapshot
        if self._app is not None:
            apply_fn = getattr(self._app, "apply_snapshot", None)
            if callable(apply_fn):
                try:
                    apply_fn(snapshot)
                except Exception as _exc:
                    _AST_AUDIT_LOG.debug("suppressed error in %s:%d: %s", __name__, 241, _exc)

    async def hud_stop(self) -> None:
        if self._app is not None:
            exit_fn = getattr(self._app, "exit", None)
            if callable(exit_fn):
                exit_fn()
        if self._app_task is not None and not self._app_task.done():
            self._app_task.cancel()
            try:
                await self._app_task
            except asyncio.CancelledError:
                pass
            except Exception as exc:  # noqa: BLE001
                import logging
                logging.getLogger("modern_agent.hud.textual").debug("textual app stop failed: %s", exc)
        self._app_task = None
        self._app = None

    async def hud_eject(self) -> None:
        await self.hud_stop()
        self._command_sink = None
