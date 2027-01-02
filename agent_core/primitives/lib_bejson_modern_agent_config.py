# Domains: [global, python, bejson105, libraries_105]
"""
lib_bejson_modern_agent_config.py | Strict BEJSON 105a modular config loader: typed primitive setting rows, subsystem/component enable booleans, implementation paths | 10110 | 2026-12-18 | Elton Boehnen - boehnenelton2024@gmail.com - boehnenelton2024.pages.dev - github.com/boehnenelton | 61e928c6-9d2e-49e5-a423-7e5b4d557e8f
Setting names: subsystem.<subsystem>.enabled | component.<subsystem>.<component>.enabled | component.<subsystem>.<component>.implementation
"""
import json
from pathlib import Path
from typing import Any, Dict, Mapping, Optional

from agent_core.lib_bejson_modern_agent_constants import (
    get_gate_descriptor,
)
from agent_core.lib_bejson_modern_agent_errors import (
    E_AGENT_HUD_CAPABILITY_UNSUPPORTED, EXIT_SCHEMA_VALIDATION_FAILURE, AgentError,
)
from agent_core.primitives.lib_bejson_modern_agent_core_bootstrap import (
    PROJECT_ROOT_PATH, core_get_field_map, core_load_file,
)

VERSION = 10110
DEFAULT_CONFIG_PATH = PROJECT_ROOT_PATH / "config" / "config.json"
ALLOW_PREFIXES_SETTING = "component_import_allow_prefixes"

ENGINE_SETTING_KEY_MAP: Dict[str, str] = {
    "engine.storage.shard_hashchain.row_cap": "shard_row_cap",
    "engine.session.manager_sharded.payload_inline_cap": "payload_inline_cap",
    "engine.session.fsm_strict.max_tool_iterations": "max_tool_iterations_per_turn",
    "engine.process.supervisor_posix.grace_period_seconds": "process_grace_period_seconds",
    "engine.process.supervisor_posix.group_empty_deadline_seconds": "process_group_empty_deadline_seconds",
    "engine.process.supervisor_posix.escapee_sweep_enabled": "process_escapee_sweep_enabled",
    "engine.process.supervisor_posix.subreaper_enabled": "process_subreaper_enabled",
    "engine.process.probe_fd3.byte_cap": "probe_byte_cap",
    "engine.provider.cred_vault.key_reference": "provider_credential_key_reference",
    "engine.provider.cred_vault.auth_header_name": "provider_auth_header_name",
    "engine.provider.stdlib_rest.base_url": "provider_base_url",
    "engine.provider.shared.model_name": "provider_model_name",
    "engine.provider.aicore_rest.ai_core_provider": "provider_ai_core_provider",
    "engine.provider.aicore_rest.use_key_rotation": "provider_ai_core_use_key_rotation",
    "engine.provider.aicore_rest.max_key_retries": "provider_ai_core_max_key_retries",
    "engine.provider.aicore_rest.tool_channel": "provider_tool_channel",
    "engine.provider.aicore_rest.action_tags_enabled": "provider_action_tags_enabled",
    "engine.provider.aicore_rest.action_tags_max_per_response": "provider_action_tags_max_per_response",
    "engine.provider.aicore_rest.action_tags_max_payload_bytes": "provider_action_tags_max_payload_bytes",
    "engine.provider.context_bubble.rebuild_interval": "provider_context_bubble_rebuild_interval",
    "engine.action.confirm_threshold.auto_approve_up_to": "gatekeeper_auto_approve_up_to",
    "engine.action.gatekeeper_shlex.require_confirmation_from": "gatekeeper_require_confirmation_from",
    "engine.action.confirm_threshold.timeout_seconds": "gatekeeper_confirmation_timeout_seconds",
    "engine.action.containment_envscrub.require_namespace_sandbox": "containment_require_namespace_sandbox",
}


def decode_setting_value(raw_value: Any, value_type: str) -> Any:
    """Decode a strict BEJSON 105a typed primitive setting value."""
    if not isinstance(raw_value, str):
        raise ValueError(f"105a setting_value must be string, got {type(raw_value).__name__}")
    if value_type == "string":
        return raw_value
    if value_type == "integer":
        return int(raw_value)
    if value_type == "number":
        return float(raw_value)
    if value_type == "boolean":
        lowered = raw_value.strip().lower()
        if lowered == "true":
            return True
        if lowered == "false":
            return False
        raise ValueError(f"invalid boolean setting value: {raw_value!r}")
    if value_type == "json":
        return json.loads(raw_value)
    raise ValueError(f"unsupported setting_value_type: {value_type!r}")


def encode_setting_value(value: Any) -> tuple:
    """Encode a Python value into (setting_value_type, setting_value_string) for BEJSON 105a."""
    if isinstance(value, bool):
        return ("boolean", "true" if value else "false")
    if isinstance(value, int):
        return ("integer", str(value))
    if isinstance(value, float):
        return ("number", str(value))
    if isinstance(value, str):
        return ("string", value)
    return ("json", json.dumps(value, separators=(",", ":")))


from dataclasses import dataclass as _dataclass


