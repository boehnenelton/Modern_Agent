# Domains: [global, python, bejson105, libraries_105]
"""
lib_bejson_modern_agent_component_router.py | Single router: resolves each component from config booleans, strict allow-listed import, interface check, optional decorator wrappers, and resilient health-checked fallback chains | 10110 | 2026-12-19 | Elton Boehnen - boehnenelton2024@gmail.com - boehnenelton2024.pages.dev - github.com/boehnenelton | 4b48bae2-56de-4ee4-b40f-e7feefdd1292
"""
import importlib
import logging
import re
from dataclasses import dataclass
from typing import Any, Dict, Optional, Tuple

from agent_core.lib_bejson_modern_agent_errors import (
    E_AGENT_ENGINE_DISABLED, E_AGENT_ENGINE_PATH_REJECTED,
    E_AGENT_GATE_DISABLED_CASCADE, E_AGENT_NO_HEALTHY_ENGINE, AgentError,
)
from agent_core.primitives.lib_bejson_modern_agent_config import ModularConfig

VERSION = 10110
LOGGER = logging.getLogger("modern_agent.router")
_VALID_CLASS_PATH_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)+$")


@dataclass(frozen=True)
class DisabledComponent:
    """Typed result returned by resolve_or_disabled when a gate is off."""
    subsystem_name: str
    component_name: str
    error_code: int


