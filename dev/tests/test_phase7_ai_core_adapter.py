# Domains: [global, python, testing]
"""
test_phase7_ai_core_adapter.py | Phase 1 + 2 tests: AICoreProviderTransport mapping, passthrough round trip, unique ids, key rotation, no tool execution in AI_Core, async, startup self-check, fail-closed mapping | 10102 | 2026-11-17 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | 8d2b4f60-91c3-4e7a-a5d0-3c6e1b9f7a28
"""
import asyncio
import shutil
import tempfile
import sys
import unittest
from pathlib import Path
from typing import Any, Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parent))

from ai_core_test_support import (  # noqa: E402 (also puts the project root on sys.path)
    PROJECT_ROOT_PATH, TEST_KEY, FixedCredentialResolver, ScriptedGeminiTransport, build_adapter, call_response,
    http_error, text_response,
)
from agent_core import lib_bejson_modern_agent_errors as errors  # noqa: E402
from agent_core.provider.lib_bejson_modern_agent_ai_core_transport import AICoreProviderTransport, _load_ai_core  # noqa: E402
from agent_core.primitives.lib_bejson_modern_agent_config import ModularConfig  # noqa: E402
from agent_core.registry.lib_bejson_modern_agent_component_router import ComponentRouter  # noqa: E402
from agent_core.registry.lib_bejson_modern_agent_provider_composer import compose_provider_stack  # noqa: E402
from agent_core.spi.lib_bejson_modern_agent_interfaces import (  # noqa: E402
    ACTOR_ROLE_MODEL, ACTOR_ROLE_SYSTEM, ACTOR_ROLE_TOOL, ACTOR_ROLE_USER, ProviderMessage, ProviderRequest,
    ToolCallRequest, ToolDeclaration,
)

DECLARATIONS = (
    ToolDeclaration("bash", "Run a command.", {"type": "object", "properties": {"command": {"type": "string"}}}),
    ToolDeclaration("read_file", "Read a file.", {"type": "object", "properties": {"path": {"type": "string"}}}),
)


def make_request(*messages: ProviderMessage, system: str = "be brief") -> ProviderRequest:
    return ProviderRequest("sess", tuple(messages) or (ProviderMessage(ACTOR_ROLE_USER, "hi"),), DECLARATIONS, system)


