#!/usr/bin/env python3
"""patch_hud_config_104a.py | Rev 4 idempotent additive BEJSON 104a patcher for Tier 7 HUD.
Native JSON types only (gate_enabled is `val is True`). All 9 slot rows, 3 renderer .fallbacks
arrays, 4 core .wrappers rows (merge-append, never silent-skip). verify() checks native types
for every boolean and expected values under --strict-defaults (C1). Writes via the repository
atomic writer. Never touches non-HUD rows. Never run generate_component_config.py. | 10109
"""
from __future__ import annotations

import argparse
import importlib
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))
sys.dont_write_bytecode = True

from agent_core.primitives.lib_bejson_modern_agent_atomic_writer import write_document_atomically  # noqa: E402
from agent_core.primitives.lib_bejson_modern_agent_config import ModularConfig  # noqa: E402

DEFAULT_CONFIG = PROJECT_ROOT / "config" / "config.json"
CATALOG_PATH = PROJECT_ROOT / "config" / "engine_catalog.104a.bejson"
SLOTS_PATH = PROJECT_ROOT / "config" / "hud_slots.104a.bejson"

H = "agent_core.engines.hud."
BUS = H + "lib_bejson_modern_agent_engine_hud_bus_async.AsyncRingTelemetryBusEngine"
HEADLESS = H + "lib_bejson_modern_agent_engine_hud_headless_cli.HeadlessCliHudEngine"
MOBILE = H + "lib_bejson_modern_agent_engine_hud_mobile_tuipref.MobileTuiPrefHudEngine"
DESKTOP = H + "lib_bejson_modern_agent_engine_hud_desktop_decstbm.DesktopDecstbmHudEngine"
TEXTUAL = H + "lib_bejson_modern_agent_engine_hud_desktop_textual.DesktopTextualHudEngine"
PLACEHOLDER = H + "slots.lib_bejson_modern_agent_slot_placeholder.PlaceholderSlotEngine"
WRAP = H + "wrappers.lib_bejson_modern_agent_engine_hud_wrap_"
SLOT = H + "slots.lib_bejson_modern_agent_slot_"

SLOT_COMPONENTS = (
    "slot_conversation", "slot_sessions", "slot_engine_router", "slot_gatekeeper",
    "slot_context_bubble", "slot_job_runner", "slot_subagents", "slot_mfdb_logs",
    "slot_config_gates",
)

# PR 2 promotions (count stays 38; only values flip):
ACTIVE_SLOT_PROMOTIONS = {
    "component.hud.slot_conversation.implementation": SLOT + "conversation.ConversationSlotEngine",
    "component.hud.slot_sessions.implementation": SLOT + "sessions.SessionsSlotEngine",
    "component.hud.slot_engine_router.implementation": SLOT + "engine_router.EngineRouterSlotEngine",
    "component.hud.slot_gatekeeper.implementation": SLOT + "gatekeeper.GatekeeperSlotEngine",
    "component.hud.slot_config_gates.implementation": SLOT + "config_gates.ConfigGatesSlotEngine",
}

# (key, NATIVE value, discriminator, description) — 46 rows:
# 21 infra/execution + 18 slot (9x2) + 3 fallbacks + 4 wrappers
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
for _slot in SLOT_COMPONENTS:  # all 9 exist from PR 1; staged/unbuilt -> placeholder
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

# 19 canonical HUD engine catalog entries (§8.4): 6 infra + 9 slots + 4 wrappers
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
    ("hud.slot.context_bubble", "hud", "slot_context_bubble", PLACEHOLDER,
     "engine", "active_baseline", "Staged Context Bubble slot: 7 allotments + bubble_state.json."),
    ("hud.slot.job_runner", "hud", "slot_job_runner", PLACEHOLDER,
     "engine", "active_baseline", "Staged Jobs & Extensions slot."),
    ("hud.slot.subagents", "hud", "slot_subagents", PLACEHOLDER,
     "engine", "active_baseline", "Staged Subagent Board slot."),
    ("hud.slot.mfdb_logs", "hud", "slot_mfdb_logs", PLACEHOLDER,
     "engine", "active_baseline", "Staged MFDB 1.40/1.31 Shards & Logs slot."),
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

