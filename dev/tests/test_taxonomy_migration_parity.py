# Domains: [global, python, testing]
"""
test_taxonomy_migration_parity.py | Verifies canonical engine catalog, config migration parity, ModularConfig aliases, EngineSwitchCoordinator swaps, and fallback cascades | 10108 | 2026-11-29
"""
import asyncio
import json
import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from agent_core.lib_bejson_modern_agent_errors import (  # noqa: E402
    E_AGENT_ENGINE_SWITCH_FAILED, E_AGENT_NO_HEALTHY_ENGINE, E_AGENT_TURN_IN_PROGRESS, AgentError,
)
from agent_core.primitives.lib_bejson_modern_agent_config import ModularConfig  # noqa: E402
from agent_core.registry.lib_bejson_modern_agent_component_router import ComponentRouter  # noqa: E402
from agent_core.registry.lib_bejson_modern_agent_engine_switcher import EngineSwitchCoordinator  # noqa: E402
from agent_core.spi.lib_bejson_modern_agent_interfaces import (  # noqa: E402
    AGENT_STATE_DISPATCHING_PROVIDER, AGENT_STATE_IDLE, ContainmentInterface,
    EngineHealthReport, ProcessRecorderInterface,
)


class TestTaxonomyMigrationParity(unittest.TestCase):
    def test_active_config_uses_canonical_subsystem_engine_paths(self) -> None:
        config = ModularConfig.from_file()
        impl_keys = [k for k in config._settings if k.endswith(".implementation")]
        hud_impl_keys = [k for k in impl_keys if k.startswith("component.hud.")]
        core_impl_keys = [k for k in impl_keys if not k.startswith("component.hud.")]
        self.assertEqual(len(core_impl_keys), 23)
        self.assertEqual(len(hud_impl_keys), 15)
        self.assertEqual(len(impl_keys), 38)
        for key in impl_keys:
            path = str(config.get(key))
            self.assertTrue(
                path.startswith("agent_core.engines.") and "_components." not in path,
                f"{key} still points to legacy shim path: {path}",
            )

    def test_engine_catalog_and_baseline_profile_exist_and_are_valid_105a(self) -> None:
        catalog = json.loads((PROJECT_ROOT / "config" / "engine_catalog.105a.bejson").read_text(encoding="utf-8"))
        self.assertEqual(catalog["Format"], "BEJSON")
        self.assertEqual(catalog["Format_Version"], "105a")
        self.assertGreaterEqual(len(catalog["Values"]), 25)

        profile = json.loads((PROJECT_ROOT / "config" / "profiles" / "baseline_v1.105a.bejson").read_text(encoding="utf-8"))
        self.assertEqual(profile["Format_Version"], "105a")
        self.assertEqual(len(profile["Values"]), 23)

    def test_modular_config_engine_setting_legacy_alias_fallback(self) -> None:
        config = ModularConfig.from_file()
        self.assertEqual(
            config.get_engine_setting("engine.provider.aicore_rest.ai_core_provider"),
            config.get("provider_ai_core_provider"),
        )
        self.assertEqual(
            config.get_engine_setting("engine.action.confirm_threshold.auto_approve_up_to"),
            config.get("gatekeeper_auto_approve_up_to"),
        )

    def test_engine_switcher_swaps_cleanly_when_idle_and_blocks_mid_turn(self) -> None:
        config = ModularConfig.from_file()
        router = ComponentRouter(config)
        switcher = EngineSwitchCoordinator(router)

        initial = router.resolve("process", "process_recorder", ProcessRecorderInterface,
                                 shard_store=None, registry=None)
        self.assertEqual(type(initial).__name__, "ShardProcessRecorderEngine")

        # Mid-turn swap must fail closed with E_AGENT_TURN_IN_PROGRESS
        with self.assertRaises(AgentError) as ctx:
            asyncio.run(switcher.swap(
                "process", "process_recorder", ProcessRecorderInterface,
                "agent_core.engines.process.lib_bejson_modern_agent_engine_process_recorder_null.NullProcessRecorderEngine",
                session_state_enum=AGENT_STATE_DISPATCHING_PROVIDER,
            ))
        self.assertEqual(ctx.exception.code, E_AGENT_TURN_IN_PROGRESS)

        # Idle turn-boundary swap must succeed atomically
        swapped = asyncio.run(switcher.swap(
            "process", "process_recorder", ProcessRecorderInterface,
            "agent_core.engines.process.lib_bejson_modern_agent_engine_process_recorder_null.NullProcessRecorderEngine",
            session_state_enum=AGENT_STATE_IDLE,
        ))
        self.assertEqual(type(swapped).__name__, "NullProcessRecorderEngine")
        self.assertIs(router.resolve("process", "process_recorder", ProcessRecorderInterface), swapped)

    def test_engine_switcher_rejects_bad_path_and_preserves_previous_engine(self) -> None:
        config = ModularConfig.from_file()
        router = ComponentRouter(config)
        switcher = EngineSwitchCoordinator(router)
        original = router.resolve("action", "containment", ContainmentInterface, require_namespace_sandbox=False)

        with self.assertRaises(AgentError) as ctx:
            asyncio.run(switcher.swap(
                "action", "containment", ContainmentInterface,
                "os.path.join",
                session_state_enum=AGENT_STATE_IDLE,
            ))
        self.assertEqual(ctx.exception.code, E_AGENT_ENGINE_SWITCH_FAILED)
        self.assertIs(router.resolve("action", "containment", ContainmentInterface), original)

    def test_router_fallback_cascade_when_primary_unhealthy(self) -> None:
        config = ModularConfig.from_file().with_overrides(
            component__action__containment__fallbacks=[
                "agent_core.engines.action.lib_bejson_modern_agent_engine_action_containment_envscrub.EnvScrubContainmentEngine"
            ]
        )
        router = ComponentRouter(config)
        # Monkeypatch _is_healthy to fail first attempt, pass second
        calls = {"n": 0}
        orig_healthy = router._is_healthy

        def flaky_health(inst):
            calls["n"] += 1
            if calls["n"] == 1:
                return False, "simulated primary unavailable"
            return orig_healthy(inst)

        router._is_healthy = flaky_health
        resolved = router.resolve("action", "containment", ContainmentInterface, require_namespace_sandbox=False)
        self.assertEqual(calls["n"], 2)
        self.assertEqual(type(resolved).__name__, "EnvScrubContainmentEngine")

        # All unhealthy -> E_AGENT_NO_HEALTHY_ENGINE (574)
        router.reset("action", "containment")
        router._is_healthy = lambda _inst: (False, "all down")
        with self.assertRaises(AgentError) as ctx:
            router.resolve("action", "containment", ContainmentInterface, require_namespace_sandbox=False)
        self.assertEqual(ctx.exception.code, E_AGENT_NO_HEALTHY_ENGINE)


if __name__ == "__main__":
    unittest.main()
