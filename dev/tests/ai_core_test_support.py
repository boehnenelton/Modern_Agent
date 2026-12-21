# Domains: [global, python, data_bejson, libraries_105]
"""
ai_core_test_support.py | Shared offline helpers for AI_Core adapter tests (scripted Gemini REST transport, dispatcher and adapter builders) | 10102 | 2026-11-17 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | 3a7e91d2-6c40-4f58-8b1d-2e9f0a4c7b65
"""
import io
import json
import sys
import tempfile
import urllib.error
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Union

PROJECT_ROOT_PATH = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT_PATH))
sys.dont_write_bytecode = True

from agent_core.provider.lib_bejson_modern_agent_ai_core_transport import AICoreProviderTransport, _load_ai_core  # noqa: E402
from agent_core.spi.lib_bejson_modern_agent_interfaces import CredentialResolverInterface  # noqa: E402

TEST_KEY = "AIzaSyMockTestKey1234567890"
Scripted = Union[Dict[str, Any], Exception, Callable[[Dict[str, Any], Dict[str, str]], Any]]


class FixedCredentialResolver(CredentialResolverInterface):
    def resolve(self) -> tuple:
        return ("x-goog-api-key", TEST_KEY)


def text_response(text: str, tokens: int = 5, finish: str = "STOP") -> Dict[str, Any]:
    return {"candidates": [{"content": {"parts": [{"text": text}]}, "finishReason": finish}],
            "usageMetadata": {"totalTokenCount": tokens}}


def call_response(*calls: tuple, text: str = "", signature: Optional[str] = None, finish: str = "STOP") -> Dict[str, Any]:
    parts: List[Dict[str, Any]] = [{"text": text}] if text else []
    for name, args in calls:
        part: Dict[str, Any] = {"functionCall": {"name": name, "args": args}}
        if signature:
            part["thoughtSignature"] = signature
        parts.append(part)
    return {"candidates": [{"content": {"parts": parts}, "finishReason": finish}], "usageMetadata": {"totalTokenCount": 9}}


def http_error(status: int) -> urllib.error.HTTPError:
    return urllib.error.HTTPError("https://example.invalid", status, "err", {}, io.BytesIO(b'{"error":"x"}'))


class ScriptedGeminiTransport:
    """Injected into GeminiRestClient: records every request, replays a script (last entry repeats)."""

    def __init__(self, script: List[Scripted]):
        self.script = list(script)
        self.requests: List[Dict[str, Any]] = []
        self.headers: List[Dict[str, str]] = []

    def __call__(self, request_object, timeout_seconds):
        body = json.loads(request_object.data.decode("utf-8"))
        headers = {key.lower(): value for key, value in request_object.header_items()}
        self.requests.append(body)
        self.headers.append(headers)
        step = self.script.pop(0) if len(self.script) > 1 else self.script[0]
        if callable(step):
            step = step(body, headers)
        if isinstance(step, Exception):
            raise step
        return json.dumps(step).encode("utf-8")


def build_adapter(script: List[Scripted], tmp_dir: Path, **adapter_options: Any):
    """Real AI_Core dispatcher + GeminiRestClient over the scripted transport; returns (adapter, transport)."""
    ai_core = _load_ai_core()
    transport = ScriptedGeminiTransport(script)
    registry = ai_core["tooling"].ToolingRegistry(
        config_manager_instance=ai_core["tooling"].AIGlobalConfigManager(config_target_file_path=tmp_dir / "ai_core_cfg.105a.bejson"))
    dispatcher = ai_core["dispatcher"].AIDispatcher(tooling_registry=registry, auto_register_defaults=False)
    dispatcher.register_provider(ai_core["rest"].GeminiRestClient(transport=transport))
    options = {"ai_core_use_key_rotation": False, "initial_backoff_seconds": 0.001, "max_backoff_seconds": 0.005}
    options.update(adapter_options)
    adapter = AICoreProviderTransport(FixedCredentialResolver(), ai_core_dispatcher=dispatcher, **options)
    return adapter, transport