HUD_SLOTS_MANIFEST = {
    "Format": "BEJSON",
    "Format_Version": "104a",
    "Format_Creator": "Elton Boehnen",
    "Records_Type": ["hud_slot_descriptor"],
    "Schema_Name": "ModernAgentHudSlots",
    "Schema_Version": "4.0.0",
    "Fields": [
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
    ],
    "Values": [
        ["slot.conversation",   "slot_conversation",   "subsystem.event_loop.enabled", "1", "Prompt/Chat",  "Conversation",      "STATE", "ACTV", 1, "Turn prompts, completed responses, tool timeline."],
        ["slot.sessions",       "slot_sessions",       "subsystem.session.enabled",    "2", "Sessions",     "Session Manager",   "SESS",  "ACTV", 2, "In-process switching; read-only TURNS hydration; compact feature-detected."],
        ["slot.engine_router",  "slot_engine_router",  "subsystem.hud.enabled",        "3", "Engine Swap",  "Engine Router",     "ENG",   "ACTV", 3, "Catalog health matrix; IDLE-only core swaps with wrapper re-application."],
        ["slot.gatekeeper",     "slot_gatekeeper",     "subsystem.action.enabled",     "4", "Gate/Approve", "Gatekeeper Queue",  "GATE",  "ACTV", 4, "Request-bound y <nonce> approvals for HIGH-risk actions."],
        ["slot.context_bubble", "slot_context_bubble", "subsystem.provider.enabled",   "5", "Ctx Bubble*",  "Context Bubble",    "CTX",   "STGD", 5, "Staged: config/context_bubble.105a.bejson (7 allotments) + bubble_state.json."],
        ["slot.job_runner",     "slot_job_runner",     "subsystem.hud.enabled",        "6", "Jobs/Ext*",    "Jobs & Extensions", "JOBS",  "STGD", 6, "Staged: lib/Job sequential runner + lib/AI_Extensions toggles."],
        ["slot.subagents",      "slot_subagents",      "subsystem.hud.enabled",        "7", "Subagents*",   "Subagent Board",    "SUB",   "STGD", 7, "Staged: subagent workers + delegated capability token badges."],
        ["slot.mfdb_logs",      "slot_mfdb_logs",      "subsystem.storage.enabled",    "8", "MFDB/Logs*",   "Shards & Logs",     "SHARD", "STGD", 8, "Staged: MFDB 1.40 (db) + 1.31 (cognitive), gate status, redacted logs."],
        ["slot.config_gates",   "slot_config_gates",   "subsystem.hud.enabled",        "9", "Config Gates", "Config Gates",      "CFG",   "ACTV", 9, "Read-only gate inspector; secrets redacted via SECRET_MARKERS + HudRedactor."],
    ],
}

HUD_KEY_PREFIXES = ("subsystem.hud.", "component.hud.", "hud.")
EXPECTED_BOOLEANS = {k: v for k, v, *_ in HUD_CONFIG_ROWS if isinstance(v, bool)}
INTEGER_KEYS = {k for k, v, *_ in HUD_CONFIG_ROWS if isinstance(v, int) and not isinstance(v, bool)}
LIST_KEYS = {k for k, v, *_ in HUD_CONFIG_ROWS if isinstance(v, list)}
HUD_OWNED_KEYS = {k for k, *_ in HUD_CONFIG_ROWS}


def _load(path: Path) -> dict:
    doc = json.loads(path.read_text(encoding="utf-8"))
    if doc.get("Format") != "BEJSON" or doc.get("Format_Version") != "104a":
        raise SystemExit(f"Not a BEJSON 104a file: {path}")
    return doc


