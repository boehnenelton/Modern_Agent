# Domains: [global, python, bejson105, libraries_105]
"""
lib_bejson_modern_agent_engine_hud_bus_async.py | Thread-safe bounded ring TelemetryBusEngine with HudRedactor, MappingProxyType payloads, and drop-accounted gap markers (I14/H7) | 10109 | 2026-12-03 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | c9756113-a1bf-4a26-93a7-066a41f0b814
"""
from __future__ import annotations

import asyncio
import datetime
import secrets
import threading
import logging
import time
from collections import deque
from dataclasses import replace
from types import MappingProxyType
from typing import Callable, Deque, Dict, List, Optional, Tuple

from agent_core.hud.lib_bejson_modern_agent_hud_redactor import HudRedactor
from agent_core.lib_bejson_modern_agent_constants import HUD_EVENT_QUEUE_MAXSIZE
from agent_core.spi.lib_bejson_modern_agent_hud_interfaces import (
    HUD_EVENT_BUS_DROPPED,
    HudEvent,
    TelemetryBusInterface,
)
from agent_core.spi.lib_bejson_modern_agent_interfaces import EngineHealthReport

LOGGER = logging.getLogger("modern_agent.hud.bus")
VERSION = 10109


def _utc_now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


class AsyncRingTelemetryBusEngine(TelemetryBusInterface):
    """Bounded, thread-safe, drop-accounted telemetry bus for Tier 7 HUD."""

    def __init__(
        self,
        maxsize: int = HUD_EVENT_QUEUE_MAXSIZE,
        redactor: Optional[HudRedactor] = None,
        history_cap: int = 256,
        **ignored,
    ):
        self._maxsize = max(1, int(maxsize))
        self._redactor = redactor or HudRedactor()
        self._lock = threading.Lock()
        self._seq = 0
        self._dropped_total = 0
        self._subscriber_error_count = 0
        self._pending_gap_count = 0
        self._pending_gap_first = 0
        self._pending_gap_last = 0
        self._queue: Deque[HudEvent] = deque()
        self._pre_attach_ring: Deque[HudEvent] = deque(maxlen=max(1, int(history_cap)))
        self._subscribers: Dict[str, Callable[[HudEvent], None]] = {}
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._loop_thread_id: Optional[int] = None
        self._drain_scheduled = False
        self._closed = False

    def bind_loop(self, loop: Optional[asyncio.AbstractEventLoop] = None) -> None:
        if loop is None:
            try:
                loop = asyncio.get_running_loop()
            except RuntimeError:
                loop = None
        with self._lock:
            self._loop = loop
            self._loop_thread_id = threading.get_ident() if loop is not None else None

    def register_secret(self, secret: str) -> None:
        self._redactor.register_secret(secret)

    def health_check(self) -> EngineHealthReport:
        return EngineHealthReport(
            healthy=not self._closed,
            engine_name=type(self).__name__,
            reason_text="" if not self._closed else "bus closed",
            capabilities=self.capabilities(),
        )

    def capabilities(self) -> Tuple[str, ...]:
        return ("async_ring", "thread_safe", "drop_accounted", "redacted")

    def _prepare_event(self, event: HudEvent) -> HudEvent:
        redacted_payload = self._redactor.redact_value(dict(event.payload))
        frozen_payload = MappingProxyType(redacted_payload)
        ts_mono = event.ts_monotonic if event.ts_monotonic > 0.0 else time.monotonic()
        ts_utc = event.ts_utc if event.ts_utc else _utc_now_iso()
        return replace(
            event,
            ts_monotonic=ts_mono,
            ts_utc=ts_utc,
            event_seq=0,
            payload=frozen_payload,
        )

    def _enqueue_locked(self, prepared: HudEvent) -> bool:
        if self._closed:
            return False
        if len(self._queue) >= self._maxsize:
            self._seq += 1
            self._dropped_total += 1
            self._pending_gap_count += 1
            if self._pending_gap_first == 0:
                self._pending_gap_first = self._seq
            self._pending_gap_last = self._seq
            return False
        # Emit any pending drop marker BEFORE stamping the incoming event so event_seq stays strictly monotonic
        if self._pending_gap_count > 0 and len(self._queue) + 1 < self._maxsize:
            self._seq += 1
            marker = HudEvent(
                ts_monotonic=time.monotonic(),
                ts_utc=_utc_now_iso(),
                event_seq=self._seq,
                session_uuid=prepared.session_uuid,
                tier_origin="T7",
                event_type=HUD_EVENT_BUS_DROPPED,
                status="WARN",
                payload=MappingProxyType({
                    "dropped_count": self._pending_gap_count,
                    "seq_gap": [self._pending_gap_first, self._pending_gap_last],
                }),
            )
            self._pending_gap_count = 0
            self._pending_gap_first = 0
            self._pending_gap_last = 0
            self._queue.append(marker)
            self._pre_attach_ring.append(marker)
        self._seq += 1
        stamped = replace(prepared, event_seq=self._seq)
        self._queue.append(stamped)
        self._pre_attach_ring.append(stamped)
        if self._loop is not None and not self._loop.is_closed() and self._subscribers and not self._drain_scheduled:
            self._drain_scheduled = True
            try:
                self._loop.call_soon(self._scheduled_drain)
            except RuntimeError:
                self._drain_scheduled = False
        return True

    def emit_nowait(self, event: HudEvent) -> bool:
        with self._lock:
            if self._closed:
                return False
            loop = self._loop
            loop_tid = self._loop_thread_id
            stamped = self._prepare_event(event)
            # Off-loop thread marshaling (I14)
            if loop is not None and loop_tid is not None and threading.get_ident() != loop_tid:
                if loop.is_closed():
                    return False
                try:
                    loop.call_soon_threadsafe(self._marshal_on_loop, stamped)
                    return True
                except RuntimeError:
                    return False
            return self._enqueue_locked(stamped)

    def _marshal_on_loop(self, stamped: HudEvent) -> None:
        with self._lock:
            self._enqueue_locked(stamped)

    def _scheduled_drain(self) -> None:
        with self._lock:
            self._drain_scheduled = False
        self.drain_sync()

    def subscribe(self, callback: Callable[[HudEvent], None], *, replay_pre_attach: bool = False) -> str:
        sub_id = secrets.token_hex(6)
        pre_events: List[HudEvent] = []
        with self._lock:
            self._subscribers[sub_id] = callback
            if replay_pre_attach:
                queued_seqs = {ev.event_seq for ev in self._queue}
                pre_events = [ev for ev in self._pre_attach_ring if ev.event_seq not in queued_seqs]
        for ev in pre_events:
            try:
                callback(ev)
            except Exception as exc:
                with self._lock:
                    self._subscriber_error_count += 1
                LOGGER.debug("HUD pre-attach subscriber callback failed: %s", exc, exc_info=True)
        return sub_id

    def unsubscribe(self, subscription_id: str) -> None:
        with self._lock:
            self._subscribers.pop(subscription_id, None)

    def dropped_event_count(self) -> int:
        with self._lock:
            return self._dropped_total

    def subscriber_error_count(self) -> int:
        """Return cumulative exceptions raised by HUD event subscribers."""
        with self._lock:
            return self._subscriber_error_count

    def drain_sync(self) -> int:
        """Deliver all queued events (and any pending drop marker) in sequence order."""
        batch: List[HudEvent] = []
        with self._lock:
            while self._queue:
                batch.append(self._queue.popleft())
            if self._pending_gap_count > 0:
                self._seq += 1
                marker = HudEvent(
                    ts_monotonic=time.monotonic(),
                    ts_utc=_utc_now_iso(),
                    event_seq=self._seq,
                    session_uuid="",
                    tier_origin="T7",
                    event_type=HUD_EVENT_BUS_DROPPED,
                    status="WARN",
                    payload=MappingProxyType({
                        "dropped_count": self._pending_gap_count,
                        "seq_gap": [self._pending_gap_first, self._pending_gap_last],
                    }),
                )
                self._pending_gap_count = 0
                self._pending_gap_first = 0
                self._pending_gap_last = 0
                batch.append(marker)
            subs = list(self._subscribers.values())
        for ev in batch:
            for cb in subs:
                try:
                    cb(ev)
                except Exception as exc:
                    with self._lock:
                        self._subscriber_error_count += 1
                    LOGGER.debug("HUD subscriber callback failed: %s", exc, exc_info=True)
        return len(batch)

    async def drain(self) -> None:
        self.drain_sync()

    async def close(self) -> None:
        self.drain_sync()
        with self._lock:
            self._closed = True
            self._subscribers.clear()
