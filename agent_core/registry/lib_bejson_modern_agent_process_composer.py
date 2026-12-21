# Domains: [global, python, data_bejson, libraries_105]
"""
lib_bejson_modern_agent_process_composer.py | Builds the process stack by resolving every component through the config-gated router | 10102 | 2026-11-10 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
"""
from dataclasses import dataclass
from typing import Optional

from agent_core.lib_bejson_modern_agent_constants import (
    DEFAULT_PROBE_BYTE_CAP, DEFAULT_PROCESS_GRACE_PERIOD_SECONDS,
    DEFAULT_PROCESS_GROUP_EMPTY_DEADLINE_SECONDS,
)
from agent_core.process.lib_bejson_modern_agent_process_recorder import NullProcessRecorder
from agent_core.registry.lib_bejson_modern_agent_component_router import ComponentRouter, DisabledComponent
from agent_core.registry.lib_bejson_modern_agent_storage_composer import StorageStack
from agent_core.spi.lib_bejson_modern_agent_interfaces import (
    ProbeChannelInterface, ProcessInspectorInterface, ProcessRecorderInterface, ProcessSupervisorInterface,
)

VERSION = 10107
PROCESS_SUBSYSTEM = "process"


@dataclass
class ProcessStack:
    inspector: ProcessInspectorInterface
    probe_channel: ProbeChannelInterface
    recorder: ProcessRecorderInterface
    supervisor: ProcessSupervisorInterface


def compose_process_stack(router: ComponentRouter, storage_stack: Optional[StorageStack] = None) -> ProcessStack:
    config = router.config
    resolve = lambda component, interface, **arguments: router.resolve(  # noqa: E731
        PROCESS_SUBSYSTEM, component, interface, **arguments)
    inspector = resolve("process_inspector", ProcessInspectorInterface)
    probe_channel = resolve("probe_channel", ProbeChannelInterface,
                            byte_cap=int(config.get("probe_byte_cap", DEFAULT_PROBE_BYTE_CAP)))
    recorder_arguments = ({"shard_store": storage_stack.shard_store, "registry": storage_stack.schema_registry}
                          if storage_stack else {})
    recorder = router.resolve_or_disabled(PROCESS_SUBSYSTEM, "process_recorder",
                                          ProcessRecorderInterface, **recorder_arguments)
    if isinstance(recorder, DisabledComponent):
        recorder = NullProcessRecorder()
    supervisor = resolve(
        "process_supervisor", ProcessSupervisorInterface,
        inspector=inspector, probe_channel=probe_channel, recorder=recorder,
        grace_period_seconds=float(config.get("process_grace_period_seconds", DEFAULT_PROCESS_GRACE_PERIOD_SECONDS)),
        group_empty_deadline_seconds=float(config.get("process_group_empty_deadline_seconds", DEFAULT_PROCESS_GROUP_EMPTY_DEADLINE_SECONDS)),
        escapee_sweep_enabled=config.gate_enabled("process_escapee_sweep_enabled", True),
        subreaper_enabled=config.gate_enabled("process_subreaper_enabled", False),
    )
    return ProcessStack(inspector, probe_channel, recorder, supervisor)
