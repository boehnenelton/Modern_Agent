"""
lib_bejson_modern_agent_process_components.py | Default implementations of the process-tier interfaces (selected via config only) | 10102 | 2026-11-10 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
"""
from agent_core.process.lib_bejson_modern_agent_probe_channel import NullByteProbeChannel
from agent_core.process.lib_bejson_modern_agent_process_group import PosixProcessSupervisor
from agent_core.process.lib_bejson_modern_agent_process_inspector import ProcInspector
from agent_core.process.lib_bejson_modern_agent_process_recorder import (
    NullProcessRecorder, ShardProcessRecorder,
)

VERSION = 10102

DefaultProcessInspector = ProcInspector
DefaultProbeChannel = NullByteProbeChannel
DefaultProcessSupervisor = PosixProcessSupervisor
DefaultShardProcessRecorder = ShardProcessRecorder


class DefaultNullProcessRecorder(NullProcessRecorder):
    """Accepts and ignores the composer's recorder arguments so config can swap it in."""

    def __init__(self, **_unused_arguments):
        pass
