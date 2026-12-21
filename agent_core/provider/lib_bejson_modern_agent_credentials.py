# Domains: [global, python, data_bejson, libraries_105]
"""
lib_bejson_modern_agent_credentials.py | Credential resolver from secureenv_file.json or environment by key name reference | 10102 | 2026-11-17 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
Never logs or embeds raw secret values.
"""
import json
import logging
import os
from pathlib import Path
from typing import Dict, Optional, Tuple

from agent_core.lib_bejson_modern_agent_errors import E_AGENT_AUTH_MISSING, AgentError
from agent_core.primitives.lib_bejson_modern_agent_core_bootstrap import core_get_field_map, core_load_file
from agent_core.spi.lib_bejson_modern_agent_interfaces import CredentialResolverInterface

LOGGER = logging.getLogger("modern_agent.provider.credentials")
VERSION = 10102
DEFAULT_DEFINITIONS_ENV_VAR = "DEFINITIONS_FILE"
DEFAULT_HEADER_NAME = "x-goog-api-key"
DEFAULT_KEY_REFERENCE = "GEMINI_KEY_1"


def _extract_bejson_key_map(document: dict) -> Dict[str, str]:
    if not isinstance(document, dict):
        return {}
    if "Fields" not in document or "Values" not in document:
        return {
            str(key): "" if val is None else str(val)
            for key, val in document.items()
            if isinstance(key, str) and not isinstance(val, (dict, list))
        }
    field_map = core_get_field_map(document)
    name_col = field_map.get("var_name", field_map.get("setting_name"))
    value_col = field_map.get("var_value", field_map.get("setting_value"))
    if name_col is None or value_col is None:
        return {}
    result: Dict[str, str] = {}
    for row in document.get("Values", []):
        if len(row) > max(name_col, value_col) and row[name_col]:
            result[str(row[name_col])] = "" if row[value_col] is None else str(row[value_col])
    return result


def _candidate_env_roots() -> list[Path]:
    roots: list[Path] = []
    if os.environ.get("BEJSON_ENV_ROOT"):
        roots.append(Path(os.environ["BEJSON_ENV_ROOT"]).expanduser())
    if os.environ.get("BEJSON_STORAGE_ROOT"):
        roots.append(Path(os.environ["BEJSON_STORAGE_ROOT"]).expanduser() / ".env")
    if os.environ.get("EXTERNAL_STORAGE"):
        roots.append(Path(os.environ["EXTERNAL_STORAGE"]).expanduser() / ".env")
    roots.append(Path.home() / "storage" / "shared" / ".env")
    roots.append(Path.home() / ".env")
    return roots


class VaultCredentialResolver(CredentialResolverInterface):
    """Resolves a credential by symbolic key name from secureenv_file.json or injected map."""

    def __init__(self, key_reference: str = DEFAULT_KEY_REFERENCE,
                 header_name: str = DEFAULT_HEADER_NAME,
                 secureenv_path: Optional[Path] = None,
                 definitions_path: Optional[Path] = None,
                 fallback_env: Optional[Dict[str, str]] = None):
        self.key_reference = key_reference
        self.header_name = header_name
        self.secureenv_path = Path(secureenv_path) if secureenv_path else None
        self.definitions_path = Path(definitions_path) if definitions_path else None
        self._fallback_env = dict(fallback_env) if fallback_env is not None else None

    def _locate_definitions_candidates(self) -> list[Path]:
        candidates: list[Path] = []
        if self.definitions_path:
            candidates.append(self.definitions_path)
        env_defs = os.environ.get(DEFAULT_DEFINITIONS_ENV_VAR, "")
        if env_defs:
            candidates.append(Path(env_defs).expanduser())
        for env_root in _candidate_env_roots():
            candidates.append(env_root / "user" / "definitions.json")
            candidates.append(env_root / "definitions.json")
        return candidates

    def _locate_secureenv_path(self) -> Optional[Path]:
        if self.secureenv_path and self.secureenv_path.is_file():
            return self.secureenv_path
        env_secure = os.environ.get("SECUREENV_FILE", "")
        if env_secure and Path(env_secure).expanduser().is_file():
            return Path(env_secure).expanduser()
        for definitions_candidate in self._locate_definitions_candidates():
            if definitions_candidate.is_file():
                try:
                    defs_doc = core_load_file(str(definitions_candidate))
                    defs_map = _extract_bejson_key_map(defs_doc or {})
                    secure_ptr = defs_map.get("SECUREENV_FILE", "")
                    if secure_ptr and Path(secure_ptr).expanduser().is_file():
                        return Path(secure_ptr).expanduser()
                except Exception as exc:
                    LOGGER.warning("skipping unreadable definitions candidate %s: %s", definitions_candidate.name, type(exc).__name__)
                    continue
        for env_root in _candidate_env_roots():
            direct_secure = env_root / "secure" / "secureenv_file.json"
            if direct_secure.is_file():
                return direct_secure
        return None

    def resolve(self) -> Tuple[str, str]:
        """Return (header_name, secret_value) or raise E_AGENT_AUTH_MISSING."""
        if not self.key_reference or not self.header_name:
            raise AgentError("credential key_reference or header_name is empty", E_AGENT_AUTH_MISSING)

        if self._fallback_env is not None and self.key_reference in self._fallback_env:
            secret_value = str(self._fallback_env[self.key_reference]).strip()
            if secret_value:
                return (self.header_name, secret_value)

        vault_path = self._locate_secureenv_path()
        if vault_path and vault_path.is_file():
            try:
                raw_doc = json.loads(vault_path.read_text(encoding="utf-8"))
                secret_map = _extract_bejson_key_map(raw_doc)
                secret_value = secret_map.get(self.key_reference, "").strip()
                if secret_value:
                    return (self.header_name, secret_value)
            except (OSError, json.JSONDecodeError, ValueError) as exc:
                LOGGER.warning("failed to load secureenv store %s: %s", vault_path.name, type(exc).__name__)
                raise AgentError(
                    f"unable to read or parse secureenv store ({type(exc).__name__})",
                    E_AGENT_AUTH_MISSING,
                ) from exc

        env_val = os.environ.get(self.key_reference, "").strip()
        if env_val:
            return (self.header_name, env_val)

        raise AgentError(f"credential reference {self.key_reference!r} not found", E_AGENT_AUTH_MISSING)
