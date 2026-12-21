# Domains: [global, python, data_bejson, libraries_105]
"""
lib_bejson_modern_agent_hud_composer.py | Tier 7 HUD stack composer — resolves bus, slots, and active renderer through ComponentRouter (I3/I6) | 10109 | 2026-12-03 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | 83898e03-131a-47c9-998b-8221bb272129
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

from agent_core.hud.lib_bejson_modern_agent_hud_capabilities import (
    detect_terminal_capabilities,
    resolve_viewport_mode,
    viewport_to_component_name,
)
from agent_core.hud.lib_bejson_modern_agent_hud_confirmation_bridge import HudConfirmationBridge
from agent_core.hud.lib_bejson_modern_agent_hud_slot_registry import HudSlotRegistry
from agent_core.lib_bejson_modern_agent_constants import PROJECT_VERSION
from agent_core.lib_bejson_modern_agent_errors import (
    E_AGENT_HUD_CAPABILITY_UNSUPPORTED,
    E_AGENT_HUD_ENGINE_UNAVAILABLE,
    E_AGENT_NO_HEALTHY_ENGINE,
    AgentError,
)
from agent_core.primitives.lib_bejson_modern_agent_config import ModularConfig
from agent_core.registry.lib_bejson_modern_agent_component_router import ComponentRouter
from agent_core.spi.lib_bejson_modern_agent_hud_interfaces import (
    HudEngineInterface,
    HudSnapshot,
    TelemetryBusInterface,
    TerminalCapabilities,
)

VERSION = 10109
HUD_SUBSYSTEM = "hud"


@dataclass
class HudStack:
    telemetry_bus: TelemetryBusInterface
    confirmation_bridge: HudConfirmationBridge
    slot_registry: HudSlotRegistry
    renderer: HudEngineInterface
    viewport_mode: str
    capabilities: TerminalCapabilities
    initial_snapshot: HudSnapshot
    controller: Any = None
    replay_ledger: Any = None


def resolve_hud_renderer(
    router: ComponentRouter,
    viewport_mode: str,
    *,
    capabilities: Optional[TerminalCapabilities] = None,
    output_format: str = "text",
    alt_screen_mode: Optional[str] = None,
    strict_hud: bool = False,
) -> HudEngineInterface:
    component_name = viewport_to_component_name(viewport_mode)
    caps = capabilities or detect_terminal_capabilities()
    alt_mode = alt_screen_mode or str(router.config.get("hud.alt_screen_mode", "default"))
    try:
        renderer = router.resolve(
            HUD_SUBSYSTEM,
            component_name,
            HudEngineInterface,
            capabilities=caps,
            config=router.config,
            output_format=output_format,
            alt_screen_mode=alt_mode,
        )
    except AgentError as exc:
        if exc.code == E_AGENT_NO_HEALTHY_ENGINE:
            raise AgentError(str(exc), E_AGENT_HUD_ENGINE_UNAVAILABLE) from exc
        raise
    if strict_hud and viewport_mode != "auto" and renderer.engine_mode_id() != viewport_mode:
        raise AgentError(
            f"strict-hud: requested viewport {viewport_mode!r} unavailable (degraded to {renderer.engine_mode_id()!r})",
            E_AGENT_HUD_CAPABILITY_UNSUPPORTED,
        )
    return renderer


def compose_hud_stack(
    router: ComponentRouter,
    config: ModularConfig,
    storage_stack: Any = None,
    session_stack: Any = None,
    provider_stack: Any = None,
    action_stack: Any = None,
    orchestrator: Any = None,
    confirmation_bridge: Optional[HudConfirmationBridge] = None,
    *,
    cli_viewport: Optional[str] = None,
    has_prompt: bool = False,
    output_format: str = "text",
    alt_screen_mode: Optional[str] = None,
    capabilities: Optional[TerminalCapabilities] = None,
    strict_hud: bool = False,
) -> HudStack:
    telemetry_bus = router.resolve(HUD_SUBSYSTEM, "telemetry_bus", TelemetryBusInterface)
    caps = capabilities or detect_terminal_capabilities()
    viewport_mode = resolve_viewport_mode(
        cli_viewport,
        str(config.get("hud.viewport.mode", "auto")),
        caps,
        has_prompt=has_prompt,
    )
    interactive = viewport_mode != "headless"
    bridge = confirmation_bridge or HudConfirmationBridge(
        telemetry_bus,
        interactive_enabled=interactive,
        timeout_seconds=float(config.get("gatekeeper_confirmation_timeout_seconds", 10.0)),
    )
    slot_context = {
        "router": router,
        "storage_stack": storage_stack,
        "session_stack": session_stack,
        "provider_stack": provider_stack,
        "action_stack": action_stack,
        "orchestrator": orchestrator,
        "confirmation_bridge": bridge,
    }
    slot_registry = HudSlotRegistry(router, slot_context=slot_context)
    renderer = resolve_hud_renderer(
        router,
        viewport_mode,
        capabilities=caps,
        output_format=output_format,
        alt_screen_mode=alt_screen_mode,
        strict_hud=strict_hud,
    )
    initial_snapshot = HudSnapshot(
        version_tag=PROJECT_VERSION,
        viewport_mode=renderer.engine_mode_id(),
        capabilities=caps,
        active_session_uuid="",
        known_session_uuids=(),
    )
    slots_vm = slot_registry.build_view_models(initial_snapshot)
    from dataclasses import replace
    initial_snapshot = replace(initial_snapshot, slots=slots_vm)
    return HudStack(
        telemetry_bus=telemetry_bus,
        confirmation_bridge=bridge,
        slot_registry=slot_registry,
        renderer=renderer,
        viewport_mode=renderer.engine_mode_id(),
        capabilities=caps,
        initial_snapshot=initial_snapshot,
    )
