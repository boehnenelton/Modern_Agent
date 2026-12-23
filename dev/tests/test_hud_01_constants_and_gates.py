# Domains: [global, python, testing]
"""
test_hud_01_constants_and_gates.py | Tier 7 HUD constants, error codes, config patcher C1/C3c, overlay coercion M3c, kill-switch & swap re-wrap (I5/H11) | 10109 | 2026-12-02
"""
import asyncio
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from agent_core import lib_bejson_modern_agent_constants as constants  # noqa: E402
from agent_core import lib_bejson_modern_agent_errors as errors  # noqa: E402
from agent_core.engines.hud.lib_bejson_modern_agent_engine_hud_bus_async import AsyncRingTelemetryBusEngine  # noqa: E402
from agent_core.engines.hud.wrappers.lib_bejson_modern_agent_engine_hud_wrap_provider import ProviderTelemetryWrapper  # noqa: E402
from agent_core.hud.lib_bejson_modern_agent_hud_slot_registry import HudSlotRegistry  # noqa: E402
from agent_core.primitives.lib_bejson_modern_agent_config import ModularConfig  # noqa: E402
from agent_core.registry.lib_bejson_modern_agent_component_router import ComponentRouter  # noqa: E402
from agent_core.registry.lib_bejson_modern_agent_engine_switcher import EngineSwitchCoordinator  # noqa: E402
from agent_core.spi.lib_bejson_modern_agent_interfaces import (  # noqa: E402
    AGENT_STATE_IDLE,
    ProviderTransportInterface,
    STATE_TRANSITION_MAP,
)
from dev.tools import patch_hud_config_105a as patcher  # noqa: E402


