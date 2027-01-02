# Domains: [global, python, bejson105, libraries_105]
"""
lib_bejson_modern_agent_engine_provider_aicore_interactions.py | Canonical Tier 4 AI_Core Gemini Interactions transport engine with session-store chain persistence | 10109 | 2026-11-30 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
"""
from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path

from agent_core.primitives.lib_bejson_modern_agent_atomic_writer import atomic_replace_file_content
from typing import Any, Dict, List, Optional

from agent_core.provider.lib_bejson_modern_agent_ai_core_transport import AICoreProviderTransport
from agent_core.lib_bejson_modern_agent_errors import AgentError
from agent_core.spi.lib_bejson_modern_agent_interfaces import (
    EngineLifecycleMixin,
    ProviderRequest,
    ProviderResponse,
)

VERSION = 10109
LOGGER = logging.getLogger(__name__)


class AiCoreInteractionsTransportEngine(EngineLifecycleMixin, AICoreProviderTransport):
    """AI_Core /v1beta/interactions transport with Modern_Agent session-store chain persistence (tool_loop_enabled=False)."""

    ALLOWED_PROVIDERS = frozenset({"geminirest", "geminiinteractions"})

    def __init__(
        self,
        *args: Any,
        session_store_dir: Optional[Path | str] = None,
        ai_core_provider: str = "geminiinteractions",
        **kwargs: Any,
    ) -> None:
        super().__init__(*args, ai_core_provider=ai_core_provider, **kwargs)
        self.session_store_dir = Path(session_store_dir) if session_store_dir else (
            Path(__file__).resolve().parent.parent.parent.parent / "data/sessions"
        )

    def _build_default_dispatcher(self, config_path: Path) -> Any:
        dispatcher = super()._build_default_dispatcher(config_path)
        if 'geminiinteractions' not in dispatcher.list_providers():
            import lib_bejson_AI_Core_client_geminiinteractions as int_mod
            dispatcher.register_provider(int_mod.GeminiInteractionsClient())
        return dispatcher

    def _probe_native_tool_support(self) -> None:
        if self.provider_name == 'geminiinteractions':
            return
        super()._probe_native_tool_support()

    def _chain_state_path(self, session_key: str) -> Path:
        safe = "".join(ch for ch in (session_key or "default") if ch.isalnum() or ch in ("-", "_")) or "default"
        target_dir = self.session_store_dir / safe
        target_dir.mkdir(parents=True, exist_ok=True)
        return target_dir / "interactions_chain_state.json"

    def load_chain_state(self, session_key: str) -> Dict[str, Any]:
        state_path = self._chain_state_path(session_key)
        if not state_path.is_file():
            return {"previous_interaction_id": None, "effective_model": self.model_name, "turn_count": 0}
        try:
            data = json.loads(state_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
            LOGGER.warning("interactions chain state %s is not a JSON object; resetting", state_path.name)
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            LOGGER.warning("failed to read interactions chain state %s: %s", state_path.name, type(exc).__name__)
        return {"previous_interaction_id": None, "effective_model": self.model_name, "turn_count": 0}

    def save_chain_state(self, session_key: str, state: Dict[str, Any]) -> None:
        state_path = self._chain_state_path(session_key)
        atomic_replace_file_content(state_path, (json.dumps(state, indent=2, sort_keys=True) + "\n").encode("utf-8"))

    def clear_chain_state(self, session_key: str) -> None:
        self.save_chain_state(session_key, {"previous_interaction_id": None, "effective_model": self.model_name, "turn_count": 0})

    async def complete(self, request: ProviderRequest) -> ProviderResponse:
        self._check_circuit()
        session_key = str(getattr(request, "session_uuid", "") or "default")
        bubble_rebuilt = bool(getattr(request, "bubble_rebuilt", False))
        state = self.load_chain_state(session_key)
        prev_id = state.get("previous_interaction_id")
        if bubble_rebuilt or state.get("effective_model") != self.model_name:
            prev_id = None

        if prev_id and request.messages:
            inc_req = ProviderRequest(
                session_uuid=request.session_uuid,
                messages=(request.messages[-1],),
                tool_declarations=request.tool_declarations,
                system_instruction_text=request.system_instruction_text,
                bubble_rebuilt=False,
            )
            payload = self.build_ai_core_payload(inc_req)
            payload["previous_interaction_id"] = prev_id
        else:
            payload = self.build_ai_core_payload(request)
            payload.pop("previous_interaction_id", None)

        explicit_keys: Optional[List[str]] = None
        if not self.use_key_rotation:
            _header_name, secret_value = self.credential_resolver.resolve()
            explicit_keys = [secret_value]

        attempt = 0
        while True:
            try:
                envelope = await self.dispatcher.dispatch_async(
                    payload,
                    provider=self.provider_name,
                    model=self.model_name,
                    vault_path=self.vault_path,
                    explicit_keys=explicit_keys,
                    max_key_retries=self.max_key_retries,
                    tool_loop_enabled=False,
                )
            except AgentError:
                raise
            except Exception as dispatch_error:  # noqa: BLE001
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
            new_id = envelope.get("interaction_id") if isinstance(envelope, dict) else None
            eff_model = (envelope.get("effective_model") if isinstance(envelope, dict) else None) or self.model_name
            self.save_chain_state(
                session_key,
                {
                    "previous_interaction_id": new_id or prev_id,
                    "effective_model": eff_model,
                    "turn_count": int(state.get("turn_count", 0)) + 1,
                },
            )
            return response