def _cols(doc: dict) -> dict:
    return {f["name"]: i for i, f in enumerate(doc["Fields"])}


def apply_rows(doc: dict, repair: bool) -> tuple:
    idx = _cols(doc)
    existing = {row[idx["setting_name"]]: row for row in doc["Values"]}
    added, merged, repaired = [], [], []
    for key, value, disc, desc in HUD_CONFIG_ROWS:
        if key not in existing:
            row = ["" for _ in idx]
            row[idx["setting_name"]] = key
            row[idx["setting_value"]] = value                    # NATIVE bool/int/list/str
            row[idx["description"]] = desc
            row[idx["discriminator"]] = disc
            doc["Values"].append(row)
            added.append(key)
            continue
        row = existing[key]
        cell = row[idx["setting_value"]]
        if key in LIST_KEYS:                                     # C3c: merge-append, never silent-skip
            current = list(cell) if isinstance(cell, list) else []
            missing = [item for item in value if item not in current]
            if missing:
                row[idx["setting_value"]] = current + missing    # dedupe, order-preserving
                merged.append(key)
        elif repair and key in HUD_OWNED_KEYS:                   # heal stringified HUD scalars
            if key in EXPECTED_BOOLEANS and isinstance(cell, str) and cell.strip().lower() in ("true", "false"):
                row[idx["setting_value"]] = cell.strip().lower() == "true"
                repaired.append(key)
            elif key in INTEGER_KEYS and isinstance(cell, str) and cell.strip().isdigit():
                row[idx["setting_value"]] = int(cell.strip())
                repaired.append(key)
    return added, merged, repaired


def verify(path: Path, strict_defaults: bool = False) -> None:
    config = ModularConfig.from_file(path)
    assert config.subsystem_enabled("hud") is True, "subsystem.hud.enabled must be native True"
    for key, expected in EXPECTED_BOOLEANS.items():              # C1: type check for ALL booleans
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
        row = ["" for _ in idx]
        for col_name, col_idx in idx.items():
            if col_name in values:
                row[col_idx] = values[col_name]
        doc["Values"].append(row)
        added.append(engine_id)
    if added:
        write_document_atomically(CATALOG_PATH, doc)
    print(f"Catalog added: {len(added)} (total expected 46)")
    return 0


def apply_slots_manifest() -> int:
    if SLOTS_PATH.exists():
        doc = _load(SLOTS_PATH)
        slot_ids = {row[0] for row in doc["Values"]}
        missing = {f"slot.{name.removeprefix('slot_')}" for name in SLOT_COMPONENTS} - slot_ids
        if missing:
            raise SystemExit(f"hud_slots manifest missing slot_ids: {sorted(missing)}")
        print("hud_slots manifest present and complete.")
        return 0
    write_document_atomically(SLOTS_PATH, HUD_SLOTS_MANIFEST)    # §8.1 document, verbatim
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
            getattr(importlib.import_module(module), cls)        # fail closed if not importable
            if row[idx["setting_value"]] != target:
                row[idx["setting_value"]] = target
                flipped.append(key)
    return flipped


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Rev 4 additive HUD config patcher (native types).")
    ap.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--repair", action="store_true", help="heal stringified HUD booleans/ints")
    ap.add_argument("--verify", action="store_true")
    ap.add_argument("--strict-defaults", action="store_true", help="verify expected default values too")
    ap.add_argument("--catalog", action="store_true", help="append 19 HUD catalog rows idempotently")
    ap.add_argument("--slots", action="store_true", help="write/verify config/hud_slots.104a.bejson")
    ap.add_argument("--promote-active-slots", action="store_true", help="PR 2: flip 5 slot implementations")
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
        write_document_atomically(args.config, doc)              # repo atomic writer: fsync + dir fsync + mode
        verify(args.config, strict_defaults=args.strict_defaults) # post-apply: respect --strict-defaults
        print(f"Patched atomically + verified: {args.config}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
