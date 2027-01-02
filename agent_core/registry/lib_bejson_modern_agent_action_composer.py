# Domains: [global, python, bejson105, libraries_105]
"""
lib_bejson_modern_agent_action_composer.py | Builds the Tier 5 action and gatekeeper stack by resolving components through the config-gated router | 10102 | 2026-11-17 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
"""
from dataclasses import dataclass
from typing import Awaitable, Callable, Optional

from agent_core.lib_bejson_modern_agent_constants import (
    DEFAULT_CONFIRMATION_TIMEOUT_SECONDS,
)
from agent_core.registry.lib_bejson_modern_agent_component_router import ComponentRouter
from agent_core.registry.lib_bejson_modern_agent_process_composer import ProcessStack
from agent_core.registry.lib_bejson_modern_agent_storage_composer import StorageStack
from agent_core.spi.lib_bejson_modern_agent_interfaces import (
    ActionRequest, CapabilityTokenInterface, ConfirmationDispatcherInterface,
    ContainmentInterface, GatekeeperInterface, RiskAssessment,
    ToolExecutorInterface,
)

VERSION = 10107
ACTION_SUBSYSTEM = "action"


@dataclass
class ActionStack:
    capability_tokens: CapabilityTokenInterface
    confirmation_dispatcher: ConfirmationDispatcherInterface
    gatekeeper: GatekeeperInterface
    containment: ContainmentInterface
    tool_executor: ToolExecutorInterface


def compose_action_stack(router: ComponentRouter,
                         storage_stack: StorageStack,
                         process_stack: ProcessStack,
                         decision_callback: Optional[Callable[[ActionRequest, RiskAssessment], Awaitable[str]]] = None,
                         signing_secret: Optional[bytes] = None) -> ActionStack:
    config = router.config
    resolve = lambda component, interface, **arguments: router.resolve(  # noqa: E731
        ACTION_SUBSYSTEM, component, interface, **arguments)

    capability_tokens = resolve(
        "capability_tokens",
        CapabilityTokenInterface,
        signing_secret=signing_secret,
    )
    confirmation_dispatcher = resolve(
        "confirmation_dispatcher",
        ConfirmationDispatcherInterface,
        auto_approve_up_to=str(config.get("gatekeeper_auto_approve_up_to", "MEDIUM")),
        decision_callback=decision_callback,
        timeout_seconds=float(config.get("gatekeeper_confirmation_timeout_seconds", DEFAULT_CONFIRMATION_TIMEOUT_SECONDS)),
    )
    gatekeeper = resolve(
        "gatekeeper",
        GatekeeperInterface,
        confirmation_dispatcher=confirmation_dispatcher,
        capability_tokens=capability_tokens,
        require_confirmation_from=str(config.get("gatekeeper_require_confirmation_from", "HIGH")),
        path_confinement_enabled=config.gate_enabled("gate.security.path_confinement_enabled", True),
        denied_commands_guard_enabled=config.gate_enabled("gate.security.denied_commands_guard_enabled", True),
    )
    containment = resolve(
        "containment",
        ContainmentInterface,
        require_namespace_sandbox=config.gate_enabled("containment_require_namespace_sandbox", False),
        env_scrubbing_enabled=config.gate_enabled("gate.security.env_scrubbing_enabled", True),
    )
    tool_executor = resolve(
        "tool_executor",
        ToolExecutorInterface,
        gatekeeper=gatekeeper,
        containment=containment,
        process_supervisor=process_stack.supervisor,
        atomic_writer=storage_stack.atomic_writer,
    )
    return ActionStack(
        capability_tokens=capability_tokens,
        confirmation_dispatcher=confirmation_dispatcher,
        gatekeeper=gatekeeper,
        containment=containment,
        tool_executor=tool_executor,
    )
