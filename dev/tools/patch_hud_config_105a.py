#!/usr/bin/env python3
# Domains: [global, python, data_bejson, libraries_105]
"""patch_hud_config_105a.py | Rev 5 idempotent additive strict BEJSON 105a patcher for Tier 7 HUD.
Strict BEJSON 105a typed primitive rows (setting_value_type + string setting_value + record_uuid).
All 9 slot rows, 3 renderer .fallbacks arrays, 4 core .wrappers rows (merge-append, never silent-skip).
verify() checks decoded native types for every boolean and expected values under --strict-defaults (C1).
Writes via the repository atomic writer. Never touches non-HUD rows. | 10110 | 2026-12-18 | Elton Boehnen - boehnenelton2024@gmail.com - boehnenelton2024.pages.dev - github.com/boehnenelton | 0f46ad62-10d8-4dab-b268-f5abfa5da6b0
"""
from __future__ import annotations

import argparse
import importlib
import json
import sys
import uuid
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))
sys.dont_write_bytecode = True

from agent_core.primitives.lib_bejson_modern_agent_atomic_writer import write_document_atomically  # noqa: E402
from agent_core.primitives.lib_bejson_modern_agent_config import (  # noqa: E402
    ModularConfig, decode_setting_value, encode_setting_value,
)
from agent_core.primitives.lib_bejson_modern_agent_core_bootstrap import (  # noqa: E402
    core_create_105a, core_get_field_map, core_serialize, core_validate_file,
)

VERSION = 10110
DEFAULT_CONFIG = PROJECT_ROOT / "config" / "config.json"
CATALOG_PATH = PROJECT_ROOT / "config" / "engine_catalog.105a.bejson"
SLOTS_PATH = PROJECT_ROOT / "config" / "hud_slots.105a.bejson"

H = "agent_core.engines.hud."
BUS = H + "lib_bejson_modern_agent_engine_hud_bus_async.AsyncRingTelemetryBusEngine"
HEADLESS = H + "lib_bejson_modern_agent_engine_hud_headless_cli.HeadlessCliHudEngine"
MOBILE = H + "lib_bejson_modern_agent_engine_hud_mobile_tuipref.MobileTuiPrefHudEngine"
DESKTOP = H + "lib_bejson_modern_agent_engine_hud_desktop_decstbm.DesktopDecstbmHudEngine"
TEXTUAL = H + "lib_bejson_modern_agent_engine_hud_desktop_textual.DesktopTextualHudEngine"
PLACEHOLDER = H + "slots.lib_bejson_modern_agent_engine_hud_slot_placeholder.PlaceholderSlotEngine"
WRAP = H + "wrappers.lib_bejson_modern_agent_engine_hud_wrap_"
SLOT = H + "slots.lib_bejson_modern_agent_engine_hud_slot_"

SLOT_COMPONENTS = (
    "slot_conversation", "slot_sessions", "slot_engine_router", "slot_gatekeeper",
    "slot_context_bubble", "slot_job_runner", "slot_subagents", "slot_mfdb_logs",
    "slot_config_gates",
)

ACTIVE_SLOT_PROMOTIONS = {
    "component.hud.slot_conversation.implementation": SLOT + "conversation.ConversationSlotEngine",
    "component.hud.slot_sessions.implementation": SLOT + "sessions.SessionsSlotEngine",
    "component.hud.slot_engine_router.implementation": SLOT + "engine_router.EngineRouterSlotEngine",
    "component.hud.slot_gatekeeper.implementation": SLOT + "gatekeeper.GatekeeperSlotEngine",
    "component.hud.slot_context_bubble.implementation": SLOT + "context_bubble.ContextBubbleSlotEngine",
    "component.hud.slot_job_runner.implementation": SLOT + "job_runner.JobRunnerSlotEngine",
    "component.hud.slot_mfdb_logs.implementation": SLOT + "mfdb_logs.MfdbLogsSlotEngine",
    "component.hud.slot_config_gates.implementation": SLOT + "config_gates.ConfigGatesSlotEngine",
}