class ComponentRouter:
    def __init__(self, config: ModularConfig):
        self.config = config
        self._instances: Dict[Tuple[str, str], Any] = {}
        self._wrapper_context: Dict[str, Any] = {}

    def set_wrapper_context(self, **context: Any) -> None:
        self._wrapper_context.update(context)

    def _wrappers_active_for_hud(self) -> bool:
        return (self.config.subsystem_enabled("hud")
                and "telemetry_bus" in self._wrapper_context)

    def _apply_wrappers(self, instance: Any, subsystem_name: str, component_name: str, interface: type) -> Any:
        for wrapper_path in self.config.component_wrappers(subsystem_name, component_name):
            if wrapper_path.startswith("agent_core.engines.hud.") and not self._wrappers_active_for_hud():
                continue
            wrapper_class = self._load_validated_class(wrapper_path, interface)
            instance = wrapper_class(inner=instance, config=self.config, **self._wrapper_context)
        return instance

    def effective_enabled(self, subsystem_name: str, component_name: str) -> bool:
        """AND of the subsystem gate and the component gate."""
        return (self.config.subsystem_enabled(subsystem_name)
                and self.config.component_enabled(subsystem_name, component_name))

    def _disabled_code(self, subsystem_name: str) -> int:
        return E_AGENT_GATE_DISABLED_CASCADE if not self.config.subsystem_enabled(subsystem_name) \
            else E_AGENT_ENGINE_DISABLED

    def _normalized_allow_prefixes(self) -> Tuple[str, ...]:
        raw = self.config.import_allow_prefixes()
        normalized = []
        for prefix in raw:
            p = str(prefix or "").strip()
            if not p:
                continue
            normalized.append(p if p.endswith(".") else p + ".")
        return tuple(normalized)

    def _load_validated_class(self, class_path: str, interface: type) -> type:
        if not isinstance(class_path, str) or not _VALID_CLASS_PATH_RE.match(class_path):
            raise AgentError(f"implementation path rejected: {class_path!r}", E_AGENT_ENGINE_PATH_REJECTED)
        segments = class_path.split(".")
        if any(seg.startswith("__") and seg.endswith("__") for seg in segments):
            raise AgentError(f"dunder segment rejected in path: {class_path!r}", E_AGENT_ENGINE_PATH_REJECTED)
        allow_prefixes = self._normalized_allow_prefixes()
        if not allow_prefixes or not class_path.startswith(allow_prefixes):
            raise AgentError(f"implementation path rejected: {class_path!r}", E_AGENT_ENGINE_PATH_REJECTED)
        module_name, _, class_name = class_path.rpartition(".")
        try:
            implementation_class = getattr(importlib.import_module(module_name), class_name)
        except (ImportError, AttributeError, ValueError) as exc:
            raise AgentError(
                f"implementation load failed for {class_path!r}: {exc}",
                E_AGENT_ENGINE_PATH_REJECTED,
            ) from exc
        if not (isinstance(implementation_class, type) and issubclass(implementation_class, interface)):
            raise AgentError(f"{class_path} does not implement {interface.__name__}", E_AGENT_ENGINE_PATH_REJECTED)
        return implementation_class

    @staticmethod
    def _is_healthy(instance: Any) -> Tuple[bool, str]:
        health_fn = getattr(instance, "health_check", None)
        if not callable(health_fn):
            return True, ""
        try:
            report = health_fn()
        except Exception as exc:  # noqa: BLE001
            return False, f"health_check raised {type(exc).__name__}: {exc}"
        healthy = bool(getattr(report, "healthy", report))
        reason = str(getattr(report, "reason_text", ""))
        return healthy, reason

    def resolve(self, subsystem_name: str, component_name: str, interface: type, **init_arguments) -> Any:
        """Return the configured implementation (singleton per component); supports fallbacks and decorator wrappers."""
        if not self.effective_enabled(subsystem_name, component_name):
            raise AgentError(f"{subsystem_name}.{component_name} disabled", self._disabled_code(subsystem_name))
        cache_key = (subsystem_name, component_name)
        if cache_key in self._instances:
            return self._instances[cache_key]

        primary_path = self.config.component_implementation(subsystem_name, component_name)
        fallback_paths = self.config.component_fallbacks(subsystem_name, component_name)
        candidates = (primary_path, *fallback_paths)

        instance = None
        last_reason = ""
        for idx, class_path in enumerate(candidates):
            implementation_class = self._load_validated_class(class_path, interface)
            try:
                candidate_instance = implementation_class(**init_arguments)
            except AgentError:
                raise
            except Exception as exc:  # noqa: BLE001
                if idx == len(candidates) - 1:
                    raise
                last_reason = f"init raised {type(exc).__name__}: {exc}"
                LOGGER.warning("engine %s init failed (%s); trying fallback (%d remaining)",
                               class_path, last_reason, len(candidates) - idx - 1)
                continue
            healthy, reason = self._is_healthy(candidate_instance)
            if healthy:
                instance = candidate_instance
                break
            last_reason = reason or f"{class_path} reported unhealthy"
            LOGGER.warning("engine %s unhealthy (%s); trying fallback (%d remaining)",
                           class_path, last_reason, len(candidates) - idx - 1)

        if instance is None:
            raise AgentError(
                f"no healthy engine for {subsystem_name}.{component_name}: {last_reason}",
                E_AGENT_NO_HEALTHY_ENGINE,
            )

        instance = self._apply_wrappers(instance, subsystem_name, component_name, interface)

        self._instances[cache_key] = instance
        return instance

    def resolve_or_disabled(self, subsystem_name: str, component_name: str, interface: type,
                            **init_arguments) -> Any:
        try:
            return self.resolve(subsystem_name, component_name, interface, **init_arguments)
        except AgentError as caught_error:
            if caught_error.code in (E_AGENT_ENGINE_DISABLED, E_AGENT_GATE_DISABLED_CASCADE):
                return DisabledComponent(subsystem_name, component_name, caught_error.code)
            raise

    def reset(self, subsystem_name: Optional[str] = None, component_name: Optional[str] = None) -> None:
        """Drop cached instances (used at a turn boundary when switching implementations)."""
        if subsystem_name is None:
            self._instances.clear()
        else:
            self._instances.pop((subsystem_name, component_name), None)

    @property
    def cached_instances(self) -> Dict[Tuple[str, str], Any]:
        """Public read-only snapshot of cached engine instances for readiness probes (FUN-02)."""
        return dict(self._instances)

    def get_cached_instance(self, subsystem_name: str, component_name: str) -> Optional[Any]:
        """Return the currently cached engine instance for a slot, or None if unresolved."""
        return self._instances.get((subsystem_name, component_name))

    def prepare_candidate_instance(
        self,
        subsystem_name: str,
        component_name: str,
        interface: type,
        class_path: str,
        **init_arguments: Any,
    ) -> Any:
        """Validate, instantiate, health-check, and wrap a candidate engine without mutating active state."""
        candidate_class = self._load_validated_class(class_path, interface)
        candidate_instance = candidate_class(**init_arguments)
        healthy, reason = self._is_healthy(candidate_instance)
        if not healthy:
            raise AgentError(
                f"candidate engine {class_path} failed health_check: {reason}",
                E_AGENT_NO_HEALTHY_ENGINE,
            )
        return self._apply_wrappers(candidate_instance, subsystem_name, component_name, interface)

    def commit_swapped_instance(
        self,
        subsystem_name: str,
        component_name: str,
        new_class_path: str,
        wrapped_instance: Any,
    ) -> None:
        """Atomically update config implementation pointer and active router slot cache."""
        setting_key = f"component.{subsystem_name}.{component_name}.implementation"
        self.config.set_setting(setting_key, new_class_path)
        self.reset(subsystem_name, component_name)
        self._instances[(subsystem_name, component_name)] = wrapped_instance
