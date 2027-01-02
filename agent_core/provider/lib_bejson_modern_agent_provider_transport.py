# Domains: [global, python, bejson105, libraries_105]
"""
lib_bejson_modern_agent_provider_transport.py | Zero-SDK REST provider transport with header-only auth, query-leak guard, bounded streaming, retry/backoff, and circuit breaker | 10110 | 2026-12-18 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | 15ab0e5f-1beb-4859-9309-24fd96335915
"""
import asyncio
import json
import logging
import random
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from typing import Any, Dict, List, Optional, Tuple

from agent_core.lib_bejson_modern_agent_errors import (
    E_AGENT_PROVIDER_CIRCUIT_OPEN, E_AGENT_PROVIDER_REQUEST_REJECTED,
    E_AGENT_PROVIDER_RESPONSE_INVALID, E_AGENT_PROVIDER_RETRY_EXHAUSTED,
    E_AGENT_QUERY_AUTH_LEAK_PREVENTED, E_AGENT_STREAM_DEADLINE,
    E_AGENT_STREAM_OVERFLOW, AgentError,
)
from agent_core.primitives.lib_bejson_modern_agent_core_bootstrap import PROJECT_ROOT_PATH
from agent_core.provider.lib_bejson_modern_agent_stream_accumulator import (
    BoundedStreamAccumulator, DEFAULT_LINE_CAP_BYTES, DEFAULT_NARRATIVE_CAP_BYTES,
    DEFAULT_PINNED_CAP_BYTES, DEFAULT_STREAM_DEADLINE_SECONDS,
)
from agent_core.spi.lib_bejson_modern_agent_interfaces import (
    ACTOR_ROLE_MODEL, ACTOR_ROLE_TOOL, ACTOR_ROLE_USER,
    CredentialResolverInterface, ProviderMessage, ProviderRequest,
    ProviderResponse, ProviderTransportInterface, ToolCallRequest,
)

VENDORED_AI_DIRECTORY_PATH = PROJECT_ROOT_PATH / "lib" / "AI_Core"  # pre-rename lib/AI was removed in 10103
if VENDORED_AI_DIRECTORY_PATH.is_dir() and str(VENDORED_AI_DIRECTORY_PATH) not in sys.path:
    sys.path.insert(0, str(VENDORED_AI_DIRECTORY_PATH))

import lib_bejson_AI_Core_models as ai_models_module  # noqa: E402

VERSION = 10110
LOGGER = logging.getLogger("modern_agent.provider")
FORBIDDEN_QUERY_PARAM_NAMES = frozenset({"key", "api_key", "apikey", "token", "access_token", "auth", "secret", "password"})
RETRYABLE_HTTP_STATUS_CODES = frozenset({408, 429, 500, 502, 503, 504})
DEFAULT_MODEL_NAME = "Gemini_3_8_Flash"
DEFAULT_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"


def resolve_canonical_model_id(model_name_or_alias: str) -> str:
    return ai_models_module.Resolve_Model_Identifier(model_name_or_alias)


def validate_url_no_query_auth(endpoint_url: str, secret_value: str = "") -> None:
    """Reject any URL carrying auth keys or secret tokens in the query string (E543)."""
    parsed = urllib.parse.urlsplit(endpoint_url)
    if not parsed.query:
        return
    if secret_value and secret_value in parsed.query:
        raise AgentError("secret token detected in URL query string", E_AGENT_QUERY_AUTH_LEAK_PREVENTED)
    for param_name, _ in urllib.parse.parse_qsl(parsed.query, keep_blank_values=True):
        if param_name.strip().lower() in FORBIDDEN_QUERY_PARAM_NAMES:
            raise AgentError(
                f"forbidden authentication query parameter {param_name!r} in URL",
                E_AGENT_QUERY_AUTH_LEAK_PREVENTED,
            )