HUD_CONFIG_ROWS = [
    ("subsystem.hud.enabled", True, "SUBSYSTEM", "Master enable gate for Tier 7 HUD."),
    ("component.hud.telemetry_bus.enabled", True, "COMPONENT", "Enable Tier 7 telemetry bus."),
    ("component.hud.telemetry_bus.implementation", BUS, "COMPONENT", "TelemetryBusInterface engine."),
    ("component.hud.renderer_headless.enabled", True, "COMPONENT", "Enable headless HUD."),
    ("component.hud.renderer_headless.implementation", HEADLESS, "COMPONENT", "Headless CLI HUD renderer."),
    ("component.hud.renderer_mobile.enabled", True, "COMPONENT", "Enable Mobile TUI-PREF HUD."),
    ("component.hud.renderer_mobile.implementation", MOBILE, "COMPONENT", "Mobile TUI-PREF HUD renderer."),
    ("component.hud.renderer_desktop.enabled", True, "COMPONENT", "Enable DECSTBM Desktop HUD."),
    ("component.hud.renderer_desktop.implementation", DESKTOP, "COMPONENT", "Stdlib DECSTBM Desktop HUD renderer."),
    ("component.hud.renderer_desktop_textual.enabled", True, "COMPONENT", "Enable optional Textual HUD."),
    ("component.hud.renderer_desktop_textual.implementation", TEXTUAL, "COMPONENT", "Optional Textual Desktop HUD renderer."),
    ("component.hud.slot_placeholder.enabled", True, "COMPONENT", "Enable placeholder slot engine."),
    ("component.hud.slot_placeholder.implementation", PLACEHOLDER, "COMPONENT", "PlaceholderSlotEngine for STGD/unbuilt slots."),
    ("hud.viewport.mode", "auto", "EXECUTION", "Viewport: auto|mobile|desktop|desktop-textual|headless."),
    ("hud.alt_screen_mode", "default", "EXECUTION", "Alt-screen policy: default|always|never."),
    ("hud.color.policy_8_1_accent", "#DE2626", "EXECUTION", "Policy 8.1 red accent hex."),
    ("hud.color.force_16_color", False, "EXECUTION", "Force 16-color ANSI fallback."),
    ("hud.osc_title_enabled", True, "EXECUTION", "Emit OSC 0 window titles in Desktop modes."),
    ("hud.replay_log_enabled", True, "EXECUTION", "Write redacted HudEvents to registered hud_replay ledger."),
    ("hud.refresh_hz", 10, "EXECUTION", "RenderScheduler Hz; clamped to HUD_MAX_REFRESH_HZ."),
    ("hud.strict_tuipref_width_guard", False, "EXECUTION", "Raise E581 on overflow (tests)."),
]
for _slot in SLOT_COMPONENTS:
    HUD_CONFIG_ROWS.append((f"component.hud.{_slot}.enabled", True, "COMPONENT", f"Enable {_slot}."))
    HUD_CONFIG_ROWS.append((f"component.hud.{_slot}.implementation", PLACEHOLDER, "COMPONENT",
                            f"{_slot} engine (placeholder until promoted)."))
HUD_CONFIG_ROWS += [
    ("component.hud.renderer_mobile.fallbacks", [HEADLESS], "COMPONENT", "Mobile renderer fallback chain."),
    ("component.hud.renderer_desktop.fallbacks", [MOBILE, HEADLESS], "COMPONENT", "Desktop renderer fallback chain."),
    ("component.hud.renderer_desktop_textual.fallbacks", [DESKTOP, MOBILE, HEADLESS], "COMPONENT",
     "Textual renderer fallback chain."),
    ("component.session.session_manager.wrappers", [WRAP + "session.SessionTelemetryWrapper"], "COMPONENT",
     "HUD telemetry wrapper (D11 wrappers-only)."),
    ("component.provider.provider_transport.wrappers", [WRAP + "provider.ProviderTelemetryWrapper"], "COMPONENT",
     "HUD telemetry wrapper (D11)."),
    ("component.action.tool_executor.wrappers", [WRAP + "tool.ToolTelemetryWrapper"], "COMPONENT",
     "HUD telemetry wrapper (D11)."),
    ("component.event_loop.orchestrator.wrappers", [WRAP + "orchestrator.OrchestratorTelemetryWrapper"], "COMPONENT",
     "HUD telemetry wrapper (D11)."),
]

