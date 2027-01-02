# Domains: [global, python, bejson105, libraries_105]
"""
lib_bejson_modern_agent_capability_tokens.py | HMAC-SHA256 capability tokens with attenuation, FIFO revocation ring, and non-delegable surface checks | 10110 | 2026-12-29 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
"""
import base64
import hashlib
import hmac
import json
import secrets
import time
from collections import OrderedDict
from typing import Any, Mapping, Optional, Sequence

from agent_core.lib_bejson_modern_agent_errors import (
    E_AGENT_CAPABILITY_TOKEN_INVALID, E_AGENT_DELEGATION_ESCALATION, AgentError,
)
from agent_core.spi.lib_bejson_modern_agent_interfaces import (
    CapabilityTokenInterface, RISK_LEVEL_ORDER, SURFACE_DELEGATED_WORKER,
)

VERSION = 10110
NON_DELEGABLE_SURFACES = frozenset({SURFACE_DELEGATED_WORKER})


def _risk_rank(risk_level_enum: str) -> int:
    try:
        return RISK_LEVEL_ORDER.index(risk_level_enum)
    except ValueError as exc:
        raise AgentError(f"unknown risk level: {risk_level_enum!r}", E_AGENT_CAPABILITY_TOKEN_INVALID) from exc


class HmacCapabilityTokenManager(CapabilityTokenInterface):
    """Mints and verifies HMAC-SHA256 capability tokens; enforces strict attenuation and FIFO revocation (SEC-08)."""

    def __init__(self, signing_secret: Optional[bytes] = None, max_revoked_nonces: int = 65536):
        if signing_secret is None:
            signing_secret = secrets.token_bytes(32)
        elif isinstance(signing_secret, str):
            signing_secret = signing_secret.encode("utf-8")
        self._signing_secret = bytes(signing_secret)
        self._revoked_nonces: "OrderedDict[str, float]" = OrderedDict()
        self._max_revoked_nonces = max(1, int(max_revoked_nonces))

    def _sign(self, payload_b64: bytes) -> str:
        return hmac.new(self._signing_secret, payload_b64, hashlib.sha256).hexdigest()

    def mint(self, session_uuid: str, allowed_tools: Sequence[str], allowed_surfaces: Sequence[str],
             maximum_risk_level: str, lifetime_seconds: int = 300, parent_token: str = "") -> str:
        _risk_rank(maximum_risk_level)
        requested_tools = sorted(set(str(t) for t in allowed_tools))
        requested_surfaces = sorted(set(str(s) for s in allowed_surfaces))

        for surface in requested_surfaces:
            if surface in NON_DELEGABLE_SURFACES:
                raise AgentError(
                    f"surface {surface!r} is non-delegable",
                    E_AGENT_DELEGATION_ESCALATION,
                )

        now_epoch = time.time()
        expires_at = now_epoch + max(1, int(lifetime_seconds))

        if parent_token:
            parent_claims = self.verify(parent_token)
            if parent_claims.get("session_uuid") != session_uuid:
                raise AgentError("child token session_uuid mismatch", E_AGENT_DELEGATION_ESCALATION)
            parent_tools = set(parent_claims.get("allowed_tools", []))
            if not set(requested_tools).issubset(parent_tools):
                raise AgentError("child token widens allowed_tools beyond parent", E_AGENT_DELEGATION_ESCALATION)
            parent_surfaces = set(parent_claims.get("allowed_surfaces", []))
            if not set(requested_surfaces).issubset(parent_surfaces):
                raise AgentError("child token widens allowed_surfaces beyond parent", E_AGENT_DELEGATION_ESCALATION)
            if _risk_rank(maximum_risk_level) > _risk_rank(str(parent_claims.get("maximum_risk_level"))):
                raise AgentError("child token escalates maximum_risk_level beyond parent", E_AGENT_DELEGATION_ESCALATION)
            expires_at = min(expires_at, float(parent_claims.get("expires_at", expires_at)))

        claims = {
            "token_nonce": secrets.token_hex(8),
            "session_uuid": session_uuid,
            "allowed_tools": requested_tools,
            "allowed_surfaces": requested_surfaces,
            "maximum_risk_level": maximum_risk_level,
            "issued_at": now_epoch,
            "expires_at": expires_at,
        }
        raw_json = json.dumps(claims, sort_keys=True, separators=(",", ":")).encode("utf-8")
        payload_b64 = base64.urlsafe_b64encode(raw_json)
        signature = self._sign(payload_b64)
        return f"{payload_b64.decode('ascii')}.{signature}"

    def revoke_nonce(self, token_nonce: str) -> None:
        """Revoke a capability token nonce using FIFO eviction (never clear all)."""
        nonce = str(token_nonce or "").strip()
        if not nonce:
            return
        if nonce in self._revoked_nonces:
            self._revoked_nonces.move_to_end(nonce)
            self._revoked_nonces[nonce] = time.time()
            return
        while len(self._revoked_nonces) >= self._max_revoked_nonces:
            self._revoked_nonces.popitem(last=False)
        self._revoked_nonces[nonce] = time.time()

    def verify(self, token_text: str) -> Mapping[str, Any]:
        if not isinstance(token_text, str) or not token_text or "." not in token_text:
            raise AgentError("malformed capability token", E_AGENT_CAPABILITY_TOKEN_INVALID)
        payload_part, _, signature_part = token_text.partition(".")
        try:
            payload_bytes = payload_part.encode("ascii")
        except UnicodeEncodeError as exc:
            raise AgentError("non-ASCII capability token payload", E_AGENT_CAPABILITY_TOKEN_INVALID) from exc
        expected_sig = self._sign(payload_bytes)
        if not hmac.compare_digest(expected_sig, signature_part):
            raise AgentError("capability token HMAC signature mismatch", E_AGENT_CAPABILITY_TOKEN_INVALID)
        try:
            raw_json = base64.urlsafe_b64decode(payload_bytes)
            claims = json.loads(raw_json.decode("utf-8"))
        except Exception as exc:
            raise AgentError(f"invalid capability token payload: {exc}", E_AGENT_CAPABILITY_TOKEN_INVALID) from exc
        if not isinstance(claims, dict):
            raise AgentError("capability token claims must be a JSON object", E_AGENT_CAPABILITY_TOKEN_INVALID)
        nonce = str(claims.get("token_nonce", "")).strip()
        if nonce and nonce in self._revoked_nonces:
            raise AgentError("capability token has been revoked", E_AGENT_CAPABILITY_TOKEN_INVALID)
        now_epoch = time.time()
        try:
            issued_at = float(claims.get("issued_at", 0))
            expires_at = float(claims.get("expires_at", 0))
        except (TypeError, ValueError) as exc:
            raise AgentError("capability token timestamps are invalid", E_AGENT_CAPABILITY_TOKEN_INVALID) from exc
        if issued_at > now_epoch + 60.0:
            raise AgentError("capability token issued_at is in the future", E_AGENT_CAPABILITY_TOKEN_INVALID)
        if now_epoch > expires_at:
            raise AgentError("capability token has expired", E_AGENT_CAPABILITY_TOKEN_INVALID)
        return claims
