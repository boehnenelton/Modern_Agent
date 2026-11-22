"""
lib_bejson_modern_agent_action_components.py | Default implementations of Tier 5 action and gatekeeper interfaces (selected via config only) | 10102 | 2026-11-17 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
"""
from agent_core.action.lib_bejson_modern_agent_capability_tokens import HmacCapabilityTokenManager
from agent_core.action.lib_bejson_modern_agent_containment import DefaultContainment
from agent_core.action.lib_bejson_modern_agent_gatekeeper import DefaultGatekeeper, PolicyConfirmationDispatcher
from agent_core.action.lib_bejson_modern_agent_tool_executor import DefaultToolExecutor

VERSION = 10102

DefaultCapabilityTokens = HmacCapabilityTokenManager
DefaultConfirmationDispatcher = PolicyConfirmationDispatcher
DefaultActionGatekeeper = DefaultGatekeeper
DefaultProcessContainment = DefaultContainment
DefaultActionExecutor = DefaultToolExecutor
