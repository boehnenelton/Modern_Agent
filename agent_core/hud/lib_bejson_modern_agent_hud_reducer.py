# Domains: [global, python, bejson105, libraries_105]
"""
lib_bejson_modern_agent_hud_reducer.py | Pure, clock-free, immutable state reducer for Tier 7 HUD (I7) | 10109 | 2026-12-02 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
"""
from __future__ import annotations

from dataclasses import replace
from typing import Tuple

from agent_core.lib_bejson_modern_agent_constants import (
    HUD_LOG_RING_MAX_ITEMS,
    HUD_TOOL_TIMELINE_MAX_ITEMS,
    HUD_TRANSCRIPT_RING_MAX_ITEMS,
)
from agent_core.spi.lib_bejson_modern_agent_hud_interfaces import (
    FEEDBACK_KIND_ERROR,
    FEEDBACK_KIND_INFO,
    FEEDBACK_KIND_SUCCESS,
    HUD_EVENT_BUS_DROPPED,
    HUD_EVENT_CHAT_EXPAND_TOGGLED,
    HUD_EVENT_CONFIRM_REQUESTED,
    HUD_EVENT_CONFIRM_RESOLVED,
    HUD_EVENT_ENGINE_SWAPPED,
    HUD_EVENT_FEEDBACK_SET,
    HUD_EVENT_GATE_CHANGED,
    HUD_EVENT_LOG_RECORD,
    HUD_EVENT_SESSION_CREATED,
    HUD_EVENT_SESSION_SELECTED,
    HUD_EVENT_SLOT_UPDATED,
    HUD_EVENT_STATE_CHANGED,
    HUD_EVENT_STREAM_DELTA,
    HUD_EVENT_THINKING_TOGGLED,
    HUD_EVENT_TOKEN_METRICS,
    HUD_EVENT_TOOL_COMPLETED,
    HUD_EVENT_TOOL_OUTPUT,
    HUD_EVENT_TOOL_STARTED,
    HUD_EVENT_TRANSCRIPT_CLEARED,
    HUD_EVENT_TURN_COMPLETED,
    HUD_EVENT_TURN_STARTED,
    HUD_EVENT_VIEWPORT_RESIZED,
    HudContextMetrics,
    HudEvent,
    HudFeedbackBanner,
    HudPendingConfirmation,
    HudSnapshot,
    HudToolActivityItem,
)

VERSION = 10109


def _hhmmss_from_utc(ts_utc: str) -> str:
    if not ts_utc:
        return "00:00:00"
    if "T" in ts_utc:
        part = ts_utc.split("T", 1)[1]
    elif " " in ts_utc:
        part = ts_utc.split(" ", 1)[1]
    else:
        part = ts_utc
    return part[:8] if len(part) >= 8 else part.ljust(8, "0")


def _cap_tail(items: Tuple, max_items: int) -> Tuple:
    if len(items) <= max_items:
        return items
    return items[-max_items:]


