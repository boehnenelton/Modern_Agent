"""
lib_bejson_modern_agent_session_components.py | Default implementations of session-tier interfaces | 10102 | 2026-11-10 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
"""
from agent_core.session.lib_bejson_modern_agent_audit_trail import AuditTrailManager
from agent_core.session.lib_bejson_modern_agent_reconciliation import StartupReconciler
from agent_core.session.lib_bejson_modern_agent_session_manager import MultiSessionManager
from agent_core.session.lib_bejson_modern_agent_state_machine import StateMachineValidator

VERSION = 10102

DefaultStateMachineValidator = StateMachineValidator
DefaultAuditTrailManager = AuditTrailManager
DefaultSessionManager = MultiSessionManager
DefaultReconciler = StartupReconciler