HUD_CATALOG_ROWS = [
    ("hud.bus.async_ring", "hud", "telemetry_bus", BUS, "engine", "active_baseline",
     "Bounded thread-safe async ring TelemetryBusEngine with redaction and drop accounting."),
    ("hud.renderer.headless_cli", "hud", "renderer_headless", HEADLESS, "engine", "active_baseline",
     "49-col CLI and NDJSON headless HUD renderer."),
    ("hud.renderer.mobile_tuipref", "hud", "renderer_mobile", MOBILE, "engine", "active_baseline",
     "57-col Mobile TUI-PREF 7-Laws HUD renderer with cbreak input buffer."),
    ("hud.renderer.desktop_decstbm", "hud", "renderer_desktop", DESKTOP, "engine", "active_baseline",
     "Stdlib DECSTBM Desktop HUD renderer (>=80 cols, >=12 rows)."),
    ("hud.renderer.desktop_textual", "hud", "renderer_desktop_textual", TEXTUAL, "engine", "opt_in_available",
     "Optional Textual Desktop HUD renderer (>=100 cols, textual>=8.0.0)."),
    ("hud.slot.placeholder", "hud", "slot_placeholder", PLACEHOLDER, "engine", "active_baseline",
     "PlaceholderSlotEngine for staged or unbuilt HUD panel slots."),
    ("hud.slot.conversation", "hud", "slot_conversation", SLOT + "conversation.ConversationSlotEngine",
     "engine", "active_baseline", "Conversation slot: turn prompts, responses, and tool timeline."),
    ("hud.slot.sessions", "hud", "slot_sessions", SLOT + "sessions.SessionsSlotEngine",
     "engine", "active_baseline", "Sessions slot: in-process switching, TURNS hydration, compact detection."),
    ("hud.slot.engine_router", "hud", "slot_engine_router", SLOT + "engine_router.EngineRouterSlotEngine",
     "engine", "active_baseline", "Engine Router slot: catalog health matrix and IDLE-only core swaps."),
    ("hud.slot.gatekeeper", "hud", "slot_gatekeeper", SLOT + "gatekeeper.GatekeeperSlotEngine",
     "engine", "active_baseline", "Gatekeeper slot: request-bound y <nonce> confirmation queue."),
    ("hud.slot.context_bubble", "hud", "slot_context_bubble", SLOT + "context_bubble.ContextBubbleSlotEngine",
     "engine", "active_baseline", "Active Context Bubble slot: live 105a allotments, bubble_state.json, and session checklist."),
    ("hud.slot.job_runner", "hud", "slot_job_runner", SLOT + "job_runner.JobRunnerSlotEngine",
     "engine", "active_baseline", "Active Jobs & Extensions slot wired to vendored lib/Job and lib/AI_Extensions."),
    ("hud.slot.subagents", "hud", "slot_subagents", PLACEHOLDER,
     "engine", "active_baseline", "Staged Subagent Board slot."),
    ("hud.slot.mfdb_logs", "hud", "slot_mfdb_logs", SLOT + "mfdb_logs.MfdbLogsSlotEngine",
     "engine", "active_baseline", "Active MFDB 1.40 Shards, TaskQueue & Redacted Logs slot."),
    ("hud.slot.config_gates", "hud", "slot_config_gates", SLOT + "config_gates.ConfigGatesSlotEngine",
     "engine", "active_baseline", "Config Gates slot: read-only redacted gate inspector."),
    ("hud.wrap.session", "session", "session_manager", WRAP + "session.SessionTelemetryWrapper",
     "wrapper", "opt_in_available", "Failure-proof HUD telemetry wrapper for SessionManagerInterface."),
    ("hud.wrap.provider", "provider", "provider_transport", WRAP + "provider.ProviderTelemetryWrapper",
     "wrapper", "opt_in_available", "Failure-proof HUD telemetry wrapper for ProviderTransportInterface."),
    ("hud.wrap.tool", "action", "tool_executor", WRAP + "tool.ToolTelemetryWrapper",
     "wrapper", "opt_in_available", "Failure-proof HUD telemetry wrapper for ToolExecutorInterface."),
    ("hud.wrap.orchestrator", "event_loop", "orchestrator", WRAP + "orchestrator.OrchestratorTelemetryWrapper",
     "wrapper", "opt_in_available", "Failure-proof HUD telemetry wrapper for OrchestratorInterface."),
]

