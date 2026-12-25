# Domains: [global, python, bejson105, libraries_105]
"""
lib_bejson_modern_agent_hud_terminal_guard.py | Chaining SIGINT/SIGTERM/SIGHUP TerminalGuard with termios save/restore and atexit backstop (D12) | 10109 | 2026-12-02 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
"""
from __future__ import annotations
import logging
_AST_AUDIT_LOG = logging.getLogger(__name__)

import atexit
import signal
import sys
import time
from typing import Any, Callable, Dict, Optional

try:
    import termios
except ImportError:  # pragma: no cover
    termios = None  # type: ignore

from agent_core.lib_bejson_modern_agent_constants import HUD_DOUBLE_INTERRUPT_WINDOW_SEC

VERSION = 10109
TERMINAL_RESET_SEQUENCE = "\033[r\033[?1049l\033[?25h\033[0m\n"


class TerminalGuard:
    """Saves/restores termios state idempotently and chains OS signal handlers."""

    def __init__(
        self,
        stdin_stream=None,
        stdout_stream=None,
        *,
        on_interrupt: Optional[Callable[[], None]] = None,
        on_double_interrupt_quit: Optional[Callable[[], None]] = None,
        is_idle_fn: Optional[Callable[[], bool]] = None,
        clock_fn: Optional[Callable[[], float]] = None,
    ):
        self._stdin = stdin_stream if stdin_stream is not None else sys.stdin
        self._stdout = stdout_stream if stdout_stream is not None else sys.stdout
        self._on_interrupt = on_interrupt
        self._on_double_interrupt_quit = on_double_interrupt_quit
        self._is_idle_fn = is_idle_fn
        self._clock = clock_fn or time.monotonic

        self._saved_termios: Any = None
        self._stdin_fd: Optional[int] = None
        self._prior_signals: Dict[int, Any] = {}
        self._prior_excepthook: Any = None
        self._installed = False
        self._restored = False
        self._last_idle_sigint_ts: float = 0.0

    def install(self, *, install_signals: bool = True) -> None:
        if self._installed:
            return
        self._installed = True
        self._restored = False

        if termios is not None:
            try:
                fd = self._stdin.fileno()
                if self._stdin.isatty():
                    self._saved_termios = termios.tcgetattr(fd)
                    self._stdin_fd = fd
            except Exception:
                self._saved_termios = None
                self._stdin_fd = None

        atexit.register(self.restore)
        self._prior_excepthook = sys.excepthook
        sys.excepthook = self._chained_excepthook

        if install_signals:
            for sig in (signal.SIGINT, signal.SIGTERM, getattr(signal, "SIGHUP", None)):
                if sig is None:
                    continue
                try:
                    self._prior_signals[sig] = signal.getsignal(sig)
                    signal.signal(sig, self._chained_signal_handler)
                except (ValueError, OSError):
                    pass

    def _chained_excepthook(self, exc_type, exc_value, exc_tb) -> None:
        self.restore()
        if callable(self._prior_excepthook):
            self._prior_excepthook(exc_type, exc_value, exc_tb)

    def handle_sigint(self) -> str:
        """Process a SIGINT event; returns 'quit' or 'interrupt'."""
        now = self._clock()
        is_idle = bool(self._is_idle_fn()) if callable(self._is_idle_fn) else True
        if is_idle and self._last_idle_sigint_ts > 0.0 and (now - self._last_idle_sigint_ts) <= HUD_DOUBLE_INTERRUPT_WINDOW_SEC:
            self._last_idle_sigint_ts = 0.0
            self.restore()
            if callable(self._on_double_interrupt_quit):
                self._on_double_interrupt_quit()
            return "quit"
        if is_idle:
            self._last_idle_sigint_ts = now
        else:
            self._last_idle_sigint_ts = 0.0
        if callable(self._on_interrupt):
            self._on_interrupt()
        return "interrupt"

    def _chained_signal_handler(self, signum: int, frame: Any) -> None:
        if signum == signal.SIGINT:
            action = self.handle_sigint()
            if action == "quit":
                return
            if self._on_interrupt is not None:
                return
        self.restore()
        prior = self._prior_signals.get(signum)
        if callable(prior):
            prior(signum, frame)

    def restore(self) -> None:
        if self._restored:
            return
        self._restored = True
        if termios is not None and self._saved_termios is not None and self._stdin_fd is not None:
            try:
                termios.tcsetattr(self._stdin_fd, termios.TCSADRAIN, self._saved_termios)
            except Exception as _exc:
                _AST_AUDIT_LOG.debug("suppressed error in %s:%d: %s", __name__, 124, _exc)
        try:
            self._stdout.write(TERMINAL_RESET_SEQUENCE)
            self._stdout.flush()
        except Exception as _exc:
            _AST_AUDIT_LOG.debug("suppressed error in %s:%d: %s", __name__, 129, _exc)

    def uninstall(self) -> None:
        self.restore()
        if not self._installed:
            return
        for sig, prior in list(self._prior_signals.items()):
            try:
                signal.signal(sig, prior)
            except (ValueError, OSError):
                pass
        self._prior_signals.clear()
        if self._prior_excepthook is not None and sys.excepthook == self._chained_excepthook:
            sys.excepthook = self._prior_excepthook
        try:
            atexit.unregister(self.restore)
        except Exception as _exc:
            _AST_AUDIT_LOG.debug("suppressed error in %s:%d: %s", __name__, 146, _exc)
        self._installed = False
