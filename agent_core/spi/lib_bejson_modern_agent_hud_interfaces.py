# Domains: [global, python, bejson105, libraries_105]
"""
lib_bejson_modern_agent_hud_interfaces.py | Tier 7 HUD SPI (Rev 4) — imports base SPI only, zero engine/registry imports | 10110 | 2026-12-18 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | abf210a8-f65a-4694-9aa6-39ae7721e737
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Mapping, Optional, Tuple

from agent_core.spi.lib_bejson_modern_agent_interfaces import (
    AGENT_STATE_IDLE, EngineLifecycleMixin,
)

VERSION = 10110

HUD_EVENT_SESSION_CREATED = "session.created"
HUD_EVENT_SESSION_SELECTED = "session.selected"
HUD_EVENT_STATE_CHANGED = "session.state_changed"
HUD_EVENT_TURN_STARTED = "turn.started"
HUD_EVENT_STREAM_DELTA = "provider.stream_delta"      # optional seam; capability-gated only
HUD_EVENT_TOKEN_METRICS = "provider.token_metrics"
HUD_EVENT_TURN_COMPLETED = "turn.completed"
HUD_EVENT_TOOL_STARTED = "action.tool_started"
HUD_EVENT_TOOL_OUTPUT = "action.tool_output"
HUD_EVENT_TOOL_COMPLETED = "action.tool_completed"
HUD_EVENT_CONFIRM_REQUESTED = "action.confirm_requested"
HUD_EVENT_CONFIRM_RESOLVED = "action.confirm_resolved"
HUD_EVENT_ENGINE_SWAPPED = "router.engine_swapped"
HUD_EVENT_GATE_CHANGED = "router.gate_changed"
HUD_EVENT_LOG_RECORD = "runtime.log_record"
HUD_EVENT_VIEWPORT_RESIZED = "hud.viewport_resized"
HUD_EVENT_FEEDBACK_SET = "hud.feedback_set"
HUD_EVENT_SLOT_UPDATED = "hud.slot_updated"
HUD_EVENT_BUS_DROPPED = "hud.bus_dropped"             # gap marker (I14)
HUD_EVENT_THINKING_TOGGLED = "hud.thinking_toggled"
HUD_EVENT_TRANSCRIPT_CLEARED = "hud.transcript_cleared"
HUD_EVENT_CHAT_EXPAND_TOGGLED = "hud.chat_expand_toggled"

FEEDBACK_KIND_SUCCESS = "SUCCESS"   # Law 3: [✓] Bold White ALL CAPS
FEEDBACK_KIND_ERROR = "ERROR"       # Law 3: [X] Bold Red lowercase
FEEDBACK_KIND_INFO = "INFO"         # Law 3: [*] Neutral White mixed case


@dataclass(frozen=True)
class TerminalCapabilities:
    is_tty: bool
    cols: int
    rows: int
    color_depth: int                 # 0 | 16 | 256 | 16777216
    supports_decstbm: bool
    supports_alt_screen: bool
    supports_sync_output: bool       # DEC mode 2026
    is_termux: bool
    is_tmux_or_screen: bool


@dataclass(frozen=True)
class HudEvent:
    ts_monotonic: float              # bus stamps if 0.0
    ts_utc: str                      # bus stamps if ""
    event_seq: int                   # bus assigns monotonic seq at emit; emitters pass 0
    session_uuid: str
    tier_origin: str                 # "T1".."T7"
    event_type: str
    status: str = "OK"               # OK | RUNNING | WARN | ERROR
    confidence: str = "official"     # official | high | medium | estimated
    payload: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class HudFeedbackBanner:
    kind: str
    raw_message: str
    ts_monotonic: float = 0.0


@dataclass(frozen=True)
class HudToolActivityItem:
    call_id: str
    tool_name: str
    target_summary: str
    status: str                      # RUNNING | OK | DECLINED | ERROR
    started_monotonic: float
    duration_ms: int = 0
    risk_level: str = "LOW"
    command_text: str = ""


@dataclass(frozen=True)
class HudPendingConfirmation:
    request_id: str                  # secrets.token_hex(8), fresh per request
    confirm_nonce: str               # sha256(request_id)[:3]
    session_uuid: str
    tool_name: str
    risk_level: str
    reason: str
    sanitized_args_preview: str
    arm_after_monotonic: float
    deadline_monotonic: float


@dataclass(frozen=True)
class HudContextMetrics:
    used_tokens: int = 0
    max_tokens: int = 128000
    used_percentage: float = 0.0
    confidence: str = "estimated"
    active_shard_index: int = 1


@dataclass(frozen=True)
class HudSlotViewModel:
    slot_id: str
    router_component_name: str
    mobile_hotkey: str
    mobile_label: str
    desktop_title: str
    telemetry_col_header: str        # metadata only (D15)
    telemetry_badge: str             # <= 6 chars; GATED > STGD > live
    is_staged: bool
    parent_subsystem_gate: str
    summary_lines: Tuple[str, ...] = ()


@dataclass(frozen=True)
class HudSnapshot:
    version_tag: str                 # constants.PROJECT_VERSION
    viewport_mode: str
    capabilities: TerminalCapabilities
    active_session_uuid: str
    known_session_uuids: Tuple[str, ...]
    agent_state: str = AGENT_STATE_IDLE
    active_model_name: str = "Gemini_3_8_Flash"
    active_provider_engine: str = "aicore"
    tool_iteration_current: int = 0
    tool_iteration_max: int = 16
    gatekeeper_status: str = "ARMED"
    context_metrics: HudContextMetrics = field(default_factory=HudContextMetrics)
    feedback: HudFeedbackBanner = field(
        default_factory=lambda: HudFeedbackBanner(FEEDBACK_KIND_INFO, "Ready.")
    )
    transcript: Tuple[Tuple[str, str, str], ...] = ()   # (role, ts_hhmmss from event.ts_utc, text)
    tool_timeline: Tuple[HudToolActivityItem, ...] = ()
    pending_confirmation: Optional[HudPendingConfirmation] = None
    active_slot_id: str = "slot.conversation"
    slots: Tuple[HudSlotViewModel, ...] = ()
    recent_logs: Tuple[str, ...] = ()
    engine_inventory: Tuple[Tuple[str, str, str, str], ...] = ()
    thinking_visible: bool = False
    dropped_event_count: int = 0     # H7 drop accounting surfaced in snapshot
    last_event_seq: int = 0
    working_directory: str = ""
    responses_expanded: bool = True


@dataclass(frozen=True)
class HudCommand:
    command_type: str
    # "prompt" | "switch_viewport" | "swap_engine" | "select_session" | "new_session"
    # | "resume_session" (PR 4) | "confirm_decision" | "cancel_turn" | "select_slot"
    # | "refresh" | "quit" | "toggle_thinking" | "clear_transcript"
    payload: Mapping[str, Any] = field(default_factory=dict)


class TelemetryBusInterface(EngineLifecycleMixin, ABC):
    @abstractmethod
    def emit_nowait(self, event: HudEvent) -> bool: ...

    @abstractmethod
    def subscribe(self, callback: Callable[[HudEvent], None]) -> str: ...

    @abstractmethod
    def unsubscribe(self, subscription_id: str) -> None: ...

    @abstractmethod
    def dropped_event_count(self) -> int: ...

    @abstractmethod
    async def drain(self) -> None: ...


class HudPanelSlotInterface(EngineLifecycleMixin, ABC):
    @abstractmethod
    def slot_id(self) -> str: ...

    @abstractmethod
    def telemetry_badge(self, snapshot: HudSnapshot) -> str: ...

    @abstractmethod
    def render_mobile_submenu_lines(self, snapshot: HudSnapshot, max_width: int) -> Tuple[str, ...]: ...

    @abstractmethod
    def render_desktop_pane_lines(self, snapshot: HudSnapshot, width: int, height: int) -> Tuple[str, ...]: ...

    @abstractmethod
    def handle_slot_input(self, raw_input: str, snapshot: HudSnapshot) -> Optional[HudCommand]: ...


class HudEngineInterface(EngineLifecycleMixin, ABC):
    @abstractmethod
    def engine_mode_id(self) -> str: ...

    @abstractmethod
    async def hud_start(
        self,
        initial_snapshot: HudSnapshot,
        command_sink: Callable[[HudCommand], Awaitable[None]],
    ) -> None: ...

    @abstractmethod
    def render_snapshot(self, snapshot: HudSnapshot) -> None: ...

    @abstractmethod
    async def hud_stop(self) -> None: ...

    @abstractmethod
    async def hud_eject(self) -> None: ...