HUD_SLOTS_FIELDS = [
    {"name": "slot_id", "type": "string"},
    {"name": "router_component_name", "type": "string"},
    {"name": "parent_subsystem_gate", "type": "string"},
    {"name": "mobile_hotkey", "type": "string"},
    {"name": "mobile_label", "type": "string"},
    {"name": "desktop_title", "type": "string"},
    {"name": "telemetry_col_header", "type": "string"},
    {"name": "placeholder_badge", "type": "string"},
    {"name": "default_order", "type": "integer"},
    {"name": "description", "type": "string"},
]

HUD_SLOTS_ROWS = [
    ["slot.conversation",   "slot_conversation",   "subsystem.event_loop.enabled", "1", "Prompt/Chat",  "Conversation",      "STATE", "ACTV", 1, "Turn prompts, completed responses, tool timeline."],
    ["slot.sessions",       "slot_sessions",       "subsystem.session.enabled",    "2", "Sessions",     "Session Manager",   "SESS",  "ACTV", 2, "In-process switching; read-only TURNS hydration; compact feature-detected."],
    ["slot.engine_router",  "slot_engine_router",  "subsystem.hud.enabled",        "3", "Engine Swap",  "Engine Router",     "ENG",   "ACTV", 3, "Catalog health matrix; IDLE-only core swaps with wrapper re-application."],
    ["slot.gatekeeper",     "slot_gatekeeper",     "subsystem.action.enabled",     "4", "Gate/Approve", "Gatekeeper Queue",  "GATE",  "ACTV", 4, "Request-bound y <nonce> approvals for HIGH-risk actions."],
    ["slot.context_bubble", "slot_context_bubble", "subsystem.provider.enabled",   "5", "Ctx Bubble",   "Context Bubble",    "CTX",   "ACTV", 5, "Active: config/context_bubble.105a.bejson (7 allotments), bubble_state.json, and session checklist."],
    ["slot.job_runner",     "slot_job_runner",     "subsystem.hud.enabled",        "6", "Jobs/Ext",     "Jobs & Extensions", "JOBS",  "ACTV", 6, "Active: lib/Job sequential runner and lib/AI_Extensions pipeline."],
    ["slot.subagents",      "slot_subagents",      "subsystem.hud.enabled",        "7", "Subagents*",   "Subagent Board",    "SUB",   "STGD", 7, "Staged: subagent workers + delegated capability token badges."],
    ["slot.mfdb_logs",      "slot_mfdb_logs",      "subsystem.storage.enabled",    "8", "MFDB/Logs",    "Shards & Logs",     "SHARD", "ACTV", 8, "Active: MFDB 1.40 shards, cognitive task_queue, and redacted logs."],
    ["slot.config_gates",   "slot_config_gates",   "subsystem.hud.enabled",        "9", "Config Gates", "Config Gates",      "CFG",   "ACTV", 9, "Read-only gate inspector; secrets redacted via SECRET_MARKERS + HudRedactor."],
]

