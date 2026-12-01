"""
lib_bejson_modern_agent_session_components.py | Deprecated V10108 compatibility shim re-exporting canonical Tier 3 session engines | 10108 | 2026-11-29 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
"""
from agent_core.engines.session.lib_bejson_modern_agent_engine_session_audit_wal import WriteAheadShardAuditEngine
from agent_core.engines.session.lib_bejson_modern_agent_engine_session_fsm_strict import StrictTurnStateMachineEngine
from agent_core.engines.session.lib_bejson_modern_agent_engine_session_manager_sharded import ShardedMultiSessionEngine
from agent_core.engines.session.lib_bejson_modern_agent_engine_session_reconciler_startup import StartupIntegrityReconcilerEngine

VERSION = 10108
DEPRECATED_SHIM = True

DefaultStateMachineValidator = StrictTurnStateMachineEngine
DefaultAuditTrailManager = WriteAheadShardAuditEngine
DefaultSessionManager = ShardedMultiSessionEngine
DefaultReconciler = StartupIntegrityReconcilerEngine