def build_gemini_payload(request: ProviderRequest) -> dict:
    """Serialize ProviderRequest into canonical Gemini REST generateContent JSON structure."""
    contents: List[dict] = []
    for message in request.messages:
        if isinstance(message, ProviderMessage):
            if message.actor_role_enum == ACTOR_ROLE_USER:
                contents.append({"role": "user", "parts": [{"text": message.content_text}]})
            elif message.actor_role_enum == ACTOR_ROLE_MODEL:
                parts: List[dict] = []
                if message.wire_passthrough_parts:
                    parts.extend(message.wire_passthrough_parts)
                else:
                    if message.content_text:
                        parts.append({"text": message.content_text})
                    for tc in message.tool_calls:
                        parts.append({
                            "functionCall": {
                                "name": tc.tool_name,
                                "args": dict(tc.arguments),
                            }
                        })
                contents.append({"role": "model", "parts": parts or [{"text": ""}]})
            elif message.actor_role_enum == ACTOR_ROLE_TOOL:
                contents.append({
                    "role": "user",
                    "parts": [{
                        "functionResponse": {
                            "name": message.tool_result_tool_name or "tool",
                            "response": {
                                "call_id": message.tool_result_call_identifier,
                                "output": message.content_text,
                            },
                        }
                    }],
                })
    payload: Dict[str, Any] = {"contents": contents}
    if request.system_instruction_text:
        payload["systemInstruction"] = {"parts": [{"text": request.system_instruction_text}]}
    if request.tool_declarations:
        payload["tools"] = [{
            "functionDeclarations": [
                {
                    "name": decl.tool_name,
                    "description": decl.description_text,
                    "parameters": dict(decl.parameters_schema),
                }
                for decl in request.tool_declarations
            ]
        }]
    return payload