HUD_KEY_PREFIXES = ("subsystem.hud.", "component.hud.", "hud.")
EXPECTED_BOOLEANS = {k: v for k, v, *_ in HUD_CONFIG_ROWS if isinstance(v, bool)}
INTEGER_KEYS = {k for k, v, *_ in HUD_CONFIG_ROWS if isinstance(v, int) and not isinstance(v, bool)}
LIST_KEYS = {k for k, v, *_ in HUD_CONFIG_ROWS if isinstance(v, list)}
HUD_OWNED_KEYS = {k for k, *_ in HUD_CONFIG_ROWS}


def _load(path: Path) -> dict:
    doc = json.loads(path.read_text(encoding="utf-8"))
    if doc.get("Format") != "BEJSON" or doc.get("Format_Version") != "105a":
        raise SystemExit(f"Not a strict BEJSON 105a file: {path}")
    return doc


def _cols(doc: dict) -> dict:
    return core_get_field_map(doc)


def apply_rows(doc: dict, repair: bool) -> tuple:
    idx = _cols(doc)
    row_width = len(doc["Fields"]) + 1  # +1 for leading record_uuid at index 0
    existing = {row[idx["setting_name"]]: row for row in doc["Values"]}
    added, merged, repaired = [], [], []
    for key, value, disc, desc in HUD_CONFIG_ROWS:
        vtype, encoded = encode_setting_value(value)
        if key not in existing:
            row = ["" for _ in range(row_width)]
            row[0] = str(uuid.uuid4())
            row[idx["setting_name"]] = key
            row[idx["setting_value_type"]] = vtype
            row[idx["setting_value"]] = encoded
            row[idx["description"]] = desc
            if "discriminator" in idx:
                row[idx["discriminator"]] = disc
            doc["Values"].append(row)
            added.append(key)
            continue
        row = existing[key]
        cur_type = str(row[idx["setting_value_type"]])
        cur_raw = row[idx["setting_value"]]
        if key in LIST_KEYS:
            try:
                decoded = decode_setting_value(cur_raw, cur_type)
                current = list(decoded) if isinstance(decoded, list) else []
            except (ValueError, TypeError, json.JSONDecodeError):
                current = []
            missing = [item for item in value if item not in current]
            if missing or cur_type != "json":
                nt, ne = encode_setting_value(current + missing)
                row[idx["setting_value_type"]] = nt
                row[idx["setting_value"]] = ne
                merged.append(key)
        elif repair and key in HUD_OWNED_KEYS:
            if key in EXPECTED_BOOLEANS and cur_type != "boolean":
                lowered = str(cur_raw).strip().lower()
                if lowered in ("true", "false"):
                    row[idx["setting_value_type"]] = "boolean"
                    row[idx["setting_value"]] = lowered
                    repaired.append(key)
            elif key in INTEGER_KEYS and cur_type != "integer":
                if str(cur_raw).strip().isdigit():
                    row[idx["setting_value_type"]] = "integer"
                    row[idx["setting_value"]] = str(int(str(cur_raw).strip()))
                    repaired.append(key)
    return added, merged, repaired


def verify(path: Path, strict_defaults: bool = False) -> None:
    core_validate_file(str(path))
    config = ModularConfig.from_file(path)
    assert config.subsystem_enabled("hud") is True, "subsystem.hud.enabled must be native True"
    for key, expected in EXPECTED_BOOLEANS.items():
        actual = config.get(key)
        assert type(actual) is bool, f"{key} must be native bool, got {type(actual).__name__}"
        if strict_defaults:
            assert actual is expected, f"{key} expected {expected}, got {actual}"
    for key in INTEGER_KEYS:
        actual = config.get(key)
        assert isinstance(actual, int) and not isinstance(actual, bool), f"{key} must be native int"
    for comp in ("renderer_mobile", "renderer_desktop", "renderer_desktop_textual"):
        assert config.component_fallbacks("hud", comp), f"{comp} missing .fallbacks"
    impl_count = len([k for k in config._settings if k.endswith(".implementation")])
    assert impl_count == 38, f"expected 38 implementation keys (23 core + 15 HUD), found {impl_count}"


