"""
lib_bejson_modern_agent_session_composer.py | Builds session stack by resolving components through config-gated router | 10102 | 2026-11-10 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
"""
from dataclasses import dataclass
from pathlib import Path

from agent_core.lib_bejson_modern_agent_constants import (
    DEFAULT_MAX_TOOL_ITERATIONS_PER_TURN, DEFAULT_PAYLOAD_INLINE_CAP_BYTES,
)
from agent_core.registry.lib_bejson_modern_agent_component_router import ComponentRouter
from agent_core.registry.lib_bejson_modern_agent_process_composer import ProcessStack
from agent_core.registry.lib_bejson_modern_agent_storage_composer import StorageStack
from agent_core.session.lib_bejson_modern_agent_audit_trail import AuditTrailManager
from agent_core.session.lib_bejson_modern_agent_state_machine import StateMachineValidator
from agent_core.spi.lib_bejson_modern_agent_interfaces import ReconcilerInterface, SessionManagerInterface

VERSION = 10107
SESSION_SUBSYSTEM = "session"


@dataclass
class SessionStack:
    state_machine: StateMachineValidator
    audit_trail: AuditTrailManager
    session_manager: SessionManagerInterface
    reconciler: ReconcilerInterface


def compose_session_stack(router: ComponentRouter, storage_stack: StorageStack,
                          process_stack: ProcessStack, data_root_path: Path) -> SessionStack:
    config = router.config
    resolve = lambda component, interface, **arguments: router.resolve(  # noqa: E731
        SESSION_SUBSYSTEM, component, interface, **arguments)

    state_machine = resolve(
        "state_machine", StateMachineValidator,
        max_tool_iterations=int(config.get("max_tool_iterations_per_turn", DEFAULT_MAX_TOOL_ITERATIONS_PER_TURN)),
    )
    audit_trail = resolve(
        "audit_trail", AuditTrailManager,
        shard_store=storage_stack.shard_store,
        registry=storage_stack.schema_registry,
    )
    session_manager = resolve(
        "session_manager", SessionManagerInterface,
        registry=storage_stack.schema_registry,
        shard_store=storage_stack.shard_store,
        audit_trail=audit_trail,
        state_machine=state_machine,
        inspector=process_stack.inspector,
        database_root_path=storage_stack.shard_store.database_root_path,
        data_root_path=Path(data_root_path),
        payload_inline_cap=int(config.get("payload_inline_cap", DEFAULT_PAYLOAD_INLINE_CAP_BYTES)),
    )
    reconciler = resolve(
        "reconciler", ReconcilerInterface,
        database_root_path=storage_stack.shard_store.database_root_path,
        shard_store=storage_stack.shard_store,
        registry=storage_stack.schema_registry,
        inspector=process_stack.inspector,
    )
    return SessionStack(state_machine, audit_trail, session_manager, reconciler)
