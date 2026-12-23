# Domains: [global, python, bejson105, libraries_105]
"""
lib_bejson_modern_agent_engine_switcher.py | Turn-boundary engine switch coordinator enforcing IDLE quiescence, preflight health_check(), atomic router swap, and old-engine teardown | 10110 | 2026-12-21 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | 377c3080-ca22-4639-97f1-98c15149f248
"""
import inspect
from typing import Any

from agent_core.lib_bejson_modern_agent_errors import (
    E_AGENT_ENGINE_SWITCH_FAILED, E_AGENT_TURN_IN_PROGRESS, AgentError,
)
from agent_core.registry.lib_bejson_modern_agent_component_router import ComponentRouter
from agent_core.spi.lib_bejson_modern_agent_interfaces import AGENT_STATE_IDLE

VERSION = 10110


class EngineSwitchCoordinator:
    """Safely swaps a ComponentRouter engine slot at an IDLE turn boundary without dropping active state."""

    def __init__(self, router: ComponentRouter) -> None:
        self.router = router

    async def swap(self, subsystem_name: str, component_name: str, interface: type,
                   new_class_path: str, session_state_enum: str = AGENT_STATE_IDLE,
                   **init_arguments: Any) -> Any:
        if session_state_enum != AGENT_STATE_IDLE:
            raise AgentError(
                f"cannot switch {subsystem_name}.{component_name} while session state is {session_state_enum}",
                E_AGENT_TURN_IN_PROGRESS,
            )

        previous_instance = self.router.get_cached_instance(subsystem_name, component_name)

        try:
            wrapped_instance = self.router.prepare_candidate_instance(
                subsystem_name, component_name, interface, new_class_path, **init_arguments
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

        self.router.commit_swapped_instance(
            subsystem_name, component_name, new_class_path, wrapped_instance
        )

        if previous_instance is not None and previous_instance is not wrapped_instance:
            close_fn = getattr(previous_instance, "close", None)
            if callable(close_fn):
                maybe_coro = close_fn()
                if inspect.isawaitable(maybe_coro):
                    await maybe_coro

        return wrapped_instance
