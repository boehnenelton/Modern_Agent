"""
lib_bejson_modern_agent_process_components.py | Deprecated V10108 compatibility shim re-exporting canonical Tier 2 process engines | 10108 | 2026-11-29 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
"""
from agent_core.engines.process.lib_bejson_modern_agent_engine_process_inspector_procfs import ProcfsProcessInspectorEngine
from agent_core.engines.process.lib_bejson_modern_agent_engine_process_probe_fd3 import Fd3NullByteProbeChannelEngine
from agent_core.engines.process.lib_bejson_modern_agent_engine_process_recorder_null import NullProcessRecorderEngine
from agent_core.engines.process.lib_bejson_modern_agent_engine_process_recorder_shard import ShardProcessRecorderEngine
from agent_core.engines.process.lib_bejson_modern_agent_engine_process_supervisor_posix import PosixGroupSupervisorEngine

VERSION = 10108
DEPRECATED_SHIM = True

DefaultProcessInspector = ProcfsProcessInspectorEngine
DefaultProbeChannel = Fd3NullByteProbeChannelEngine
DefaultProcessSupervisor = PosixGroupSupervisorEngine
DefaultShardProcessRecorder = ShardProcessRecorderEngine
DefaultNullProcessRecorder = NullProcessRecorderEngine
