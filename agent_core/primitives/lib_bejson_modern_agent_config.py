"""
lib_bejson_modern_agent_config.py | Modular config loader: flat setting rows, subsystem/component enable booleans, implementation paths | 10102 | 2026-11-10 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
Setting names: subsystem.<subsystem>.enabled | component.<subsystem>.<component>.enabled | component.<subsystem>.<component>.implementation
"""
from pathlib import Path
from typing import Any, Dict, Mapping, Optional

from agent_core.lib_bejson_modern_agent_constants import (
    GATE_DISCRIMINATOR_FIELD, KNOWN_DISCRIMINATORS, get_gate_descriptor,
)
from agent_core.lib_bejson_modern_agent_errors import EXIT_SCHEMA_VALIDATION_FAILURE, AgentError
from agent_core.primitives.lib_bejson_modern_agent_core_bootstrap import PROJECT_ROOT_PATH, core_get_field_map, core_load_file

VERSION = 10107
DEFAULT_CONFIG_PATH = PROJECT_ROOT_PATH / "config" / "config.json"
ALLOW_PREFIXES_SETTING = "component_import_allow_prefixes"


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
        field_map = core_get_field_map(document)
        name_column = field_map["setting_name"]
        value_column = field_map["setting_value"]
        discriminator_column = field_map.get("discriminator")

        settings: Dict[str, Any] = {}
        discriminators: Dict[str, str] = {}
        for row in document["Values"]:
            name = str(row[name_column])
            settings[name] = row[value_column]
            if discriminator_column is not None and len(row) > discriminator_column and row[discriminator_column]:
                discriminators[name] = str(row[discriminator_column])
            else:
                desc = get_gate_descriptor(name)
                if desc is not None:
                    discriminators[name] = desc.discriminator
        return cls(settings, discriminators=discriminators)

    def get(self, setting_name: str, default: Optional[Any] = None) -> Any:
        return self._settings.get(setting_name, default)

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

    def import_allow_prefixes(self) -> tuple:
        return tuple(self._settings.get(ALLOW_PREFIXES_SETTING, []))

    def with_overrides(self, **override_settings_by_safe_name) -> "ModularConfig":
        """Copy with overrides; keys use '__' in place of '.' (keyword-argument safe)."""
        merged = dict(self._settings)
        for safe_name, value in override_settings_by_safe_name.items():
            merged[safe_name.replace("__", ".")] = value
        return ModularConfig(merged, discriminators=self._discriminators)