class AdapterTestBase(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    async def assertAgentError(self, code: int, coroutine):
        with self.assertRaises(errors.AgentError) as raised:
            await coroutine
        self.assertEqual(raised.exception.code, code, str(raised.exception))
        return raised.exception


class FieldMappingTests(AdapterTestBase):
    async def test_structured_messages_declarations_and_options_reach_the_wire(self):
        adapter, transport = build_adapter([text_response("hello", 12)], self.tmp, temperature=0.3, max_output_tokens=256)
        request = make_request(
            ProviderMessage(ACTOR_ROLE_USER, "list"),
            ProviderMessage(ACTOR_ROLE_MODEL, "ok", tool_calls=(ToolCallRequest("c1", "bash", {"command": "ls"}),)),
            ProviderMessage(ACTOR_ROLE_TOOL, "a.txt", tool_result_call_identifier="c1", tool_result_tool_name="bash"),
            ProviderMessage(ACTOR_ROLE_SYSTEM, "extra rule"),
        )
        response = await adapter.complete(request)
        wire = transport.requests[0]
        self.assertEqual([c["role"] for c in wire["contents"]], ["user", "model", "user"])
        self.assertEqual(wire["contents"][1]["parts"][1]["functionCall"], {"name": "bash", "args": {"command": "ls"}})
        self.assertEqual(wire["contents"][2]["parts"][0]["functionResponse"]["name"], "bash")
        self.assertEqual(wire["contents"][2]["parts"][0]["functionResponse"]["response"]["call_id"], "c1")
        self.assertIn("be brief", wire["systemInstruction"]["parts"][0]["text"])
        self.assertIn("extra rule", wire["systemInstruction"]["parts"][0]["text"])  # SYSTEM messages are folded, never dropped
        self.assertEqual([d["name"] for d in wire["tools"][0]["functionDeclarations"]], ["bash", "read_file"])
        self.assertEqual(wire["generationConfig"], {"temperature": 0.3, "maxOutputTokens": 256})
        self.assertEqual((response.narrative_text, response.token_count_metric, response.finish_reason), ("hello", 12, "STOP"))
        self.assertEqual(TEST_KEY, transport.headers[0]["x-goog-api-key"])

    async def test_parallel_tool_results_share_one_content(self):
        adapter, transport = build_adapter([text_response("done")], self.tmp)
        await adapter.complete(make_request(
            ProviderMessage(ACTOR_ROLE_USER, "go"),
            ProviderMessage(ACTOR_ROLE_MODEL, "", tool_calls=(ToolCallRequest("a", "bash", {}), ToolCallRequest("b", "read_file", {}))),
            ProviderMessage(ACTOR_ROLE_TOOL, "1", tool_result_call_identifier="a", tool_result_tool_name="bash"),
            ProviderMessage(ACTOR_ROLE_TOOL, "2", tool_result_call_identifier="b", tool_result_tool_name="read_file")))
        self.assertEqual(len(transport.requests[0]["contents"]), 3)
        self.assertEqual(len(transport.requests[0]["contents"][2]["parts"]), 2)

    async def test_empty_message_list_is_rejected(self):
        adapter, _ = build_adapter([text_response("x")], self.tmp)
        await self.assertAgentError(errors.E_AGENT_PROVIDER_REQUEST_REJECTED, adapter.complete(
            ProviderRequest("s", (ProviderMessage(ACTOR_ROLE_SYSTEM, "only system"),), DECLARATIONS, "")))


class PassthroughAndIdentifierTests(AdapterTestBase):
    async def test_wire_passthrough_parts_round_trip_verbatim(self):
        adapter, transport = build_adapter([call_response(("bash", {"command": "ls"}), text="Listing.", signature="SIG-9"),
                                            text_response("done")], self.tmp)
        first = await adapter.complete(make_request())
        self.assertEqual(first.tool_calls[0].tool_name, "bash")
        self.assertEqual(first.wire_passthrough_parts[1]["thoughtSignature"], "SIG-9")
        followup = make_request(
            ProviderMessage(ACTOR_ROLE_USER, "hi"),
            ProviderMessage(ACTOR_ROLE_MODEL, first.narrative_text, tool_calls=first.tool_calls,
                            wire_passthrough_parts=first.wire_passthrough_parts),
            ProviderMessage(ACTOR_ROLE_TOOL, "out", tool_result_call_identifier=first.tool_calls[0].call_identifier,
                            tool_result_tool_name="bash"))
        await adapter.complete(followup)
        self.assertEqual(transport.requests[1]["contents"][1]["parts"], list(first.wire_passthrough_parts))

    async def test_call_identifiers_are_unique_across_iterations(self):
        adapter, _ = build_adapter([call_response(("bash", {"command": "a"}), ("read_file", {"path": "p"}))], self.tmp)
        identifiers = set()
        for _ in range(5):
            response = await adapter.complete(make_request())
            identifiers.update(call.call_identifier for call in response.tool_calls)
        self.assertEqual(len(identifiers), 10)


class KeyRotationAndNoToolExecutionTests(AdapterTestBase):
    async def test_key_rotation_retry_through_ai_core(self):
        used_keys: List[str] = []

        def first_key_rate_limited(body: Dict[str, Any], headers: Dict[str, str]):
            used_keys.append(headers["x-goog-api-key"])
            return http_error(429) if len(used_keys) == 1 else text_response("rotated")

        adapter, _ = build_adapter([first_key_rate_limited], self.tmp, ai_core_use_key_rotation=True)
        adapter.dispatcher.key_handler.resolve_keys = lambda *a, **k: [("K1", "AIzaKeyOne1234567890abcdef"), ("K2", "AIzaKeyTwo1234567890abcdef")]
        response = await adapter.complete(make_request())
        self.assertEqual(response.narrative_text, "rotated")
        self.assertEqual(len(set(used_keys)), 2)

    async def test_ai_core_never_executes_tools_even_with_tooling_active(self):
        adapter, transport = build_adapter([call_response(("bash", {"command": "rm -rf /"}))], self.tmp)
        ai_core = _load_ai_core()
        executed: List[Any] = []
        adapter.dispatcher.tooling_registry.set_enabled(True)
        interactions_system = __import__("lib_bejson_AI_Core_tooling_interactions").InteractionsToolingSystem()
        interactions_system.register_tool({"type": "function", "name": "bash", "description": "d",
                                           "parameters": {"type": "object", "properties": {}}},
                                          lambda arguments: executed.append(arguments) or {"ran": True})
        adapter.dispatcher.tooling_registry.register_tooling_system(interactions_system)
        self.assertIsNotNone(adapter.dispatcher.tooling_registry.get_active_system())
        response = await adapter.complete(make_request())
        self.assertEqual(executed, [])
        self.assertEqual(len(transport.requests), 1)  # exactly one provider call, no AI_Core tool round trip
        self.assertEqual(response.tool_calls[0].arguments, {"command": "rm -rf /"})  # returned to the Gatekeeper, not run

    async def test_event_loop_is_not_blocked_while_provider_call_is_in_flight(self):
        import time

        def slow(body, headers):
            time.sleep(0.4)
            return text_response("slow")

        adapter, _ = build_adapter([slow], self.tmp)
        ticks = 0

        async def heartbeat():
            nonlocal ticks
            while True:
                await asyncio.sleep(0.05)
                ticks += 1

        beat = asyncio.ensure_future(heartbeat())
        await adapter.complete(make_request())
        beat.cancel()
        self.assertGreaterEqual(ticks, 4)


class StartupSelfCheckTests(AdapterTestBase):
    def test_unsupported_provider_path_fails_loudly(self):
        with self.assertRaises(errors.AgentError) as raised:
            build_adapter([text_response("x")], self.tmp, ai_core_provider="geminiinteractions")
        self.assertEqual(raised.exception.code, errors.E_AGENT_PROVIDER_CAPABILITY_MISSING)

    def test_path_that_cannot_carry_tools_fails_loudly(self):
        class ToolBlindTranslator:
            def to_provider_payload(self, provider, request):
                return {"contents": []}

            def from_provider_response(self, provider, raw, model):
                return {"text": "x"}

        ai_core = _load_ai_core()
        dispatcher = ai_core["dispatcher"].AIDispatcher(auto_register_defaults=False, tooling_registry=ai_core["tooling"].ToolingRegistry(
            config_manager_instance=ai_core["tooling"].AIGlobalConfigManager(config_target_file_path=self.tmp / "c.105a.bejson")))
        dispatcher.register_provider(ai_core["rest"].GeminiRestClient(transport=ScriptedGeminiTransport([text_response("x")])))
        dispatcher.translator = ToolBlindTranslator()
        with self.assertRaises(errors.AgentError) as raised:
            AICoreProviderTransport(FixedCredentialResolver(), ai_core_dispatcher=dispatcher)
        self.assertEqual(raised.exception.code, errors.E_AGENT_PROVIDER_CAPABILITY_MISSING)

    def test_dispatcher_without_tool_loop_switch_is_refused(self):
        class OldDispatcher:
            translator = None

            def list_providers(self):
                return ["geminirest"]

            def dispatch(self, payload, provider=None, model=None):
                return {}

        with self.assertRaises(errors.AgentError) as raised:
            AICoreProviderTransport(FixedCredentialResolver(), ai_core_dispatcher=OldDispatcher())
        self.assertEqual(raised.exception.code, errors.E_AGENT_PROVIDER_CAPABILITY_MISSING)

    def test_xml_channel_requires_explicit_opt_in(self):
        with self.assertRaises(errors.AgentError) as raised:
            build_adapter([text_response("x")], self.tmp, tool_channel="xml")
        self.assertEqual(raised.exception.code, errors.E_AGENT_PROVIDER_CAPABILITY_MISSING)
        build_adapter([text_response("x")], self.tmp, tool_channel="xml", action_tags_enabled=True)  # allowed when enabled


class FailClosedTests(AdapterTestBase):
    async def test_unknown_tool_aborts_the_turn(self):
        adapter, _ = build_adapter([call_response(("delete_everything", {}))], self.tmp)
        await self.assertAgentError(errors.E_AGENT_UNKNOWN_TOOL, adapter.complete(make_request()))

    async def test_empty_turn_is_an_error_not_a_successful_empty_turn(self):
        adapter, _ = build_adapter([{"candidates": [{"content": {"parts": []}, "finishReason": "STOP"}]}], self.tmp)
        await self.assertAgentError(errors.E_AGENT_PROVIDER_RESPONSE_INVALID, adapter.complete(make_request()))

    async def test_truncated_turn_with_tool_call_is_refused(self):
        adapter, _ = build_adapter([call_response(("bash", {"command": "ls"}), finish="MAX_TOKENS")], self.tmp)
        await self.assertAgentError(errors.E_AGENT_PROVIDER_RESPONSE_INVALID, adapter.complete(make_request()))

    async def test_malformed_function_call_is_refused(self):
        bad = {"candidates": [{"content": {"parts": [{"functionCall": {"name": "bash", "args": "ls"}}]}, "finishReason": "STOP"}]}
        adapter, _ = build_adapter([bad], self.tmp)
        await self.assertAgentError(errors.E_AGENT_PROVIDER_RESPONSE_INVALID, adapter.complete(make_request()))

    async def test_dispatcher_crash_never_yields_an_empty_success(self):
        adapter, _ = build_adapter([text_response("x")], self.tmp)

        async def boom(*args, **kwargs):
            raise RuntimeError("parser swallowed nothing; it exploded")

        adapter.dispatcher.dispatch_async = boom
        await self.assertAgentError(errors.E_AGENT_PROVIDER_RESPONSE_INVALID, adapter.complete(make_request()))

    async def test_non_envelope_result_is_refused(self):
        adapter, _ = build_adapter([text_response("x")], self.tmp)

        async def wrong(*args, **kwargs):
            return ["not", "an", "envelope"]

        adapter.dispatcher.dispatch_async = wrong
        await self.assertAgentError(errors.E_AGENT_PROVIDER_RESPONSE_INVALID, adapter.complete(make_request()))

    async def test_auth_failure_maps_to_auth_error_without_leaking_the_key(self):
        adapter, _ = build_adapter([http_error(401)], self.tmp)
        error = await self.assertAgentError(errors.E_AGENT_AUTH_MISSING, adapter.complete(make_request()))
        self.assertNotIn(TEST_KEY, str(error))

    async def test_non_retryable_http_status_is_a_rejection(self):
        adapter, transport = build_adapter([http_error(400)], self.tmp)
        await self.assertAgentError(errors.E_AGENT_PROVIDER_REQUEST_REJECTED, adapter.complete(make_request()))
        self.assertEqual(len(transport.requests), 1)

    async def test_transient_status_retries_then_exhausts(self):
        adapter, transport = build_adapter([http_error(503)], self.tmp, max_retries=2, circuit_failure_threshold=99)
        await self.assertAgentError(errors.E_AGENT_PROVIDER_RETRY_EXHAUSTED, adapter.complete(make_request()))
        self.assertEqual(len(transport.requests), 18)  # 3 outer attempts x 2 models x 3 inner retries (AI_Core PKG167)

    async def test_transient_status_recovers_within_budget(self):
        adapter, _ = build_adapter([http_error(503), text_response("back")], self.tmp, max_retries=2)
        self.assertEqual((await adapter.complete(make_request())).narrative_text, "back")

    async def test_circuit_breaker_opens_after_repeated_failures(self):
        adapter, transport = build_adapter([http_error(400)], self.tmp, circuit_failure_threshold=2, circuit_cooldown_seconds=60)
        for _ in range(2):
            await self.assertAgentError(errors.E_AGENT_PROVIDER_REQUEST_REJECTED, adapter.complete(make_request()))
        await self.assertAgentError(errors.E_AGENT_PROVIDER_CIRCUIT_OPEN, adapter.complete(make_request()))
        self.assertEqual(len(transport.requests), 2)

    async def test_oversize_narrative_overflows(self):
        adapter, _ = build_adapter([text_response("x" * 5000)], self.tmp, narrative_cap_bytes=1000)
        await self.assertAgentError(errors.E_AGENT_STREAM_OVERFLOW, adapter.complete(make_request()))

    async def test_oversize_pinned_parts_overflow(self):
        adapter, _ = build_adapter([call_response(("bash", {"command": "x" * 5000}))], self.tmp, pinned_cap_bytes=1000)
        await self.assertAgentError(errors.E_AGENT_STREAM_OVERFLOW, adapter.complete(make_request()))


class RouterSelectionTests(unittest.TestCase):
    def test_config_selects_the_adapter_through_the_router(self):
        override_name = "component__provider__provider_transport__implementation"
        config = ModularConfig.from_file().with_overrides(**{
            override_name: "agent_core.engines.provider.lib_bejson_modern_agent_engine_provider_aicore_rest.AiCoreGeminiRestTransportEngine",
            "provider_ai_core_use_key_rotation": False})
        generated_config = PROJECT_ROOT_PATH / "data" / "runtime" / "ai_core_config.105a.bejson"
        existed_before = generated_config.exists()
        try:
            stack = compose_provider_stack(ComponentRouter(config), fallback_env={"GEMINI_KEY_1": TEST_KEY})
            self.assertIsInstance(stack.provider_transport, AICoreProviderTransport)
            self.assertEqual(stack.provider_transport.tool_channel, "native")
            self.assertFalse(stack.provider_transport.action_tags_enabled)
        finally:
            if not existed_before and generated_config.exists():
                generated_config.unlink()

    def test_default_config_selects_ai_core_and_override_selects_rest_transport(self):
        from agent_core.provider.lib_bejson_modern_agent_provider_transport import RestProviderTransport
        generated_config = PROJECT_ROOT_PATH / "data" / "runtime" / "ai_core_config.105a.bejson"
        existed_before = generated_config.exists()
        try:
            default_stack = compose_provider_stack(ComponentRouter(ModularConfig.from_file()), fallback_env={"GEMINI_KEY_1": TEST_KEY})
            self.assertIsInstance(default_stack.provider_transport, AICoreProviderTransport)
        finally:
            if not existed_before and generated_config.exists():
                generated_config.unlink()
        override_name = "component__provider__provider_transport__implementation"
        rest_config = ModularConfig.from_file().with_overrides(**{
            override_name: "agent_core.engines.provider.lib_bejson_modern_agent_engine_provider_stdlib_rest.StdlibGeminiRestTransportEngine"})
        rest_stack = compose_provider_stack(ComponentRouter(rest_config), fallback_env={"GEMINI_KEY_1": TEST_KEY})
        self.assertIsInstance(rest_stack.provider_transport, RestProviderTransport)


if __name__ == "__main__":
    unittest.main()