def reduce_hud_state(snapshot: HudSnapshot, event: HudEvent) -> HudSnapshot:
    """Pure state transition: zero I/O, zero time.*, dataclasses.replace() only."""
    p = event.payload
    et = event.event_type
    seq = event.event_seq if event.event_seq > snapshot.last_event_seq else snapshot.last_event_seq
    snap = replace(snapshot, last_event_seq=seq)

    if et == HUD_EVENT_SESSION_CREATED:
        sid = str(p.get("session_uuid") or event.session_uuid)
        known = snap.known_session_uuids
        if sid and sid not in known:
            known = known + (sid,)
        active = sid if (sid and not snap.active_session_uuid) else snap.active_session_uuid
        return replace(snap, active_session_uuid=active, known_session_uuids=known)

    if et == HUD_EVENT_SESSION_SELECTED:
        sid = str(p.get("session_uuid") or event.session_uuid)
        known = snap.known_session_uuids
        if sid and sid not in known:
            known = known + (sid,)
        transcript = snap.transcript
        if "transcript" in p and isinstance(p["transcript"], (list, tuple)):
            transcript = _cap_tail(
                tuple((str(r[0]), str(r[1]), str(r[2])) for r in p["transcript"]),
                HUD_TRANSCRIPT_RING_MAX_ITEMS,
            )
        return replace(snap, active_session_uuid=sid or snap.active_session_uuid,
                       known_session_uuids=known, transcript=transcript)

    if et == HUD_EVENT_STATE_CHANGED:
        new_state = str(p.get("state_enum") or p.get("target_state") or snap.agent_state)
        return replace(snap, agent_state=new_state)

    if et == HUD_EVENT_TURN_STARTED:
        prompt_text = str(p.get("prompt_text", ""))
        transcript = snap.transcript
        if prompt_text:
            transcript = _cap_tail(
                transcript + (("USER", _hhmmss_from_utc(event.ts_utc), prompt_text),),
                HUD_TRANSCRIPT_RING_MAX_ITEMS,
            )
        return replace(snap, transcript=transcript, tool_iteration_current=0)

    if et == HUD_EVENT_STREAM_DELTA:
        delta = str(p.get("delta_text", ""))
        if not delta:
            return snap
        ts = _hhmmss_from_utc(event.ts_utc)
        _max_stream_chars = 32768
        if snap.transcript and snap.transcript[-1][0] == "MODEL_STREAM":
            prev = snap.transcript[-1]
            combined = prev[2] + delta
            if len(combined) > _max_stream_chars:
                combined = combined[-_max_stream_chars:]
            updated = snap.transcript[:-1] + (("MODEL_STREAM", prev[1], combined),)
        else:
            clipped_delta = delta[-_max_stream_chars:] if len(delta) > _max_stream_chars else delta
            updated = _cap_tail(snap.transcript + (("MODEL_STREAM", ts, clipped_delta),), HUD_TRANSCRIPT_RING_MAX_ITEMS)
        return replace(snap, transcript=updated)

    if et == HUD_EVENT_TOKEN_METRICS:
        used = int(p.get("used_tokens", snap.context_metrics.used_tokens))
        max_tok = int(p.get("max_tokens", snap.context_metrics.max_tokens) or 128000)
        pct = float(p.get("used_percentage", (used / max_tok * 100.0) if max_tok > 0 else 0.0))
        shard_idx = int(p.get("active_shard_index", snap.context_metrics.active_shard_index))
        conf = str(p.get("confidence", event.confidence or snap.context_metrics.confidence))
        return replace(
            snap,
            context_metrics=HudContextMetrics(
                used_tokens=used,
                max_tokens=max_tok,
                used_percentage=min(100.0, max(0.0, pct)),
                confidence=conf,
                active_shard_index=shard_idx,
            ),
        )

    if et == HUD_EVENT_TURN_COMPLETED:
        final_text = str(p.get("final_text", ""))
        outcome_enum = str(p.get("outcome_enum", "COMPLETED"))
        tool_iters = int(p.get("tool_iterations", snap.tool_iteration_current))
        transcript = snap.transcript
        if final_text:
            if transcript and transcript[-1][0] == "MODEL_STREAM":
                transcript = transcript[:-1] + (("MODEL", _hhmmss_from_utc(event.ts_utc), final_text),)
            else:
                transcript = _cap_tail(
                    transcript + (("MODEL", _hhmmss_from_utc(event.ts_utc), final_text),),
                    HUD_TRANSCRIPT_RING_MAX_ITEMS,
                )
        fb = snap.feedback
        if outcome_enum == "COMPLETED":
            fb = HudFeedbackBanner(FEEDBACK_KIND_SUCCESS, "TURN COMPLETED", event.ts_monotonic)
        elif outcome_enum == "CANCELLED":
            fb = HudFeedbackBanner(FEEDBACK_KIND_INFO, "Turn cancelled.", event.ts_monotonic)
        else:
            err_code = p.get("error_code", 0)
            fb = HudFeedbackBanner(FEEDBACK_KIND_ERROR, f"turn failed (code {err_code})", event.ts_monotonic)
        return replace(snap, transcript=transcript, tool_iteration_current=tool_iters, feedback=fb)

    if et == HUD_EVENT_TOOL_STARTED:
        item = HudToolActivityItem(
            call_id=str(p.get("call_id", "")),
            tool_name=str(p.get("tool_name", "")),
            target_summary=str(p.get("target_summary", "")),
            status="RUNNING",
            started_monotonic=event.ts_monotonic,
            duration_ms=0,
            risk_level=str(p.get("risk_level", "LOW")),
            command_text=str(p.get("command_text", "")),
        )
        timeline = _cap_tail(snap.tool_timeline + (item,), HUD_TOOL_TIMELINE_MAX_ITEMS)
        return replace(snap, tool_timeline=timeline, tool_iteration_current=snap.tool_iteration_current + 1)

    if et == HUD_EVENT_TOOL_OUTPUT:
        output = str(p.get("output_preview", ""))
        if not output:
            return snap
        logs = _cap_tail(snap.recent_logs + (output,), HUD_LOG_RING_MAX_ITEMS)
        return replace(snap, recent_logs=logs)

    if et == HUD_EVENT_TOOL_COMPLETED:
        call_id = str(p.get("call_id", ""))
        status = str(p.get("status", "OK"))
        duration_ms = int(p.get("duration_ms", 0))
        updated_items = []
        matched = False
        for item in snap.tool_timeline:
            if item.call_id == call_id and not matched:
                updated_items.append(replace(item, status=status, duration_ms=duration_ms))
                matched = True
            else:
                updated_items.append(item)
        return replace(snap, tool_timeline=tuple(updated_items))

    if et == HUD_EVENT_CONFIRM_REQUESTED:
        pending = HudPendingConfirmation(
            request_id=str(p.get("request_id", "")),
            confirm_nonce=str(p.get("confirm_nonce", "")),
            session_uuid=str(p.get("session_uuid") or event.session_uuid),
            tool_name=str(p.get("tool_name", "")),
            risk_level=str(p.get("risk_level", "HIGH")),
            reason=str(p.get("reason", "")),
            sanitized_args_preview=str(p.get("sanitized_args_preview", "")),
            arm_after_monotonic=float(p.get("arm_after_monotonic", 0.0)),
            deadline_monotonic=float(p.get("deadline_monotonic", 0.0)),
        )
        return replace(snap, pending_confirmation=pending, gatekeeper_status="WAIT!")

    if et == HUD_EVENT_CONFIRM_RESOLVED:
        req_id = str(p.get("request_id", ""))
        status = str(p.get("status", ""))
        pending = snap.pending_confirmation
        if pending is not None and (not req_id or pending.request_id == req_id):
            pending = None
        fb = snap.feedback
        if status == "APPROVED":
            fb = HudFeedbackBanner(FEEDBACK_KIND_SUCCESS, "ACTION APPROVED", event.ts_monotonic)
        elif status in ("DECLINED", "TIMEOUT", "CANCELLED"):
            fb = HudFeedbackBanner(FEEDBACK_KIND_INFO, f"Confirmation {status.lower()}.", event.ts_monotonic)
        return replace(snap, pending_confirmation=pending, gatekeeper_status="ARMED", feedback=fb)

    if et == HUD_EVENT_ENGINE_SWAPPED:
        subsystem = str(p.get("subsystem", ""))
        component = str(p.get("component", ""))
        short_name = str(p.get("engine_short_name", ""))
        if subsystem == "provider" and component == "provider_transport" and short_name:
            return replace(
                snap,
                active_provider_engine=short_name,
                feedback=HudFeedbackBanner(FEEDBACK_KIND_SUCCESS, f"SWAPPED {short_name.upper()}", event.ts_monotonic),
            )
        return replace(
            snap,
            feedback=HudFeedbackBanner(FEEDBACK_KIND_SUCCESS, f"SWAPPED {component.upper()}", event.ts_monotonic),
        )

    if et == HUD_EVENT_GATE_CHANGED:
        return replace(snap, gatekeeper_status=str(p.get("gatekeeper_status", snap.gatekeeper_status)))

    if et == HUD_EVENT_LOG_RECORD:
        line = str(p.get("message", ""))
        if not line:
            return snap
        logs = _cap_tail(snap.recent_logs + (line,), HUD_LOG_RING_MAX_ITEMS)
        return replace(snap, recent_logs=logs)

    if et == HUD_EVENT_VIEWPORT_RESIZED:
        cols = int(p.get("cols", snap.capabilities.cols))
        rows = int(p.get("rows", snap.capabilities.rows))
        new_caps = replace(snap.capabilities, cols=cols, rows=rows)
        new_mode = str(p.get("viewport_mode", snap.viewport_mode))
        return replace(snap, capabilities=new_caps, viewport_mode=new_mode)

    if et == HUD_EVENT_FEEDBACK_SET:
        kind = str(p.get("kind", FEEDBACK_KIND_INFO))
        raw_msg = str(p.get("raw_message", ""))
        return replace(snap, feedback=HudFeedbackBanner(kind, raw_msg, event.ts_monotonic))

    if et == HUD_EVENT_SLOT_UPDATED:
        slot_id = str(p.get("slot_id", ""))
        badge = p.get("badge")
        summary_lines = p.get("summary_lines")
        new_slots = []
        for slot in snap.slots:
            if slot.slot_id == slot_id:
                new_slots.append(
                    replace(
                        slot,
                        telemetry_badge=str(badge)[:6] if badge is not None else slot.telemetry_badge,
                        summary_lines=tuple(str(x) for x in summary_lines) if summary_lines is not None else slot.summary_lines,
                    )
                )
            else:
                new_slots.append(slot)
        return replace(snap, slots=tuple(new_slots))

    if et == HUD_EVENT_BUS_DROPPED:
        dropped = int(p.get("dropped_count", 0))
        return replace(snap, dropped_event_count=snap.dropped_event_count + dropped)

    if et == HUD_EVENT_THINKING_TOGGLED:
        explicit = p.get("visible")
        new_vis = bool(explicit) if explicit is not None else (not snap.thinking_visible)
        return replace(snap, thinking_visible=new_vis)

    if et == HUD_EVENT_TRANSCRIPT_CLEARED:
        return replace(snap, transcript=())

    if et == HUD_EVENT_CHAT_EXPAND_TOGGLED:
        explicit = p.get("expanded")
        new_exp = bool(explicit) if explicit is not None else (not snap.responses_expanded)
        fb = HudFeedbackBanner(FEEDBACK_KIND_INFO, "Responses: EXPANDED." if new_exp else "Responses: COLLAPSED.", event.ts_monotonic)
        return replace(snap, responses_expanded=new_exp, feedback=fb)

    return snap
