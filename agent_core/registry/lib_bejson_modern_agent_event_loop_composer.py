# Domains: [global, python, bejson105, libraries_105]
"""
lib_bejson_modern_agent_event_loop_composer.py | Builds the Tier 6 orchestrator stack by resolving components through the config-gated router | 10102 | 2026-11-17 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
"""
from dataclasses import dataclass
from pathlib import Path

from agent_core.registry.lib_bejson_modern_agent_action_composer import ActionStack
from agent_core.registry.lib_bejson_modern_agent_component_router import ComponentRouter
from agent_core.registry.lib_bejson_modern_agent_provider_composer import ProviderStack
from agent_core.registry.lib_bejson_modern_agent_session_composer import SessionStack
from agent_core.spi.lib_bejson_modern_agent_interfaces import OrchestratorInterface

VERSION = 10102
EVENT_LOOP_SUBSYSTEM = "event_loop"


@dataclass
class EventLoopStack:
    orchestrator: OrchestratorInterface


def compose_event_loop_stack(router: ComponentRouter,
                             session_stack: SessionStack,
                             provider_stack: ProviderStack,
                             action_stack: ActionStack,
                             data_root_path: Path,
                             system_instruction_text: str = "",
                             install_signal_handlers: bool = False) -> EventLoopStack:
    orchestrator = router.resolve(
        EVENT_LOOP_SUBSYSTEM,
        "orchestrator",
        OrchestratorInterface,
        session_manager=session_stack.session_manager,
        reconciler=session_stack.reconciler,
        provider_transport=provider_stack.provider_transport,
        gatekeeper=action_stack.gatekeeper,
        tool_executor=action_stack.tool_executor,
        data_root_path=Path(data_root_path),
        system_instruction_text=system_instruction_text,
        install_signal_handlers=bool(install_signal_handlers or router.config.gate_enabled("gate.execution.signal_handlers_enabled", default=False)),
        tool_loop_bound_enforced=router.config.gate_enabled("gate.execution.tool_loop_bound_enforced", default=True),
        loop_detector_enabled=router.config.gate_enabled("gate.execution.loop_detector_enabled", default=True),
        concurrent_read_batching_enabled=router.config.gate_enabled("gate.execution.concurrent_read_batching_enabled", default=True),
        three_tier_memory_enabled=router.config.gate_enabled("gate.storage.three_tier_memory_enabled", default=True),
    )
    return EventLoopStack(orchestrator=orchestrator)