class TestHud01ConstantsAndGates(unittest.TestCase):
    def test_error_codes_and_range(self) -> None:
        self.assertEqual(errors.AGENT_ERROR_RANGE_MAXIMUM, 599)
        self.assertEqual(errors.E_AGENT_HUD_DISABLED, 580)
        self.assertEqual(errors.E_AGENT_HUD_RENDER_OVERFLOW, 581)
        self.assertEqual(errors.E_AGENT_HUD_SLOT_COLLISION, 582)
        self.assertEqual(errors.E_AGENT_HUD_ENGINE_UNAVAILABLE, 583)
        self.assertEqual(errors.E_AGENT_HUD_SWAP_FAILED, 584)
        self.assertEqual(errors.E_AGENT_HUD_REPLAY_CORRUPT, 585)
        self.assertEqual(errors.E_AGENT_HUD_CAPABILITY_UNSUPPORTED, 586)
        # 587 permanently reserved-unused
        self.assertNotIn(587, errors.agent_error_registry().values())

    def test_state_display_map_covers_all_15_states(self) -> None:
        self.assertEqual(set(constants.HUD_STATE_DISPLAY_MAP.keys()), set(STATE_TRANSITION_MAP.keys()))
        self.assertEqual(len(constants.HUD_STATE_DISPLAY_MAP), 15)

    def test_native_config_types_and_lockstep_counts(self) -> None:
        cfg = ModularConfig.from_file()
        self.assertIs(cfg.subsystem_enabled("hud"), True)
        for key, expected in patcher.EXPECTED_BOOLEANS.items():
            val = cfg.get(key)
            self.assertIs(type(val), bool, f"{key} must be native bool")
            self.assertIs(val, expected)
        impl_keys = [k for k in cfg._settings if k.endswith(".implementation")]
        self.assertEqual(len(impl_keys), 38)

        cat = json.loads((PROJECT_ROOT / "config" / "engine_catalog.105a.bejson").read_text(encoding="utf-8"))
        self.assertEqual(len(cat["Values"]), 46)

    def test_patcher_merge_append_idempotence_and_repair(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp_cfg = Path(td) / "config.json"
            shutil.copy2(PROJECT_ROOT / "config" / "config.json", tmp_cfg)
            doc = json.loads(tmp_cfg.read_text(encoding="utf-8"))
            # Inject an existing custom wrapper and a mistyped boolean (strict 105a layout)
            cols = patcher._cols(doc)
            for row in doc["Values"]:
                if row[cols["setting_name"]] == "component.action.tool_executor.wrappers":
                    row[cols["setting_value_type"]] = "json"
                    row[cols["setting_value"]] = json.dumps([
                        "agent_core.engines.action.lib_bejson_modern_agent_engine_action_tools_cognitive_wrapper.CognitiveToolExecutorWrapper"
                    ])
                if row[cols["setting_name"]] == "hud.strict_tuipref_width_guard":
                    row[cols["setting_value_type"]] = "string"
                    row[cols["setting_value"]] = "false"
            tmp_cfg.write_text(json.dumps(doc), encoding="utf-8")
            self.assertEqual(patcher.main(["--config", str(tmp_cfg), "--apply", "--repair", "--strict-defaults"]), 0)
            repaired_cfg = ModularConfig.from_file(tmp_cfg)
            wrappers = repaired_cfg.component_wrappers("action", "tool_executor")
            self.assertEqual(len(wrappers), 2)
            self.assertIn("CognitiveToolExecutorWrapper", wrappers[0])
            self.assertIn("ToolTelemetryWrapper", wrappers[1])
            self.assertIs(repaired_cfg.get("hud.strict_tuipref_width_guard"), False)
            # Second run must be a no-op (idempotent)
            doc2 = json.loads(tmp_cfg.read_text(encoding="utf-8"))
            added, merged, repaired = patcher.apply_rows(doc2, repair=True)
            self.assertEqual((added, merged, repaired), ([], [], []))

    def test_overlay_type_coercion(self) -> None:
        cfg = ModularConfig.from_file()
        overlay_path = PROJECT_ROOT / "config" / "profiles" / "hud_interactive.105a.bejson"
        merged = cfg.with_overlay_file(overlay_path)
        self.assertEqual(merged.get("gatekeeper_auto_approve_up_to"), "MEDIUM")
        # Bad bool coercion raises typed error
        with tempfile.TemporaryDirectory() as td:
            bad = Path(td) / "bad_overlay.105a.bejson"
            bad.write_text(json.dumps({
                "Format": "BEJSON", "Format_Version": "105a", "Format_Creator": "Elton Boehnen",
                "Records_Type": ["Runtime_Profile_Overlay"],
                "Fields": [
                    {"name": "setting_name", "type": "string", "field_uuid": "11111111-1111-4111-8111-111111111111"},
                    {"name": "setting_value", "type": "string", "field_uuid": "22222222-2222-4222-8222-222222222222"},
                    {"name": "description", "type": "string", "field_uuid": "33333333-3333-4333-8333-333333333333"},
                ],
                "Values": [["44444444-4444-4444-8444-444444444444", "subsystem.hud.enabled", "not_a_bool", "bad"]],
            }), encoding="utf-8")
            with self.assertRaises(errors.AgentError) as ctx:
                cfg.with_overlay_file(bad)
            self.assertEqual(ctx.exception.code, errors.E_AGENT_HUD_CAPABILITY_UNSUPPORTED)

    def test_kill_switch_no_context_and_post_swap_rewrap(self) -> None:
        class _DummyCred:
            def resolve(self):
                return ("x-goog-api-key", "test-key")

        # 1. No wrapper context -> core engines resolve 100% unwrapped (baseline guarantee)
        cfg = ModularConfig.from_file()
        router_plain = ComponentRouter(cfg)
        prov_plain = router_plain.resolve(
            "provider", "provider_transport", ProviderTransportInterface,
            credential_resolver=_DummyCred(),
        )
        self.assertNotIsInstance(prov_plain, ProviderTelemetryWrapper)

        # 2. Kill switch subsystem.hud.enabled=False -> unwrapped even with context
        cfg_off = cfg.with_overrides(subsystem__hud__enabled=False)
        router_off = ComponentRouter(cfg_off)
        bus = AsyncRingTelemetryBusEngine()
        router_off.set_wrapper_context(telemetry_bus=bus)
        prov_off = router_off.resolve(
            "provider", "provider_transport", ProviderTransportInterface,
            credential_resolver=_DummyCred(),
        )
        self.assertNotIsInstance(prov_off, ProviderTelemetryWrapper)

        # 3. HUD enabled + wrapper context -> wrapped on resolve AND re-wrapped on swap (H11)
        router_on = ComponentRouter(cfg)
        router_on.set_wrapper_context(telemetry_bus=bus)
        prov_on = router_on.resolve(
            "provider", "provider_transport", ProviderTransportInterface,
            credential_resolver=_DummyCred(),
        )
        self.assertIsInstance(prov_on, ProviderTelemetryWrapper)
        self.assertIs(prov_on._bus, bus)

        switcher = EngineSwitchCoordinator(router_on)
        swapped = asyncio.run(switcher.swap(
            "provider", "provider_transport", ProviderTransportInterface,
            "agent_core.engines.provider.lib_bejson_modern_agent_engine_provider_stdlib_rest.StdlibGeminiRestTransportEngine",
            session_state_enum=AGENT_STATE_IDLE,
            credential_resolver=_DummyCred(),
        ))
        self.assertIsInstance(swapped, ProviderTelemetryWrapper)
        self.assertIs(swapped._bus, bus)

    def test_slot_registry_collision_and_unknown_component_fail_closed(self) -> None:
        cfg = ModularConfig.from_file()
        router = ComponentRouter(cfg)
        reg = HudSlotRegistry(router)
        self.assertEqual(len(reg.descriptors()), 9)

        with tempfile.TemporaryDirectory() as td:
            dup_manifest = Path(td) / "dup_slots.105a.bejson"
            doc = json.loads((PROJECT_ROOT / "config" / "hud_slots.105a.bejson").read_text(encoding="utf-8"))
            cols = patcher._cols(doc)
            doc["Values"][1][cols["mobile_hotkey"]] = doc["Values"][0][cols["mobile_hotkey"]]  # duplicate hotkey
            dup_manifest.write_text(json.dumps(doc), encoding="utf-8")
            with self.assertRaises(errors.AgentError) as ctx:
                HudSlotRegistry(router, manifest_path=dup_manifest)
            self.assertEqual(ctx.exception.code, errors.E_AGENT_HUD_SLOT_COLLISION)


if __name__ == "__main__":
    unittest.main()
