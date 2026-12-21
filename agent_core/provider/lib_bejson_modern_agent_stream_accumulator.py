# Domains: [global, python, data_bejson, libraries_105]
"""
lib_bejson_modern_agent_stream_accumulator.py | Bounded stream accumulator enforcing pinned, narrative, line, and deadline caps | 10102 | 2026-11-17 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
"""
import time
from typing import List

from agent_core.lib_bejson_modern_agent_errors import (
    E_AGENT_STREAM_DEADLINE, E_AGENT_STREAM_OVERFLOW, AgentError,
)

VERSION = 10102
DEFAULT_PINNED_CAP_BYTES = 262144       # 256 KiB for tool calls / structured metadata
DEFAULT_NARRATIVE_CAP_BYTES = 2097152   # 2 MiB for narrative text
DEFAULT_LINE_CAP_BYTES = 1048576        # 1 MiB per single stream line/frame
DEFAULT_STREAM_DEADLINE_SECONDS = 300.0


class BoundedStreamAccumulator:
    """Accumulates provider response chunks under hard byte and deadline ceilings."""

    def __init__(self, pinned_cap_bytes: int = DEFAULT_PINNED_CAP_BYTES,
                 narrative_cap_bytes: int = DEFAULT_NARRATIVE_CAP_BYTES,
                 line_cap_bytes: int = DEFAULT_LINE_CAP_BYTES,
                 deadline_seconds: float = DEFAULT_STREAM_DEADLINE_SECONDS):
        self.pinned_cap_bytes = pinned_cap_bytes
        self.narrative_cap_bytes = narrative_cap_bytes
        self.line_cap_bytes = line_cap_bytes
        self.deadline_seconds = deadline_seconds
        self._started_monotonic = time.monotonic()
        self._narrative_chunks: List[bytes] = []
        self._pinned_chunks: List[bytes] = []
        self._narrative_bytes_count = 0
        self._pinned_bytes_count = 0

    def check_deadline(self) -> None:
        if (time.monotonic() - self._started_monotonic) > self.deadline_seconds:
            raise AgentError(
                f"stream deadline of {self.deadline_seconds}s exceeded",
                E_AGENT_STREAM_DEADLINE,
            )

    def feed_line(self, raw_line_bytes: bytes) -> bytes:
        self.check_deadline()
        if len(raw_line_bytes) > self.line_cap_bytes:
            raise AgentError(
                f"stream line size {len(raw_line_bytes)} exceeds line cap {self.line_cap_bytes}",
                E_AGENT_STREAM_OVERFLOW,
            )
        return raw_line_bytes

    def append_narrative(self, text_fragment: str) -> None:
        self.check_deadline()
        encoded = text_fragment.encode("utf-8")
        if self._narrative_bytes_count + len(encoded) > self.narrative_cap_bytes:
            raise AgentError(
                f"narrative stream exceeded cap of {self.narrative_cap_bytes} bytes",
                E_AGENT_STREAM_OVERFLOW,
            )
        self._narrative_chunks.append(encoded)
        self._narrative_bytes_count += len(encoded)

    def append_pinned(self, pinned_bytes: bytes) -> None:
        self.check_deadline()
        if self._pinned_bytes_count + len(pinned_bytes) > self.pinned_cap_bytes:
            raise AgentError(
                f"pinned metadata stream exceeded cap of {self.pinned_cap_bytes} bytes",
                E_AGENT_STREAM_OVERFLOW,
            )
        self._pinned_chunks.append(pinned_bytes)
        self._pinned_bytes_count += len(pinned_bytes)

    def narrative_text(self) -> str:
        return b"".join(self._narrative_chunks).decode("utf-8", errors="replace")

    def pinned_bytes(self) -> bytes:
        return b"".join(self._pinned_chunks)
