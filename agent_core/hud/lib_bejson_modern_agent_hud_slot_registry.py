# Domains: [global, python, data_bejson, libraries_105]
"""
lib_bejson_modern_agent_hud_slot_registry.py | Router-backed 9-slot panel registry with collision checks and GATED>STGD>live badges | 10110 | 2026-12-18 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | 3b6b3b25-03e8-4659-9c23-84fe3e7962d2
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from agent_core.lib_bejson_modern_agent_errors import E_AGENT_HUD_SLOT_COLLISION, AgentError
from agent_core.primitives.lib_bejson_modern_agent_core_bootstrap import PROJECT_ROOT_PATH, core_get_field_map
from agent_core.registry.lib_bejson_modern_agent_component_router import ComponentRouter
from agent_core.spi.lib_bejson_modern_agent_hud_interfaces import (
    HudPanelSlotInterface,
    HudSlotViewModel,
    HudSnapshot,
)

VERSION = 10110
DEFAULT_SLOTS_MANIFEST = PROJECT_ROOT_PATH / "config" / "hud_slots.105a.bejson"


@dataclass(frozen=True)
class SlotDescriptor:
    slot_id: str
    router_component_name: str
    parent_subsystem_gate: str
    mobile_hotkey: str
    mobile_label: str
    desktop_title: str
    telemetry_col_header: str
    placeholder_badge: str
    default_order: int
    description: str


class HudSlotRegistry:
    """Loads config/hud_slots.105a.bejson, validates uniqueness, resolves slots via ComponentRouter."""

    def __init__(
        self,
        router: ComponentRouter,
        manifest_path: Path = DEFAULT_SLOTS_MANIFEST,
        slot_context: Optional[Dict[str, Any]] = None,
    ):
        self.router = router
        self.manifest_path = Path(manifest_path)
        self._slot_context = dict(slot_context or {})
        self._descriptors: List[SlotDescriptor] = []
        self._engines: Dict[str, HudPanelSlotInterface] = {}
        self._by_hotkey: Dict[str, str] = {}
        self._load_and_resolve()

    def _load_and_resolve(self) -> None:
        if not self.manifest_path.is_file():
            raise AgentError(f"hud slots manifest missing: {self.manifest_path}", E_AGENT_HUD_SLOT_COLLISION)
        doc = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        if doc.get("Format") != "BEJSON" or doc.get("Format_Version") != "105a":
            raise AgentError(
                f"hud slots manifest must be strict BEJSON 105a: {self.manifest_path}",
                E_AGENT_HUD_SLOT_COLLISION,
            )
        cols = core_get_field_map(doc)
        seen_ids = set()
        seen_hotkeys = set()
        descriptors: List[SlotDescriptor] = []

        for row in doc["Values"]:
            slot_id = str(row[cols["slot_id"]])
            comp_name = str(row[cols["router_component_name"]])
            hotkey = str(row[cols["mobile_hotkey"]])
            if slot_id in seen_ids:
                raise AgentError(f"duplicate slot_id: {slot_id!r}", E_AGENT_HUD_SLOT_COLLISION)
            if hotkey in seen_hotkeys:
                raise AgentError(f"duplicate mobile_hotkey: {hotkey!r}", E_AGENT_HUD_SLOT_COLLISION)
            impl_key = f"component.hud.{comp_name}.implementation"
            if not self.router.config.get(impl_key):
                raise AgentError(
                    f"unknown router_component_name {comp_name!r} (missing {impl_key})",
                    E_AGENT_HUD_SLOT_COLLISION,
                )
            seen_ids.add(slot_id)
            seen_hotkeys.add(hotkey)
            descriptors.append(
                SlotDescriptor(
                    slot_id=slot_id,
                    router_component_name=comp_name,
                    parent_subsystem_gate=str(row[cols["parent_subsystem_gate"]]),
                    mobile_hotkey=hotkey,
                    mobile_label=str(row[cols["mobile_label"]]),
                    desktop_title=str(row[cols["desktop_title"]]),
                    telemetry_col_header=str(row[cols["telemetry_col_header"]]),
                    placeholder_badge=str(row[cols["placeholder_badge"]]),
                    default_order=int(row[cols["default_order"]]),
                    description=str(row[cols["description"]]),
                )
            )

        descriptors.sort(key=lambda d: d.default_order)
        self._descriptors = descriptors
        for desc in descriptors:
            self._by_hotkey[desc.mobile_hotkey] = desc.slot_id
            engine = self.router.resolve(
                "hud",
                desc.router_component_name,
                HudPanelSlotInterface,
                slot_descriptor=desc,
                config=self.router.config,
                **self._slot_context,
            )
            self._engines[desc.slot_id] = engine

    def descriptors(self) -> Tuple[SlotDescriptor, ...]:
        return tuple(self._descriptors)

    def engine_for(self, slot_id: str) -> Optional[HudPanelSlotInterface]:
        return self._engines.get(slot_id)

    def slot_id_for_hotkey(self, hotkey: str) -> Optional[str]:
        return self._by_hotkey.get(str(hotkey))

    def compute_badge(self, desc: SlotDescriptor, engine: HudPanelSlotInterface, snapshot: HudSnapshot) -> str:
        """Badge precedence: GATED (parent subsystem gate off) > STGD (staged capability) > live (<=6 chars)."""
        if desc.parent_subsystem_gate and not self.router.config.gate_enabled(desc.parent_subsystem_gate, default=True):
            return "GATED"
        if "staged" in engine.capabilities():
            return "STGD"
        raw = str(engine.telemetry_badge(snapshot) or desc.placeholder_badge)
        return raw[:6]

    def build_view_models(self, snapshot: HudSnapshot) -> Tuple[HudSlotViewModel, ...]:
        models: List[HudSlotViewModel] = []
        for desc in self._descriptors:
            engine = self._engines[desc.slot_id]
            badge = self.compute_badge(desc, engine, snapshot)
            is_staged = "staged" in engine.capabilities()
            models.append(
                HudSlotViewModel(
                    slot_id=desc.slot_id,
                    router_component_name=desc.router_component_name,
                    mobile_hotkey=desc.mobile_hotkey,
                    mobile_label=desc.mobile_label,
                    desktop_title=desc.desktop_title,
                    telemetry_col_header=desc.telemetry_col_header,
                    telemetry_badge=badge,
                    is_staged=is_staged,
                    parent_subsystem_gate=desc.parent_subsystem_gate,
                    summary_lines=(desc.description,),
                )
            )
        return tuple(models)