class RestProviderTransport(ProviderTransportInterface):
    """Zero-SDK REST transport with header-only auth, bounded accumulator, retries, and circuit breaker."""

    def __init__(self, credential_resolver: CredentialResolverInterface,
                 base_url: str = DEFAULT_BASE_URL,
                 model_name: str = DEFAULT_MODEL_NAME,
                 pinned_cap_bytes: int = DEFAULT_PINNED_CAP_BYTES,
                 narrative_cap_bytes: int = DEFAULT_NARRATIVE_CAP_BYTES,
                 line_cap_bytes: int = DEFAULT_LINE_CAP_BYTES,
                 stream_deadline_seconds: float = DEFAULT_STREAM_DEADLINE_SECONDS,
                 request_timeout_seconds: float = 30.0,
                 max_retries: int = 3,
                 initial_backoff_seconds: float = 0.1,
                 max_backoff_seconds: float = 5.0,
                 circuit_failure_threshold: int = 3,
                 circuit_cooldown_seconds: float = 10.0,
                 **adapter_only_options):
        # One factory signature serves every transport; options owned by AI_Core-based transports are ignored here.
        self.credential_resolver = credential_resolver
        self.base_url = base_url.rstrip("/")
        self.model_id = resolve_canonical_model_id(model_name)
        self.pinned_cap_bytes = pinned_cap_bytes
        self.narrative_cap_bytes = narrative_cap_bytes
        self.line_cap_bytes = line_cap_bytes
        self.stream_deadline_seconds = stream_deadline_seconds
        self.request_timeout_seconds = request_timeout_seconds
        self.circuit_breaker_enabled = bool(adapter_only_options.get('circuit_breaker_enabled', True))
        self.query_leak_guard_enabled = bool(adapter_only_options.get('query_leak_guard_enabled', True))
        self.max_retries = max_retries
        self.initial_backoff_seconds = initial_backoff_seconds
        self.max_backoff_seconds = max_backoff_seconds
        self.circuit_failure_threshold = circuit_failure_threshold
        self.circuit_cooldown_seconds = circuit_cooldown_seconds
        self._consecutive_failures = 0
        self._circuit_opened_until = 0.0

    def _build_endpoint_url(self) -> str:
        if "?" in self.base_url or self.base_url.endswith(":generateContent"):
            return self.base_url
        return f"{self.base_url}/models/{self.model_id}:generateContent"

    def _check_circuit(self) -> None:
        now = time.monotonic()
        if self._circuit_opened_until > now:
            raise AgentError("provider circuit breaker is open", E_AGENT_PROVIDER_CIRCUIT_OPEN)

    def _record_success(self) -> None:
        self._consecutive_failures = 0
        self._circuit_opened_until = 0.0

    def _record_failure(self) -> None:
        self._consecutive_failures += 1
        if self._consecutive_failures >= self.circuit_failure_threshold:
            self._circuit_opened_until = time.monotonic() + self.circuit_cooldown_seconds

    def _parse_frame_into_accumulator(self, frame_obj: dict, accumulator: BoundedStreamAccumulator,
                                      tool_calls: List[ToolCallRequest],
                                      passthrough_parts: List[dict]) -> Tuple[str, int]:
        finish_reason = "STOP"
        tokens = 0
        usage = frame_obj.get("usageMetadata") or {}
        if "totalTokenCount" in usage:
            tokens = int(usage["totalTokenCount"])
        for candidate in frame_obj.get("candidates", []):
            if candidate.get("finishReason"):
                finish_reason = str(candidate["finishReason"])
            content = candidate.get("content") or {}
            for part in content.get("parts", []):
                if "text" in part and part["text"]:
                    accumulator.append_narrative(str(part["text"]))
                if "functionCall" in part:
                    raw_fc_bytes = json.dumps(part["functionCall"]).encode("utf-8")
                    accumulator.append_pinned(raw_fc_bytes)
                    fc = part["functionCall"]
                    call_id = str(fc.get("id") or f"call_{uuid.uuid4().hex[:12]}")
                    tool_calls.append(ToolCallRequest(
                        call_identifier=call_id,
                        tool_name=str(fc.get("name", "")),
                        arguments=dict(fc.get("args") or {}),
                    ))
                    passthrough_parts.append(part)
        return finish_reason, tokens

    def _execute_blocking_http(self, endpoint_url: str, headers: Dict[str, str],
                               body_bytes: bytes) -> ProviderResponse:
        accumulator = BoundedStreamAccumulator(
            pinned_cap_bytes=self.pinned_cap_bytes,
            narrative_cap_bytes=self.narrative_cap_bytes,
            line_cap_bytes=self.line_cap_bytes,
            deadline_seconds=self.stream_deadline_seconds,
        )
        req = urllib.request.Request(endpoint_url, data=body_bytes, headers=headers, method="POST")
        tool_calls: List[ToolCallRequest] = []
        passthrough_parts: List[dict] = []
        finish_reason = "STOP"
        total_tokens = 0

        with urllib.request.urlopen(req, timeout=self.request_timeout_seconds) as response:
            content_type = (response.headers.get("Content-Type") or "").lower()
            if "text/event-stream" in content_type:
                while True:
                    accumulator.check_deadline()
                    raw_line = response.readline(self.line_cap_bytes + 1)
                    if not raw_line:
                        break
                    accumulator.feed_line(raw_line)
                    line_str = raw_line.decode("utf-8", errors="replace").strip()
                    if not line_str or not line_str.startswith("data:"):
                        continue
                    data_str = line_str[5:].strip()
                    if data_str == "[DONE]":
                        break
                    try:
                        frame_obj = json.loads(data_str)
                    except json.JSONDecodeError as exc:
                        raise AgentError(f"invalid SSE JSON frame: {exc}", E_AGENT_PROVIDER_RESPONSE_INVALID) from exc
                    fr, tok = self._parse_frame_into_accumulator(frame_obj, accumulator, tool_calls, passthrough_parts)
                    finish_reason = fr
                    if tok:
                        total_tokens = tok
            else:
                raw_lines: List[bytes] = []
                while True:
                    accumulator.check_deadline()
                    chunk = response.readline(self.line_cap_bytes + 1)
                    if not chunk:
                        break
                    accumulator.feed_line(chunk)
                    raw_lines.append(chunk)
                full_raw = b"".join(raw_lines)
                try:
                    frame_obj = json.loads(full_raw.decode("utf-8"))
                except json.JSONDecodeError as exc:
                    raise AgentError(f"invalid provider JSON response: {exc}", E_AGENT_PROVIDER_RESPONSE_INVALID) from exc
                finish_reason, total_tokens = self._parse_frame_into_accumulator(
                    frame_obj, accumulator, tool_calls, passthrough_parts
                )

        return ProviderResponse(
            narrative_text=accumulator.narrative_text(),
            tool_calls=tuple(tool_calls),
            finish_reason=finish_reason,
            token_count_metric=total_tokens,
            wire_passthrough_parts=tuple(passthrough_parts),
        )

    async def complete(self, request: ProviderRequest) -> ProviderResponse:
        self._check_circuit()
        header_name, secret_value = self.credential_resolver.resolve()
        endpoint_url = self._build_endpoint_url()
        validate_url_no_query_auth(endpoint_url, secret_value)

        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            header_name: secret_value,
        }
        body_bytes = json.dumps(build_gemini_payload(request)).encode("utf-8")

        attempt = 0
        while True:
            try:
                result = await asyncio.to_thread(
                    self._execute_blocking_http, endpoint_url, headers, body_bytes
                )
                self._record_success()
                return result
            except AgentError as agent_err:
                if agent_err.code in (E_AGENT_STREAM_OVERFLOW, E_AGENT_STREAM_DEADLINE,
                                      E_AGENT_QUERY_AUTH_LEAK_PREVENTED, E_AGENT_PROVIDER_RESPONSE_INVALID):
                    raise
                self._record_failure()
                raise
            except urllib.error.HTTPError as http_err:
                status_code = http_err.code
                retry_after_header = http_err.headers.get("Retry-After") if http_err.headers else None
                try:
                    http_err.close()
                except Exception as _exc:
                    LOGGER.debug("suppressed error in %s:%d: %s", __name__, 295, _exc)
                if status_code not in RETRYABLE_HTTP_STATUS_CODES:
                    self._record_failure()
                    raise AgentError(
                        f"provider rejected request with HTTP {status_code}",
                        E_AGENT_PROVIDER_REQUEST_REJECTED,
                    ) from http_err
                if attempt >= self.max_retries:
                    self._record_failure()
                    raise AgentError(
                        f"provider retries exhausted after HTTP {status_code}",
                        E_AGENT_PROVIDER_RETRY_EXHAUSTED,
                    ) from http_err
                delay = self._compute_backoff(attempt, retry_after_header)
                attempt += 1
                LOGGER.warning("provider HTTP %s on attempt %s; retrying in %.2fs", status_code, attempt, delay)
                await asyncio.sleep(delay)
            except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as net_err:
                if attempt >= self.max_retries:
                    self._record_failure()
                    raise AgentError(
                        f"provider retries exhausted after network error: {net_err}",
                        E_AGENT_PROVIDER_RETRY_EXHAUSTED,
                    ) from net_err
                delay = self._compute_backoff(attempt, None)
                attempt += 1
                LOGGER.warning("provider transport error on attempt %s; retrying in %.2fs", attempt, delay)
                await asyncio.sleep(delay)

    def _compute_backoff(self, attempt: int, retry_after_header: Optional[str]) -> float:
        if retry_after_header is not None:
            try:
                parsed_retry = float(retry_after_header.strip())
                if parsed_retry >= 0:
                    return min(parsed_retry, self.max_backoff_seconds)
            except ValueError:
                pass
        base = min(self.initial_backoff_seconds * (2 ** attempt), self.max_backoff_seconds)
        jitter = random.uniform(0.0, base * 0.25)
        return min(base + jitter, self.max_backoff_seconds)