def apply_catalog() -> int:
    doc = _load(CATALOG_PATH)
    idx = _cols(doc)
    row_width = len(doc["Fields"]) + 1
    existing_ids = {row[idx["engine_id"]] for row in doc["Values"]}
    added = []
    for engine_id, subsystem, component, cls_path, role, status, description in HUD_CATALOG_ROWS:
        if engine_id in existing_ids:
            continue
        values = {
            "engine_id": engine_id, "subsystem": subsystem, "component": component,
            "class_path": cls_path, "implementation": cls_path, "role": role,
            "platforms": "linux,termux,macos", "supported_os": "linux,termux,macos",
            "status": status, "description": description,
        }
        row = ["" for _ in range(row_width)]
        row[0] = str(uuid.uuid4())
        for col_name, col_idx in idx.items():
            if col_name in values:
                row[col_idx] = values[col_name]
        doc["Values"].append(row)
        added.append(engine_id)
    if added:
        write_document_atomically(CATALOG_PATH, core_serialize(doc))
    print(f"Catalog added: {len(added)} (total expected 46)")
    return 0


def apply_slots_manifest() -> int:
    if SLOTS_PATH.exists():
        doc = _load(SLOTS_PATH)
        idx = _cols(doc)
        slot_ids = {row[idx["slot_id"]] for row in doc["Values"]}
        missing = {f"slot.{name.removeprefix('slot_')}" for name in SLOT_COMPONENTS} - slot_ids
        if missing:
            raise SystemExit(f"hud_slots manifest missing slot_ids: {sorted(missing)}")
        print("hud_slots manifest present and complete.")
        return 0
    doc = core_create_105a(
        "hud_slot_descriptor",
        HUD_SLOTS_FIELDS,
        HUD_SLOTS_ROWS,
        Schema_Name="ModernAgentHudSlots",
        Schema_Version="4.0.0",
    )
    write_document_atomically(SLOTS_PATH, core_serialize(doc))
    print(f"Wrote {SLOTS_PATH}")
    return 0


def promote_slots(doc: dict) -> list:
    idx = _cols(doc)
    flipped = []
    for row in doc["Values"]:
        key = row[idx["setting_name"]]
        if key in ACTIVE_SLOT_PROMOTIONS:
            target = ACTIVE_SLOT_PROMOTIONS[key]
            module, _, cls = target.rpartition(".")
            getattr(importlib.import_module(module), cls)
            if row[idx["setting_value"]] != target:
                row[idx["setting_value_type"]] = "string"
                row[idx["setting_value"]] = target
                flipped.append(key)
    return flipped


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Rev 5 additive HUD config patcher (strict BEJSON 105a).")
    ap.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--repair", action="store_true", help="heal mistyped HUD booleans/ints")
    ap.add_argument("--verify", action="store_true")
    ap.add_argument("--strict-defaults", action="store_true", help="verify expected default values too")
    ap.add_argument("--catalog", action="store_true", help="append 19 HUD catalog rows idempotently")
    ap.add_argument("--slots", action="store_true", help="write/verify config/hud_slots.105a.bejson")
    ap.add_argument("--promote-active-slots", action="store_true", help="flip active slot implementations")
    args = ap.parse_args(argv)

    if args.catalog:
        return apply_catalog()
    if args.slots:
        return apply_slots_manifest()
    if args.verify:
        verify(args.config, strict_defaults=args.strict_defaults)
        print(f"VERIFY OK: {args.config}")
        return 0

    doc = _load(args.config)
    added, merged, repaired = apply_rows(doc, repair=args.repair)
    flipped = promote_slots(doc) if args.promote_active_slots else []
    print(f"Adding: {len(added)} | Merge-appended: {len(merged)} | Repaired: {len(repaired)} | Promoted: {len(flipped)}")
    if args.apply and (added or merged or repaired or flipped):
        write_document_atomically(args.config, core_serialize(doc))
        verify(args.config, strict_defaults=args.strict_defaults)
        print(f"Patched atomically + verified: {args.config}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
