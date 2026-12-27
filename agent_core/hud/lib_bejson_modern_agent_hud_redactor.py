# Domains: [global, python, bejson105, libraries_105]
"""
lib_bejson_modern_agent_hud_redactor.py | Secret redactor for HUD telemetry, logs, confirmations, and config views | 10109 | 2026-12-02 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
"""
from __future__ import annotations
import logging
_AST_AUDIT_LOG = logging.getLogger(__name__)

import re
from typing import Any, Iterable, Mapping, Set

VERSION = 10109

SECRET_MARKERS = ("key", "token", "secret", "password", "credential", "authorization")
REDACTED_PLACEHOLDER = "[REDACTED]"

_SAFE_NON_SECRET_KEYS = frozenset({
    "confirm_nonce", "token_nonce", "key_reference", "credential_reference",
    "secret_reference", "api_key_env", "token_env",
})

_PATTERNS = (
    re.compile(r"AIza[0-9A-Za-z\-_]{35}"),
    re.compile(r"sk-[A-Za-z0-9\-_]{20,}"),
    re.compile(r"ghp_[A-Za-z0-9]{30,}"),
    re.compile(r"github_pat_[A-Za-z0-9_]{30,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"(?i)(x-goog-api-key\s*[:=]\s*)([^\s,;\"']+)"),
    re.compile(r"(?i)(Authorization\s*:\s*Bearer\s+)([^\s,;\"']+)"),
    re.compile(r"(?i)(Bearer\s+)([A-Za-z0-9\-._~+/]+=*)"),
)


class HudRedactor:
    """Redacts API keys, bearer tokens, registered secrets, and sensitive dict keys."""

    def __init__(self, known_secrets: Iterable[str] = ()):
        self._secrets: Set[str] = set()
        for item in known_secrets:
            self.register_secret(item)

    def register_secret(self, secret: str) -> None:
        if isinstance(secret, str) and len(secret) >= 6:
            self._secrets.add(secret)

    def register_from_credential_resolver(self, resolver: Any) -> None:
        if resolver is None:
            return
        try:
            _hdr, value = resolver.resolve()
            if isinstance(value, str) and value:
                self.register_secret(value)
        except Exception as _exc:
            _AST_AUDIT_LOG.debug("suppressed error in %s:%d: %s", __name__, 43, _exc)

    def redact_text(self, text: str) -> str:
        if not isinstance(text, str) or not text:
            return "" if text is None else str(text)
        out = text
        for secret in self._secrets:
            if secret in out:
                out = out.replace(secret, REDACTED_PLACEHOLDER)
        for pat in _PATTERNS[:5]:
            out = pat.sub(REDACTED_PLACEHOLDER, out)
        for pat in _PATTERNS[5:]:
            out = pat.sub(r"\1" + REDACTED_PLACEHOLDER, out)
        return out

    def redact_value(self, value: Any, *, key_hint: str = "") -> Any:
        lower_key = key_hint.lower()
        if lower_key and any(m in lower_key for m in SECRET_MARKERS) and lower_key not in _SAFE_NON_SECRET_KEYS:
            return REDACTED_PLACEHOLDER
        if isinstance(value, str):
            return self.redact_text(value)
        if isinstance(value, Mapping):
            return {
                str(k): self.redact_value(v, key_hint=str(k))
                for k, v in value.items()
            }
        if isinstance(value, list):
            return [self.redact_value(v) for v in value]
        if isinstance(value, tuple):
            return tuple(self.redact_value(v) for v in value)
        return value
