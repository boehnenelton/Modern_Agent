# Domains: [global, python, bejson105, libraries_105]
"""
lib_bejson_modern_agent_ai_core_transport.py | ProviderTransportInterface adapter that calls AI_Core (geminirest, Release 301) as the provider call site; native tools first, strict XML action tags as an opt-in fallback; fail-closed | 10110 | 2026-12-18 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | 9434c603-c8ae-45a5-aedf-23bb2beeeef6
Tool execution never happens in AI_Core: every dispatch passes tool_loop_enabled=False and a startup self-check
proves the chosen path can carry tools. Execution stays in Gatekeeper -> ToolExecutor -> ProcessSupervisor.
"""
import asyncio
import inspect
import json
import logging
import random
import re
import sys
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from agent_core.lib_bejson_modern_agent_errors import (
    E_AGENT_AUTH_MISSING, E_AGENT_PROVIDER_CAPABILITY_MISSING, E_AGENT_PROVIDER_CIRCUIT_OPEN,
    E_AGENT_PROVIDER_REQUEST_REJECTED, E_AGENT_PROVIDER_RESPONSE_INVALID, E_AGENT_PROVIDER_RETRY_EXHAUSTED,
    E_AGENT_STREAM_OVERFLOW, E_AGENT_UNKNOWN_TOOL, AgentError,
)
from agent_core.primitives.lib_bejson_modern_agent_core_bootstrap import PROJECT_ROOT_PATH
from agent_core.provider.lib_bejson_modern_agent_extensions_pipeline import VendoredExtensionsPipeline
from agent_core.provider.lib_bejson_modern_agent_action_tags import (
    ACTION_TAG_SYSTEM_INSTRUCTIONS, DEFAULT_MAX_PAYLOAD_BYTES, DEFAULT_MAX_TAGS_PER_RESPONSE,
    parse_action_tags, render_action_tag, wrap_tool_output,
)
from agent_core.spi.lib_bejson_modern_agent_interfaces import (
    ACTOR_ROLE_MODEL, ACTOR_ROLE_SYSTEM, ACTOR_ROLE_TOOL, ACTOR_ROLE_USER,
    CredentialResolverInterface, ProviderMessage, ProviderRequest, ProviderResponse,
    ProviderTransportInterface, ToolCallRequest,
)

VERSION = 10110
LOGGER = logging.getLogger("modern_agent.provider.ai_core")
AI_CORE_DIRECTORY_PATH = PROJECT_ROOT_PATH / "lib" / "AI_Core"
DEFAULT_AI_CORE_CONFIG_PATH = PROJECT_ROOT_PATH / "data" / "runtime" / "ai_core_config.105a.bejson"
SUPPORTED_AI_CORE_PROVIDERS = frozenset({"geminirest"})  # Interactions keeps state server-side: needs a written reconciliation first
CHANNEL_NATIVE = "native"
CHANNEL_XML = "xml"
ACTIONABLE_FINISH_REASONS = frozenset({"STOP"})
KNOWN_FINISH_REASONS = frozenset({"STOP", "MAX_TOKENS", "SAFETY", "RECITATION", "OTHER", "BLOCKLIST", "PROHIBITED_CONTENT",
                                  "SPII", "MALFORMED_FUNCTION_CALL", "FINISH_REASON_UNSPECIFIED"})
_HTTP_STATUS_RE = re.compile(r"^HTTP (\d{3})")
_TRANSIENT_HTTP_STATUSES = frozenset({408, 500, 502, 503, 504})


def _load_ai_core() -> Dict[str, Any]:
    """Import the vendored AI_Core family lazily so merely importing this module needs no AI_Core."""
    if AI_CORE_DIRECTORY_PATH.is_dir() and str(AI_CORE_DIRECTORY_PATH) not in sys.path:
        sys.path.insert(0, str(AI_CORE_DIRECTORY_PATH))
    try:
        import lib_bejson_AI_Core_errors as errors_module
        import lib_bejson_AI_Core_client_geminirest as rest_module
        import lib_bejson_AI_Core_dispatcher as dispatcher_module
        import lib_bejson_AI_Core_preprocessor as preprocessor_module
        import lib_bejson_AI_Core_tooling_registry as tooling_module
    except ImportError as import_error:
        raise AgentError(f"AI_Core is not importable from {AI_CORE_DIRECTORY_PATH}: {import_error}",
                         E_AGENT_PROVIDER_CAPABILITY_MISSING) from import_error
    return {
        "errors": errors_module,
        "rest": rest_module,
        "dispatcher": dispatcher_module,
        "preprocessor": preprocessor_module,
        "tooling": tooling_module,
    }


