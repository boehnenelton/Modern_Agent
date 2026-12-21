# Domains: [global, python, data_bejson, libraries_105]
"""
lib_bejson_modern_agent_engine_switcher.py | Turn-boundary engine switch coordinator enforcing IDLE quiescence, preflight health_check(), atomic router swap, and old-engine teardown | 10108 | 2026-11-29 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
"""
import inspect
from typing import Any, Optional

from agent_core.lib_bejson_modern_agent_errors import (
    E_AGENT_ENGINE_SWITCH_FAILED, E_AGENT_TURN_IN_PROGRESS, AgentError,
)
from agent_core.registry.lib_bejson_modern_agent_component_router import ComponentRouter
from agent_core.spi.lib_bejson_modern_agent_interfaces import AGENT_STATE_IDLE

VERSION = 10108


class EngineSwitchCoordinator:
    """Safely swaps a ComponentRouter engine slot at an IDLE turn boundary without dropping active state."""

    def __init__(self, router: ComponentRouter):
        self.router = router

    async def swap(self, subsystem_name: str, component_name: str, interface: type,
                   new_class_path: str, session_state_enum: str = AGENT_STATE_IDLE,
                   **init_arguments: Any) -> Any:
        if session_state_enum != AGENT_STATE_IDLE:
            raise AgentError(
                f"cannot switch {subsystem_name}.{component_name} while session state is {session_state_enum}",
                E_AGENT_TURN_IN_PROGRESS,
            )

        cache_key = (subsystem_name, component_name)
        previous_instance = self.router._instances.get(cache_key)

        try:
            candidate_class = self.router._load_validated_class(new_class_path, interface)
            candidate_instance = candidate_class(**init_arguments)
            healthy, reason = self.router._is_healthy(candidate_instance)
            if not healthy:
                raise AgentError(
                    f"candidate engine {new_class_path} failed health_check: {reason}",
                    E_AGENT_ENGINE_SWITCH_FAILED,
                )
        except AgentError as exc:
            if exc.code == E_AGENT_ENGINE_SWITCH_FAILED:
                raise
            raise AgentError(
                f"engine switch failed for {subsystem_name}.{component_name}: {exc}",
                E_AGENT_ENGINE_SWITCH_FAILED,
            ) from exc
        except Exception as exc:
            raise AgentError(
                f"engine switch failed for {subsystem_name}.{component_name}: {exc}",
                E_AGENT_ENGINE_SWITCH_FAILED,
            ) from exc

        wrapped_instance = self.router._apply_wrappers(
            candidate_instance, subsystem_name, component_name, interface
        )
        setting_key = f"component.{subsystem_name}.{component_name}.implementation"
        self.router.config._settings[setting_key] = new_class_path
        self.router.reset(subsystem_name, component_name)
        self.router._instances[cache_key] = wrapped_instance

        if previous_instance is not None and previous_instance is not wrapped_instance:
            close_fn = getattr(previous_instance, "close", None)
            if callable(close_fn):
                maybe_coro = close_fn()
                if inspect.isawaitable(maybe_coro):
                    await maybe_coro

        return wrapped_instance
