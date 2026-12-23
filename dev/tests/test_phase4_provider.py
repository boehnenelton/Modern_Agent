# Domains: [global, python, testing]
"""
test_phase4_provider.py | Phase 4 provider transport tests (TC_NET_01..05, SSE/JSON, query-leak guard, bounded accumulator, retries, circuit breaker, gating) | 10102 | 2026-11-17 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
"""
import http.server
import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

PROJECT_ROOT_PATH = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT_PATH))
sys.dont_write_bytecode = True

from agent_core import lib_bejson_modern_agent_errors as errors  # noqa: E402
from agent_core.primitives.lib_bejson_modern_agent_config import ModularConfig  # noqa: E402
from agent_core.provider.lib_bejson_modern_agent_credentials import VaultCredentialResolver  # noqa: E402
from agent_core.provider.lib_bejson_modern_agent_provider_transport import (  # noqa: E402
    RestProviderTransport, resolve_canonical_model_id, validate_url_no_query_auth,
)
from agent_core.provider.lib_bejson_modern_agent_stream_accumulator import BoundedStreamAccumulator  # noqa: E402
from agent_core.registry.lib_bejson_modern_agent_component_router import ComponentRouter  # noqa: E402
from agent_core.registry.lib_bejson_modern_agent_provider_composer import compose_provider_stack  # noqa: E402
from agent_core.spi.lib_bejson_modern_agent_interfaces import (  # noqa: E402
    ACTOR_ROLE_USER, ProviderMessage, ProviderRequest,
)


