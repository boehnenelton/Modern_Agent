"""
lib_bejson_modern_agent_config.py | Modular config loader: flat setting rows, subsystem/component enable booleans, implementation paths | 10102 | 2026-11-10 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
Setting names: subsystem.<subsystem>.enabled | component.<subsystem>.<component>.enabled | component.<subsystem>.<component>.implementation
"""
from pathlib import Path
from typing import Any, Mapping, Optional

from agent_core.lib_bejson_modern_agent_errors import EXIT_SCHEMA_VALIDATION_FAILURE, AgentError
from agent_core.primitives.lib_bejson_modern_agent_core_bootstrap import PROJECT_ROOT_PATH, core_get_field_map, core_load_file

VERSION = 10102
DEFAULT_CONFIG_PATH = PROJECT_ROOT_PATH / "config" / "config.json"
ALLOW_PREFIXES_SETTING = "component_import_allow_prefixes"


class ModularConfig:
    def __init__(self, settings: Mapping[str, Any]):
        self._settings = dict(settings)

    @classmethod
    def from_file(cls, config_path: Path = DEFAULT_CONFIG_PATH) -> "ModularConfig":
        document = core_load_file(str(config_path))
        if document is None:
            raise AgentError(f"config unreadable: {config_path}", EXIT_SCHEMA_VALIDATION_FAILURE)
        field_map = core_get_field_map(document)
        name_column, value_column = field_map["setting_name"], field_map["setting_value"]
        return cls({row[name_column]: row[value_column] for row in document["Values"]})

    def get(self, setting_name: str, default: Optional[Any] = None) -> Any:
        return self._settings.get(setting_name, default)

    def subsystem_enabled(self, subsystem_name: str) -> bool:
        return self._settings.get(f"subsystem.{subsystem_name}.enabled") is True

    def component_enabled(self, subsystem_name: str, component_name: str) -> bool:
        return self._settings.get(f"component.{subsystem_name}.{component_name}.enabled") is True

    def component_implementation(self, subsystem_name: str, component_name: str) -> str:
        return str(self._settings.get(f"component.{subsystem_name}.{component_name}.implementation", ""))

    def import_allow_prefixes(self) -> tuple:
        return tuple(self._settings.get(ALLOW_PREFIXES_SETTING, []))

    def with_overrides(self, **override_settings_by_safe_name) -> "ModularConfig":
        """Copy with overrides; keys use '__' in place of '.' (keyword-argument safe)."""
        merged = dict(self._settings)
        for safe_name, value in override_settings_by_safe_name.items():
            merged[safe_name.replace("__", ".")] = value
        return ModularConfig(merged)