@_dataclass(frozen=True)
class ComponentConfigView:
    subsystem: str
    component: str
    enabled: bool
    engine_class: str
    implementation: str
    fallback_classes: tuple
    fallbacks: tuple
    wrappers: tuple


@_dataclass(frozen=True)
class SubsystemConfigView:
    name: str
    enabled: bool
    components: Dict[str, ComponentConfigView]


class ModularConfig:
    def __init__(self, settings: Mapping[str, Any],
                 discriminators: Optional[Mapping[str, str]] = None):
        self._settings = dict(settings)
        self._discriminators = dict(discriminators or {})

    @classmethod
    def from_file(cls, config_path: Path = DEFAULT_CONFIG_PATH) -> "ModularConfig":
        document = core_load_file(str(config_path))
        if document is None:
            raise AgentError(f"config unreadable: {config_path}", EXIT_SCHEMA_VALIDATION_FAILURE)
        if document.get("Format") != "BEJSON" or document.get("Format_Version") != "105a":
            raise AgentError(
                f"config must be strict BEJSON 105a (got {document.get('Format_Version')!r}): {config_path}",
                EXIT_SCHEMA_VALIDATION_FAILURE,
            )
        field_map = core_get_field_map(document)
        if "setting_value_type" not in field_map:
            raise AgentError(
                f"105a config missing required setting_value_type field: {config_path}",
                EXIT_SCHEMA_VALIDATION_FAILURE,
            )
        name_column = field_map["setting_name"]
        type_column = field_map["setting_value_type"]
        value_column = field_map["setting_value"]
        discriminator_column = field_map.get("discriminator")

        settings: Dict[str, Any] = {}
        discriminators: Dict[str, str] = {}
        try:
            for row in document["Values"]:
                name = str(row[name_column])
                settings[name] = decode_setting_value(row[value_column], str(row[type_column]))
                if discriminator_column is not None and len(row) > discriminator_column and row[discriminator_column]:
                    discriminators[name] = str(row[discriminator_column])
                else:
                    desc = get_gate_descriptor(name)
                    if desc is not None:
                        discriminators[name] = desc.discriminator
        except (ValueError, TypeError, json.JSONDecodeError) as exc:
            raise AgentError(f"config value decode failed: {exc}", EXIT_SCHEMA_VALIDATION_FAILURE) from exc
        return cls(settings, discriminators=discriminators)

    def get(self, setting_name: str, default: Optional[Any] = None) -> Any:
        return self._settings.get(setting_name, default)

    def items(self) -> list[tuple[str, Any]]:
        """Return a snapshot list of (setting_name, value) pairs."""
        return list(self._settings.items())

    def set_setting(self, setting_name: str, value: Any) -> None:
        """Update an in-memory setting override (validated non-empty key)."""
        key = str(setting_name).strip()
        if not key:
            raise ValueError("setting_name must be non-empty")
        self._settings[key] = value

    def discriminator_for(self, setting_name: str) -> Optional[str]:
        """Return the category discriminator for a setting/gate, if classified."""
        if setting_name in self._discriminators:
            return self._discriminators[setting_name]
        desc = get_gate_descriptor(setting_name)
        return desc.discriminator if desc else None

    def gate_enabled(self, gate_key: str, default: Optional[bool] = None) -> bool:
        """Check if a gate is enabled; falls back to GATE_REGISTRY default or supplied default."""
        if gate_key in self._settings:
            val = self._settings[gate_key]
            return val is True
        desc = get_gate_descriptor(gate_key)
        if desc is not None:
            return desc.default_enabled
        return default is True

    def gates_by_discriminator(self, discriminator: str) -> Dict[str, Any]:
        """Return all gate settings partitioned by the given category discriminator."""
        result: Dict[str, Any] = {}
        for key, val in self._settings.items():
            disc = self.discriminator_for(key)
            if disc == discriminator:
                result[key] = val
        return result

    def subsystem_enabled(self, subsystem_name: str) -> bool:
        return self.gate_enabled(f"subsystem.{subsystem_name}.enabled", default=False)

    def component_enabled(self, subsystem_name: str, component_name: str) -> bool:
        return self.gate_enabled(f"component.{subsystem_name}.{component_name}.enabled", default=False)

    def component_implementation(self, subsystem_name: str, component_name: str) -> str:
        return str(self._settings.get(f"component.{subsystem_name}.{component_name}.implementation", ""))

    def get_engine_setting(self, canonical_key: str, default: Optional[Any] = None) -> Any:
        """Read canonical engine.<subsys>.<strategy>.<param> key with legacy flat-key fallback."""
        if canonical_key in self._settings:
            return self._settings[canonical_key]
        legacy_key = ENGINE_SETTING_KEY_MAP.get(canonical_key)
        if legacy_key and legacy_key in self._settings:
            return self._settings[legacy_key]
        return default

    def component_wrappers(self, subsystem_name: str, component_name: str) -> tuple:
        raw = self._settings.get(f"component.{subsystem_name}.{component_name}.wrappers", [])
        return tuple(str(item) for item in raw) if isinstance(raw, (list, tuple)) else ()

    def component_fallbacks(self, subsystem_name: str, component_name: str) -> tuple:
        raw = self._settings.get(f"component.{subsystem_name}.{component_name}.fallbacks", [])
        return tuple(str(item) for item in raw) if isinstance(raw, (list, tuple)) else ()

    @property
    def subsystems(self) -> Dict[str, SubsystemConfigView]:
        """Synthesize structured subsystem/component views from flat config keys (FUN-01/BND-09)."""
        sub_names: set = set()
        comp_pairs: Dict[str, set] = {}
        for key in self._settings:
            parts = key.split(".")
            if len(parts) == 3 and parts[0] == "subsystem" and parts[2] == "enabled":
                sub_names.add(parts[1])
            elif len(parts) == 4 and parts[0] == "component":
                sub_names.add(parts[1])
                comp_pairs.setdefault(parts[1], set()).add(parts[2])
        result: Dict[str, SubsystemConfigView] = {}
        for s_name in sorted(sub_names):
            comps: Dict[str, ComponentConfigView] = {}
            for c_name in sorted(comp_pairs.get(s_name, ())):
                impl = self.component_implementation(s_name, c_name)
                fbs = self.component_fallbacks(s_name, c_name)
                wrps = self.component_wrappers(s_name, c_name)
                comps[c_name] = ComponentConfigView(
                    subsystem=s_name,
                    component=c_name,
                    enabled=self.component_enabled(s_name, c_name),
                    engine_class=impl,
                    implementation=impl,
                    fallback_classes=fbs,
                    fallbacks=fbs,
                    wrappers=wrps,
                )
            result[s_name] = SubsystemConfigView(
                name=s_name,
                enabled=self.subsystem_enabled(s_name),
                components=comps,
            )
        return result

    def import_allow_prefixes(self) -> tuple:
        return tuple(self._settings.get(ALLOW_PREFIXES_SETTING, []))

    def with_overrides(self, **override_settings_by_safe_name) -> "ModularConfig":
        """Copy with overrides; keys use '__' in place of '.' (keyword-argument safe)."""
        merged = dict(self._settings)
        for safe_name, value in override_settings_by_safe_name.items():
            merged[safe_name.replace("__", ".")] = value
        return ModularConfig(merged, discriminators=self._discriminators)

    def with_overlay_file(self, overlay_path: Path) -> "ModularConfig":
        document = core_load_file(str(overlay_path))
        if document is None:
            raise AgentError(f"overlay unreadable: {overlay_path}", EXIT_SCHEMA_VALIDATION_FAILURE)
        if document.get("Format") != "BEJSON" or document.get("Format_Version") != "105a":
            raise AgentError(
                f"overlay must be strict BEJSON 105a (got {document.get('Format_Version')!r}): {overlay_path}",
                EXIT_SCHEMA_VALIDATION_FAILURE,
            )
        field_map = core_get_field_map(document)
        name_col = field_map["setting_name"]
        val_col = field_map["setting_value"]
        type_col = field_map.get("setting_value_type")
        merged = dict(self._settings)
        for row in document["Values"]:
            key = str(row[name_col])
            raw_val = row[val_col]
            if type_col is not None:
                try:
                    raw_val = decode_setting_value(raw_val, str(row[type_col]))
                except (ValueError, TypeError, json.JSONDecodeError) as exc:
                    raise AgentError(
                        f"overlay value decode failed for {key!r}: {exc}",
                        E_AGENT_HUD_CAPABILITY_UNSUPPORTED,
                    ) from exc
            merged[key] = self._coerce_overlay_value(key, merged.get(key), raw_val)
        return ModularConfig(merged, discriminators=self._discriminators)

    @staticmethod
    def _coerce_overlay_value(key: str, existing: Any, value: Any) -> Any:
        if isinstance(existing, bool):
            if isinstance(value, bool):
                return value
            if isinstance(value, str) and value.strip().lower() in ("true", "false"):
                return value.strip().lower() == "true"
            raise AgentError(
                f"overlay value for {key!r} cannot coerce to bool",
                E_AGENT_HUD_CAPABILITY_UNSUPPORTED,
            )
        if isinstance(existing, int) and not isinstance(existing, bool):
            if isinstance(value, int) and not isinstance(value, bool):
                return value
            try:
                return int(str(value))
            except ValueError as exc:
                raise AgentError(
                    f"overlay value for {key!r} cannot coerce to int",
                    E_AGENT_HUD_CAPABILITY_UNSUPPORTED,
                ) from exc
        if isinstance(existing, float):
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                return float(value)
            try:
                return float(str(value))
            except ValueError as exc:
                raise AgentError(
                    f"overlay value for {key!r} cannot coerce to float",
                    E_AGENT_HUD_CAPABILITY_UNSUPPORTED,
                ) from exc
        if isinstance(existing, list) and isinstance(value, str):
            try:
                parsed = json.loads(value)
                if isinstance(parsed, list):
                    return parsed
                raise ValueError("not a list")
            except (json.JSONDecodeError, ValueError) as exc:
                raise AgentError(
                    f"overlay value for {key!r} cannot coerce to list",
                    E_AGENT_HUD_CAPABILITY_UNSUPPORTED,
                ) from exc
        return value