class _MockProviderHandler(http.server.BaseHTTPRequestHandler):
    routes = {}
    received_headers = []
    attempt_counter = 0

    def log_message(self, format_str, *args):
        return

    def do_POST(self):
        _MockProviderHandler.attempt_counter += 1
        _MockProviderHandler.received_headers.append({k.lower(): v for k, v in self.headers.items()})
        content_len = int(self.headers.get("Content-Length", "0"))
        _ = self.rfile.read(content_len) if content_len else b""
        handler_fn = _MockProviderHandler.routes.get("handler")
        if handler_fn is not None:
            handler_fn(self)
            return
        body = json.dumps({
            "candidates": [{
                "content": {"parts": [{"text": "hello from mock"}]},
                "finishReason": "STOP",
            }],
            "usageMetadata": {"totalTokenCount": 12},
        }).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class Phase4ProviderTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        _MockProviderHandler.routes = {}
        _MockProviderHandler.received_headers = []
        _MockProviderHandler.attempt_counter = 0
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _MockProviderHandler)
        self.port = self.server.server_address[1]
        self.server_thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.server_thread.start()
        self.base_url = f"http://127.0.0.1:{self.port}/v1beta"
        self.resolver = VaultCredentialResolver(
            key_reference="TEST_API_KEY",
            header_name="x-goog-api-key",
            fallback_env={"TEST_API_KEY": "secret-test-key-value"},
        )

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def test_model_resolution_via_ai_registry(self):
        self.assertEqual(resolve_canonical_model_id("Gemini_Flash_Latest"), "gemini-flash-latest")
        self.assertEqual(resolve_canonical_model_id("Gemini_4_Argon"), "gemini-4-argon")

    def test_tc_net_02_query_auth_leak_prevented(self):
        with self.assertRaises(errors.AgentError) as caught:
            validate_url_no_query_auth("https://example.com/v1/models?key=12345")
        self.assertEqual(caught.exception.code, errors.E_AGENT_QUERY_AUTH_LEAK_PREVENTED)

        with self.assertRaises(errors.AgentError) as caught2:
            validate_url_no_query_auth("https://example.com/v1/models?foo=secret-val", "secret-val")
        self.assertEqual(caught2.exception.code, errors.E_AGENT_QUERY_AUTH_LEAK_PREVENTED)

        transport = RestProviderTransport(
            self.resolver,
            base_url=f"{self.base_url}/models/gemini-flash-latest:generateContent?api_key=leaked",
        )
        req = ProviderRequest(session_uuid="s1", messages=(ProviderMessage(ACTOR_ROLE_USER, "hi"),))
        with self.assertRaises(errors.AgentError) as caught3:
            import asyncio
            asyncio.run(transport.complete(req))
        self.assertEqual(caught3.exception.code, errors.E_AGENT_QUERY_AUTH_LEAK_PREVENTED)
        self.assertEqual(_MockProviderHandler.attempt_counter, 0)

    def test_credential_resolver_vault_and_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            vault_file = Path(tmp) / "secureenv_file.json"
            vault_file.write_text(json.dumps({
                "Format": "BEJSON",
                "Format_Version": "105a",
                "Format_Creator": "Elton Boehnen",
                "Records_Type": ["SecureEnv"],
                "Fields": [
                    {"name": "var_name", "type": "string", "field_uuid": "11111111-1111-4111-8111-111111111111"},
                    {"name": "var_value", "type": "string", "field_uuid": "22222222-2222-4222-8222-222222222222"},
                ],
                "Values": [["33333333-3333-4333-8333-333333333333", "MY_VAULT_KEY", "vault-secret-999"]],
            }), encoding="utf-8")
            resolver = VaultCredentialResolver(
                key_reference="MY_VAULT_KEY",
                header_name="Authorization",
                secureenv_path=vault_file,
                fallback_env={},
            )
            self.assertEqual(resolver.resolve(), ("Authorization", "vault-secret-999"))

            missing_resolver = VaultCredentialResolver(
                key_reference="NONEXISTENT_KEY_XYZ",
                secureenv_path=vault_file,
                fallback_env={},
            )
            with self.assertRaises(errors.AgentError) as caught:
                missing_resolver.resolve()
            self.assertEqual(caught.exception.code, errors.E_AGENT_AUTH_MISSING)

    def test_tc_net_03_bounded_stream_accumulator_caps_and_deadline(self):
        acc = BoundedStreamAccumulator(pinned_cap_bytes=16, narrative_cap_bytes=10, line_cap_bytes=12, deadline_seconds=5.0)
        acc.append_narrative("12345")
        with self.assertRaises(errors.AgentError) as caught:
            acc.append_narrative("678901")
        self.assertEqual(caught.exception.code, errors.E_AGENT_STREAM_OVERFLOW)

        with self.assertRaises(errors.AgentError) as caught_line:
            acc.feed_line(b"x" * 20)
        self.assertEqual(caught_line.exception.code, errors.E_AGENT_STREAM_OVERFLOW)

        with self.assertRaises(errors.AgentError) as caught_pin:
            acc.append_pinned(b"p" * 20)
        self.assertEqual(caught_pin.exception.code, errors.E_AGENT_STREAM_OVERFLOW)

        expired = BoundedStreamAccumulator(deadline_seconds=0.01)
        time.sleep(0.02)
        with self.assertRaises(errors.AgentError) as caught_dl:
            expired.check_deadline()
        self.assertEqual(caught_dl.exception.code, errors.E_AGENT_STREAM_DEADLINE)

    async def test_tc_net_01_header_auth_and_sse_tool_call_parsing(self):
        def sse_handler(req_handler):
            frames = [
                {"candidates": [{"content": {"parts": [{"text": "Checking workspace... "}]}}]},
                {"candidates": [{
                    "content": {"parts": [{"functionCall": {"id": "c1", "name": "bash", "args": {"command": "pwd"}}}]},
                    "finishReason": "STOP",
                }], "usageMetadata": {"totalTokenCount": 42}},
            ]
            payload = "".join(f"data: {json.dumps(f)}\n\n" for f in frames) + "data: [DONE]\n\n"
            raw = payload.encode("utf-8")
            req_handler.send_response(200)
            req_handler.send_header("Content-Type", "text/event-stream")
            req_handler.send_header("Content-Length", str(len(raw)))
            req_handler.end_headers()
            req_handler.wfile.write(raw)

        _MockProviderHandler.routes["handler"] = sse_handler
        transport = RestProviderTransport(self.resolver, base_url=self.base_url)
        resp = await transport.complete(ProviderRequest("s1", (ProviderMessage(ACTOR_ROLE_USER, "run pwd"),)))
        self.assertEqual(resp.narrative_text, "Checking workspace... ")
        self.assertEqual(len(resp.tool_calls), 1)
        self.assertEqual(resp.tool_calls[0].tool_name, "bash")
        self.assertEqual(resp.tool_calls[0].arguments, {"command": "pwd"})
        self.assertEqual(resp.token_count_metric, 42)
        self.assertEqual(_MockProviderHandler.received_headers[0].get("x-goog-api-key"), "secret-test-key-value")

    async def test_tc_net_04_retry_on_429_and_503_with_retry_after(self):
        def flaky_handler(req_handler):
            if _MockProviderHandler.attempt_counter < 3:
                req_handler.send_response(429 if _MockProviderHandler.attempt_counter == 1 else 503)
                req_handler.send_header("Retry-After", "0.02")
                req_handler.end_headers()
                return
            body = json.dumps({"candidates": [{"content": {"parts": [{"text": "recovered"}]}, "finishReason": "STOP"}]}).encode()
            req_handler.send_response(200)
            req_handler.send_header("Content-Type", "application/json")
            req_handler.send_header("Content-Length", str(len(body)))
            req_handler.end_headers()
            req_handler.wfile.write(body)

        _MockProviderHandler.routes["handler"] = flaky_handler
        transport = RestProviderTransport(self.resolver, base_url=self.base_url, max_retries=3, initial_backoff_seconds=0.01)
        resp = await transport.complete(ProviderRequest("s1", (ProviderMessage(ACTOR_ROLE_USER, "hi"),)))
        self.assertEqual(resp.narrative_text, "recovered")
        self.assertEqual(_MockProviderHandler.attempt_counter, 3)

    async def test_tc_net_05_retry_exhausted_and_circuit_breaker(self):
        def always_503(req_handler):
            req_handler.send_response(503)
            req_handler.end_headers()

        _MockProviderHandler.routes["handler"] = always_503
        transport = RestProviderTransport(
            self.resolver, base_url=self.base_url,
            max_retries=1, initial_backoff_seconds=0.01,
            circuit_failure_threshold=2, circuit_cooldown_seconds=5.0,
        )
        req = ProviderRequest("s1", (ProviderMessage(ACTOR_ROLE_USER, "hi"),))
        with self.assertRaises(errors.AgentError) as c1:
            await transport.complete(req)
        self.assertEqual(c1.exception.code, errors.E_AGENT_PROVIDER_RETRY_EXHAUSTED)

        with self.assertRaises(errors.AgentError) as c2:
            await transport.complete(req)
        self.assertEqual(c2.exception.code, errors.E_AGENT_PROVIDER_RETRY_EXHAUSTED)

        prior_attempts = _MockProviderHandler.attempt_counter
        with self.assertRaises(errors.AgentError) as c3:
            await transport.complete(req)
        self.assertEqual(c3.exception.code, errors.E_AGENT_PROVIDER_CIRCUIT_OPEN)
        self.assertEqual(_MockProviderHandler.attempt_counter, prior_attempts)

    def test_provider_stack_gating(self):
        config = ModularConfig.from_file()
        stack = compose_provider_stack(
            ComponentRouter(config),
            fallback_env={"GEMINI_KEY_1": "k"},
            base_url_override=self.base_url,
        )
        self.assertIsNotNone(stack.provider_transport)

        disabled_cfg = config.with_overrides(component__provider__provider_transport__enabled=False)
        with self.assertRaises(errors.AgentError) as c_comp:
            compose_provider_stack(ComponentRouter(disabled_cfg), fallback_env={"GEMINI_KEY_1": "k"})
        self.assertEqual(c_comp.exception.code, errors.E_AGENT_ENGINE_DISABLED)

        sub_cfg = config.with_overrides(subsystem__provider__enabled=False)
        with self.assertRaises(errors.AgentError) as c_sub:
            compose_provider_stack(ComponentRouter(sub_cfg), fallback_env={"GEMINI_KEY_1": "k"})
        self.assertEqual(c_sub.exception.code, errors.E_AGENT_GATE_DISABLED_CASCADE)


if __name__ == "__main__":
    unittest.main()
