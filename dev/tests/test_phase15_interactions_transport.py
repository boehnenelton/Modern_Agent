# Domains: [global, python, testing]
"""Phase 15 tests: AiCoreInteractionsTransportEngine session-store chain persistence & AST tool_loop_enabled=False guard."""
from __future__ import annotations

import ast
import asyncio
import sys
import tempfile
import unittest
from pathlib import Path

_MA_ROOT = Path(__file__).resolve().parent.parent.parent
if str(_MA_ROOT) not in sys.path:
    sys.path.insert(0, str(_MA_ROOT))

from agent_core.engines.provider.lib_bejson_modern_agent_engine_provider_aicore_interactions import (  # noqa: E402
    AiCoreInteractionsTransportEngine,
)
from agent_core.spi.lib_bejson_modern_agent_interfaces import (  # noqa: E402
    ProviderMessage,
    ProviderRequest,
)


class _DummyCredResolver:
    def resolve(self):
        return ("x-goog-api-key", "DUMMY_TEST_KEY")


class _FakeDispatcher:
    def __init__(self) -> None:
        self.calls = []
        self.counter = 0
        self.clients = {"geminiinteractions": object(), "geminirest": object()}
        self._clients = self.clients
    def list_providers(self):
        return list(self.clients.keys())

    def dispatch(self, payload, *, provider, model, vault_path=None, explicit_keys=None, max_key_retries=0, tool_loop_enabled=True):
        return {}

    async def dispatch_async(self, payload, *, provider, model, vault_path=None, explicit_keys=None, max_key_retries=0, tool_loop_enabled=True):
        self.counter += 1
        self.calls.append({"payload": dict(payload), "provider": provider, "model": model, "tool_loop_enabled": tool_loop_enabled})
        return {
            "text": f"reply-{self.counter}",
            "tool_calls": [],
            "finish_reason": "STOP",
            "interaction_id": f"int_{self.counter}",
            "effective_model": model,
            "usage": {"totalTokenCount": 10},
        }


class Phase15InteractionsTransportTests(unittest.TestCase):
    def test_interactions_chain_persists_in_session_store_and_resets_on_model_change(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sess_dir = Path(tmp) / "sessions"
            disp = _FakeDispatcher()
            eng = AiCoreInteractionsTransportEngine(
                credential_resolver=_DummyCredResolver(),
                model_name="gemini-3.8-flash",
                session_store_dir=sess_dir,
                use_key_rotation=False,
                ai_core_dispatcher=disp,
            )
            req = ProviderRequest(
                session_uuid="sess-int-1",
                messages=(ProviderMessage(actor_role_enum="USER", content_text="hello"),),
                tool_declarations=(),
                system_instruction_text="sys",
            )
            r1 = asyncio.run(eng.complete(req))
            self.assertEqual(r1.narrative_text, "reply-1")
            self.assertEqual(disp.calls[0]["provider"], "geminiinteractions")
            self.assertIs(disp.calls[0]["tool_loop_enabled"], False)
            self.assertNotIn("previous_interaction_id", disp.calls[0]["payload"])

            # New engine instance reading same session_store_dir must chain previous_interaction_id="int_1"
            eng2 = AiCoreInteractionsTransportEngine(
                credential_resolver=_DummyCredResolver(),
                model_name="gemini-3.8-flash",
                session_store_dir=sess_dir,
                use_key_rotation=False,
                ai_core_dispatcher=disp,
            )
            r2 = asyncio.run(eng2.complete(req))
            self.assertEqual(r2.narrative_text, "reply-2")
            self.assertEqual(disp.calls[1]["payload"].get("previous_interaction_id"), "int_1")

            # Failover to gemini-3.6-flash must drop previous_interaction_id
            eng3 = AiCoreInteractionsTransportEngine(
                credential_resolver=_DummyCredResolver(),
                model_name="gemini-3.6-flash",
                session_store_dir=sess_dir,
                use_key_rotation=False,
                ai_core_dispatcher=disp,
            )
            asyncio.run(eng3.complete(req))
            self.assertNotIn("previous_interaction_id", disp.calls[2]["payload"])

    def test_default_dispatcher_registers_geminiinteractions_without_mock(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            eng = AiCoreInteractionsTransportEngine(
                credential_resolver=_DummyCredResolver(),
                model_name='gemini-3.8-flash',
                session_store_dir=Path(tmp) / 'sessions',
                ai_core_config_path=Path(tmp) / 'ai_global_config.105a.bejson',
                use_key_rotation=False,
            )
            self.assertIn('geminiinteractions', eng.dispatcher.list_providers())

    def test_ast_every_ai_core_dispatch_sets_tool_loop_enabled_false(self) -> None:
        checked = 0
        for pyf in (_MA_ROOT / "agent_core").rglob("*.py"):
            tree = ast.parse(pyf.read_text(encoding="utf-8"), filename=str(pyf))
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                    if node.func.attr in ("dispatch", "dispatch_async"):
                        kw = {k.arg: k.value for k in node.keywords if k.arg}
                        self.assertIn("tool_loop_enabled", kw, f"{pyf}:{node.lineno} missing tool_loop_enabled")
                        self.assertIsInstance(kw["tool_loop_enabled"], ast.Constant)
                        self.assertIs(kw["tool_loop_enabled"].value, False, f"{pyf}:{node.lineno} tool_loop_enabled must be False")
                        checked += 1
        self.assertGreaterEqual(checked, 2)


if __name__ == "__main__":
    unittest.main()