class AICoreProviderTransport(ProviderTransportInterface):
    """Maps ProviderRequest -> AI_Core payload -> ProviderResponse. Accepts the same factory kwargs as RestProviderTransport."""

    def __init__(self, credential_resolver: CredentialResolverInterface,
                 base_url: str = "",
                 model_name: str = "Gemini_3_8_Flash",
                 pinned_cap_bytes: int = 262144,
                 narrative_cap_bytes: int = 2097152,
                 line_cap_bytes: int = 1048576,
                 stream_deadline_seconds: float = 300.0,
                 request_timeout_seconds: float = 30.0,
                 max_retries: int = 3,
                 initial_backoff_seconds: float = 0.1,
                 max_backoff_seconds: float = 5.0,
                 circuit_failure_threshold: int = 3,
                 circuit_cooldown_seconds: float = 10.0,
                 ai_core_provider: str = "geminirest",
                 ai_core_use_key_rotation: bool = True,
                 ai_core_vault_path: Optional[Path] = None,
                 ai_core_config_path: Optional[Path] = None,
                 ai_core_max_key_retries: int = 2,
                 ai_core_dispatcher: Any = None,
                 temperature: Optional[float] = None,
                 max_output_tokens: Optional[int] = None,
                 tool_channel: str = CHANNEL_NATIVE,
                 action_tags_enabled: bool = False,
                 action_tags_max_per_response: int = DEFAULT_MAX_TAGS_PER_RESPONSE,
                 action_tags_max_payload_bytes: int = DEFAULT_MAX_PAYLOAD_BYTES,
                 context_bubble_enabled: bool = False,
                 context_bubble_context_dir: Optional[Path] = None,
                 context_bubble_config_dir: Optional[Path] = None,
                 context_bubble_profiles_dir: Optional[Path] = None,
                 context_bubble_rebuild_interval: int = 5,
                 **ignored_rest_only_options: Any):
        self._ai_core = _load_ai_core()
        self.credential_resolver = credential_resolver
        self.model_name = model_name
        self.provider_name = str(ai_core_provider).lower().strip()
        self.use_key_rotation = bool(ai_core_use_key_rotation)
        self.vault_path = Path(ai_core_vault_path) if ai_core_vault_path else None
        self.max_key_retries = int(ai_core_max_key_retries)
        self.temperature = temperature
        self.max_output_tokens = max_output_tokens
        self.tool_channel = str(tool_channel).lower().strip()
        self.action_tags_enabled = bool(action_tags_enabled)
        self.max_tags = int(action_tags_max_per_response)
        self.max_payload_bytes = int(action_tags_max_payload_bytes)
        self.pinned_cap_bytes = int(pinned_cap_bytes)
        self.narrative_cap_bytes = int(narrative_cap_bytes)
        self.extensions_pipeline = VendoredExtensionsPipeline(enabled=bool(getattr(self, "_plugins_enabled", True)))
        self.max_retries = int(max_retries)
        self.initial_backoff_seconds = float(initial_backoff_seconds)
        self.max_backoff_seconds = float(max_backoff_seconds)
        self.circuit_failure_threshold = int(circuit_failure_threshold)
        self.circuit_cooldown_seconds = float(circuit_cooldown_seconds)
        self.context_bubble_enabled = bool(context_bubble_enabled)
        self.context_bubble_context_dir = (
            Path(context_bubble_context_dir) if context_bubble_context_dir else PROJECT_ROOT_PATH / "data" / "context"
        )
        self.context_bubble_config_dir = (
            Path(context_bubble_config_dir) if context_bubble_config_dir else PROJECT_ROOT_PATH / "config"
        )
        self.context_bubble_profiles_dir = (
            Path(context_bubble_profiles_dir) if context_bubble_profiles_dir else PROJECT_ROOT_PATH / "data" / "profiles"
        )
        self.context_bubble_rebuild_interval = int(context_bubble_rebuild_interval)
        self._consecutive_failures = 0
        self._circuit_opened_until = 0.0
        if ignored_rest_only_options:
            LOGGER.debug("ignoring options owned by AI_Core or the REST transport: %s", sorted(ignored_rest_only_options))
        if self.context_bubble_enabled:
            from agent_core.provider.lib_bejson_modern_agent_context_bubble import setup_modern_agent_context_bubble
            setup_modern_agent_context_bubble(
                context_dir=self.context_bubble_context_dir,
                config_dir=self.context_bubble_config_dir,
                profiles_dir=self.context_bubble_profiles_dir,
                rebuild_interval=self.context_bubble_rebuild_interval,
            )
        self.dispatcher = ai_core_dispatcher if ai_core_dispatcher is not None else self._build_default_dispatcher(
            Path(ai_core_config_path) if ai_core_config_path else DEFAULT_AI_CORE_CONFIG_PATH)
        self.verify_ready()

    # ---- construction and startup self-check ---------------------------------------------------------------
    def _build_default_dispatcher(self, config_path: Path) -> Any:
        config_path.parent.mkdir(parents=True, exist_ok=True)
        tooling_module, rest_module, dispatcher_module, preprocessor_module = (
            self._ai_core[key] for key in ("tooling", "rest", "dispatcher", "preprocessor")
        )
        registry = tooling_module.ToolingRegistry(
            config_manager_instance=tooling_module.AIGlobalConfigManager(config_target_file_path=config_path))
        preprocessor = preprocessor_module.AIPreprocessor(
            bubble_enabled=self.context_bubble_enabled,
            bubble_context_dir=self.context_bubble_context_dir if self.context_bubble_enabled else None,
            bubble_config_dir=self.context_bubble_config_dir if self.context_bubble_enabled else None,
            bubble_rebuild_interval=self.context_bubble_rebuild_interval if self.context_bubble_enabled else None,
        )
        dispatcher = dispatcher_module.AIDispatcher(
            tooling_registry=registry,
            preprocessor=preprocessor,
            auto_register_defaults=False,
        )
        dispatcher.register_provider(rest_module.GeminiRestClient())
        return dispatcher

    def verify_ready(self) -> None:
        """Fail closed at startup if AI_Core cannot carry tools on this path or could execute them itself."""
        if self.tool_channel not in (CHANNEL_NATIVE, CHANNEL_XML):
            raise AgentError(f"unknown tool channel {self.tool_channel!r}", E_AGENT_PROVIDER_CAPABILITY_MISSING)
        if self.tool_channel == CHANNEL_XML and not self.action_tags_enabled:
            raise AgentError("XML tool channel requires provider_action_tags_enabled=true (default off)", E_AGENT_PROVIDER_CAPABILITY_MISSING)
        if self.provider_name not in getattr(self, 'ALLOWED_PROVIDERS', SUPPORTED_AI_CORE_PROVIDERS):
            raise AgentError(f"AI_Core provider {self.provider_name!r} is not supported (server-side state or no native tools)",
                             E_AGENT_PROVIDER_CAPABILITY_MISSING)
        if self.provider_name not in self.dispatcher.list_providers():
            raise AgentError(f"AI_Core provider {self.provider_name!r} is not registered", E_AGENT_PROVIDER_CAPABILITY_MISSING)
        if "tool_loop_enabled" not in inspect.signature(self.dispatcher.dispatch).parameters:
            raise AgentError("AI_Core dispatcher lacks tool_loop_enabled; it could execute tools itself (needs Release 301)",
                             E_AGENT_PROVIDER_CAPABILITY_MISSING)
        if self.tool_channel == CHANNEL_NATIVE:
            self._probe_native_tool_support()
        try:
            active_tooling = self.dispatcher.tooling_registry.get_active_system()
        except AttributeError:
            active_tooling = None
        if active_tooling is not None:
            LOGGER.warning("AI_Core has an active tooling system; it is bypassed by tool_loop_enabled=False")

    def _probe_native_tool_support(self) -> None:
        translator = self.dispatcher.translator
        probe_declaration = {"name": "probe", "description": "probe", "parameters": {"type": "object", "properties": {}}}
        try:
            outbound = translator.to_provider_payload(self.provider_name, {"prompt": "probe", "tool_declarations": [probe_declaration]})
            inbound = translator.from_provider_response(self.provider_name, {"candidates": [{"content": {"parts": [
                {"functionCall": {"name": "probe", "args": {}}}]}}]}, "probe")
        except Exception as probe_error:  # noqa: BLE001 - any failure means the path cannot be trusted with tools
            raise AgentError(f"AI_Core translator tool probe failed: {type(probe_error).__name__}",
                             E_AGENT_PROVIDER_CAPABILITY_MISSING) from probe_error
        if not outbound.get("tools") or not inbound.get("tool_calls") or "wire_parts" not in inbound:
            raise AgentError(f"AI_Core path {self.provider_name!r} does not send tools / return tool calls", E_AGENT_PROVIDER_CAPABILITY_MISSING)

    # ---- request mapping ---------------------------------------------------------------------------------------
    def build_ai_core_payload(self, request: ProviderRequest) -> Dict[str, Any]:
        system_parts: List[str] = [request.system_instruction_text] if request.system_instruction_text else []
        messages: List[Dict[str, Any]] = []
        for message in request.messages:
            if not isinstance(message, ProviderMessage):
                raise AgentError("ProviderRequest.messages must contain ProviderMessage entries", E_AGENT_PROVIDER_REQUEST_REJECTED)
            if message.actor_role_enum == ACTOR_ROLE_SYSTEM:
                system_parts.append(message.content_text)  # folded in, never dropped
            elif message.actor_role_enum == ACTOR_ROLE_USER:
                messages.append({"role": "user", "content": message.content_text})
            elif message.actor_role_enum == ACTOR_ROLE_MODEL:
                messages.append(self._model_message(message))
            elif message.actor_role_enum == ACTOR_ROLE_TOOL:
                messages.append(self._tool_message(message))
            else:
                raise AgentError(f"unknown actor role {message.actor_role_enum!r}", E_AGENT_PROVIDER_REQUEST_REJECTED)
        if not messages:
            raise AgentError("provider request has no messages", E_AGENT_PROVIDER_REQUEST_REJECTED)
        if self.tool_channel == CHANNEL_XML and request.tool_declarations:
            system_parts.append(ACTION_TAG_SYSTEM_INSTRUCTIONS)
        payload: Dict[str, Any] = {"messages": messages}
        if system_parts:
            payload["system_instruction"] = "\n\n".join(part for part in system_parts if part)
        if self.tool_channel == CHANNEL_NATIVE and request.tool_declarations:
            payload["tool_declarations"] = [
                {"name": declaration.tool_name, "description": declaration.description_text,
                 "parameters": dict(declaration.parameters_schema)} for declaration in request.tool_declarations]
        if self.temperature is not None:
            payload["temperature"] = float(self.temperature)
        if self.max_output_tokens is not None:
            payload["max_tokens"] = int(self.max_output_tokens)
        return payload

    def _model_message(self, message: ProviderMessage) -> Dict[str, Any]:
        if self.tool_channel == CHANNEL_XML:
            rendered_calls = [render_action_tag(call.tool_name, call.arguments) for call in message.tool_calls]
            return {"role": "assistant", "content": "\n".join(part for part in [message.content_text, *rendered_calls] if part)}
        entry: Dict[str, Any] = {"role": "assistant", "content": message.content_text}
        if message.wire_passthrough_parts:
            entry["wire_parts"] = [dict(part) for part in message.wire_passthrough_parts]
        elif message.tool_calls:
            entry["tool_calls"] = [{"name": call.tool_name, "arguments": dict(call.arguments)} for call in message.tool_calls]
        return entry

    def _tool_message(self, message: ProviderMessage) -> Dict[str, Any]:
        if self.tool_channel == CHANNEL_XML:
            return {"role": "user", "content": wrap_tool_output(
                message.tool_result_tool_name or "tool", message.tool_result_call_identifier, message.content_text)}
        return {"role": "tool", "name": message.tool_result_tool_name or "tool",
                "call_id": message.tool_result_call_identifier, "content": message.content_text}

    # ---- response mapping --------------------------------------------------------------------------------------
    def map_envelope(self, envelope: Any, request: ProviderRequest) -> ProviderResponse:
        if not isinstance(envelope, dict):
            raise AgentError("AI_Core returned a non-object envelope", E_AGENT_PROVIDER_RESPONSE_INVALID)
        narrative_text = str(envelope.get("text", "") or "")
        if narrative_text and getattr(self, "extensions_pipeline", None) is not None:
            narrative_text = self.extensions_pipeline.run_post(narrative_text)
        raw_calls = envelope.get("tool_calls") or []
        finish_reason = str(envelope.get("finish_reason", "STOP") or "STOP").upper()
        if finish_reason not in KNOWN_FINISH_REASONS:
            LOGGER.warning("unrecognised finish_reason %r passed through", finish_reason)
        if len(narrative_text.encode("utf-8")) > self.narrative_cap_bytes:
            raise AgentError("narrative exceeds cap", E_AGENT_STREAM_OVERFLOW)
        declared_names = {declaration.tool_name for declaration in request.tool_declarations}
        tool_calls: List[ToolCallRequest] = []
        wire_parts: Tuple[Any, ...] = ()

        if self.tool_channel == CHANNEL_XML:
            if raw_calls:
                raise AgentError("unexpected native tool calls on the XML channel", E_AGENT_PROVIDER_RESPONSE_INVALID)
            parsed = parse_action_tags(narrative_text, self.max_tags, self.max_payload_bytes,
                                       response_was_truncated=finish_reason not in ACTIONABLE_FINISH_REASONS)
            narrative_text = parsed.narrative_text
            for action in parsed.actions:
                tool_calls.append(ToolCallRequest(self._new_call_identifier(), action.tool_name, dict(action.arguments)))
        else:
            if not isinstance(raw_calls, list):
                raise AgentError("tool_calls must be a list", E_AGENT_PROVIDER_RESPONSE_INVALID)
            for raw_call in raw_calls:
                tool_calls.append(ToolCallRequest(
                    self._new_call_identifier(), str(raw_call.get("name", "")) if isinstance(raw_call, dict) else "",
                    dict(raw_call.get("arguments") or {}) if isinstance(raw_call, dict) else {}))
            wire_parts = tuple(envelope.get("wire_parts") or ())
            if len(json.dumps(list(wire_parts)).encode("utf-8")) > self.pinned_cap_bytes:
                raise AgentError("pinned passthrough parts exceed cap", E_AGENT_STREAM_OVERFLOW)
        for call in tool_calls:
            if call.tool_name not in declared_names:
                raise AgentError(f"model requested unknown tool {call.tool_name!r}", E_AGENT_UNKNOWN_TOOL)
        if tool_calls and finish_reason not in ACTIONABLE_FINISH_REASONS:
            raise AgentError(f"refusing to act on a turn that ended with {finish_reason}", E_AGENT_PROVIDER_RESPONSE_INVALID)
        if not narrative_text and not tool_calls:
            raise AgentError("provider returned an empty turn", E_AGENT_PROVIDER_RESPONSE_INVALID)
        usage = envelope.get("usage") if isinstance(envelope.get("usage"), dict) else {}
        token_count = int(usage.get("totalTokenCount") or (int(usage.get("promptTokenCount") or 0) + int(usage.get("candidatesTokenCount") or 0)))
        return ProviderResponse(narrative_text=narrative_text, tool_calls=tuple(tool_calls), finish_reason=finish_reason,
                                token_count_metric=token_count, wire_passthrough_parts=wire_parts)

    @staticmethod
    def _new_call_identifier() -> str:
        return f"call_{uuid.uuid4().hex[:16]}"  # unique across turns, iterations and sessions

    # ---- error mapping, retry, breaker --------------------------------------------------------------------------
    def _classify(self, ai_exception: Exception) -> Tuple[AgentError, bool]:
        errors = self._ai_core["errors"]
        code = getattr(ai_exception, "code", None)
        label = f"AI_Core code {code}"
        if code in (errors.ERR_AI_KEY_MISSING, errors.ERR_AI_HTTP_AUTH_FAILED, errors.ERR_AI_KEY_EXHAUSTED, errors.ERR_AI_KEY_INJECTION_FAILED):
            return AgentError(f"provider credentials unavailable or rejected ({label})", E_AGENT_AUTH_MISSING), False
        if code in (errors.ERR_AI_HTTP_RATE_LIMITED, errors.ERR_AI_HTTP_TIMEOUT, errors.ERR_AI_HTTP_NETWORK_ERROR):
            return AgentError(f"transient provider failure ({label})", E_AGENT_PROVIDER_RETRY_EXHAUSTED), True
        if code == errors.ERR_AI_PROVIDER_ERROR:
            status_match = _HTTP_STATUS_RE.match(str(getattr(ai_exception, "detail", "") or ""))
            status = int(status_match.group(1)) if status_match else 0
            if status in _TRANSIENT_HTTP_STATUSES:
                return AgentError(f"transient provider failure HTTP {status} ({label})", E_AGENT_PROVIDER_RETRY_EXHAUSTED), True
            return AgentError(f"provider rejected request HTTP {status or '?'} ({label})", E_AGENT_PROVIDER_REQUEST_REJECTED), False
        return AgentError(f"AI_Core could not produce a valid response ({label})", E_AGENT_PROVIDER_RESPONSE_INVALID), False

    def _check_circuit(self) -> None:
        if self._circuit_opened_until > time.monotonic():
            raise AgentError("provider circuit breaker is open", E_AGENT_PROVIDER_CIRCUIT_OPEN)

    def _record_failure(self) -> None:
        self._consecutive_failures += 1
        if self._consecutive_failures >= self.circuit_failure_threshold:
            self._circuit_opened_until = time.monotonic() + self.circuit_cooldown_seconds

    def _record_success(self) -> None:
        self._consecutive_failures, self._circuit_opened_until = 0, 0.0

    def _backoff(self, attempt: int) -> float:
        base = min(self.initial_backoff_seconds * (2 ** attempt), self.max_backoff_seconds)
        return min(base + random.uniform(0.0, base * 0.25), self.max_backoff_seconds)

    # ---- interface ---------------------------------------------------------------------------------------------
    async def complete(self, request: ProviderRequest) -> ProviderResponse:
        self._check_circuit()
        payload = self.build_ai_core_payload(request)
        explicit_keys: Optional[List[str]] = None
        if not self.use_key_rotation:
            _header_name, secret_value = self.credential_resolver.resolve()
            explicit_keys = [secret_value]
        attempt = 0
        while True:
            try:
                envelope = await self.dispatcher.dispatch_async(
                    payload, provider=self.provider_name, model=self.model_name, vault_path=self.vault_path,
                    explicit_keys=explicit_keys, max_key_retries=self.max_key_retries, tool_loop_enabled=False)
            except AgentError:
                raise
            except Exception as dispatch_error:  # noqa: BLE001 - every failure is mapped to a typed agent error
                agent_error, transient = self._classify(dispatch_error)
                if transient and attempt < self.max_retries:
                    delay = self._backoff(attempt)
                    attempt += 1
                    LOGGER.warning("%s; retrying in %.2fs (attempt %s)", agent_error, delay, attempt)
                    await asyncio.sleep(delay)
                    continue
                self._record_failure()
                raise agent_error from dispatch_error
            try:
                response = self.map_envelope(envelope, request)
            except AgentError:
                self._record_failure()
                raise
            self._record_success()
            return response
