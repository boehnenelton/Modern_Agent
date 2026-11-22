"""
lib_bejson_modern_agent_containment.py | Subprocess containment: scrubbed environment, ulimit/sandbox wrapping, and availability detection | 10102 | 2026-11-17 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
"""
import shutil
from typing import Dict, Mapping

from agent_core.lib_bejson_modern_agent_errors import E_AGENT_CONTAINMENT_UNAVAILABLE, AgentError
from agent_core.spi.lib_bejson_modern_agent_interfaces import ContainmentInterface, ProcessRequest

VERSION = 10102
SENSITIVE_ENV_SUBSTRINGS = ("KEY", "SECRET", "TOKEN", "PASSWORD", "CREDENTIAL", "SECUREENV", "DEFINITIONS_FILE")
SAFE_ENV_ALLOWLIST = frozenset({"PATH", "HOME", "LANG", "LC_ALL", "TERM", "TMPDIR", "USER", "LOGNAME", "SHELL"})


def scrub_environment(raw_environment: Mapping[str, str]) -> Dict[str, str]:
    """Strip any variable whose name matches sensitive patterns unless explicitly safe."""
    scrubbed: Dict[str, str] = {}
    for var_name, var_value in raw_environment.items():
        upper_name = var_name.upper()
        if var_name in SAFE_ENV_ALLOWLIST:
            scrubbed[var_name] = str(var_value)
            continue
        if any(marker in upper_name for marker in SENSITIVE_ENV_SUBSTRINGS):
            continue
        scrubbed[var_name] = str(var_value)
    return scrubbed


class DefaultContainment(ContainmentInterface):
    """Scrubs sensitive environment variables and optionally enforces external sandbox availability."""

    def __init__(self, require_namespace_sandbox: bool = False, sandbox_binary: str = "bwrap"):
        self.require_namespace_sandbox = require_namespace_sandbox
        self.sandbox_binary = sandbox_binary

    def is_sandbox_available(self) -> bool:
        return shutil.which(self.sandbox_binary) is not None

    def contain(self, request: ProcessRequest) -> ProcessRequest:
        if self.require_namespace_sandbox and not self.is_sandbox_available():
            raise AgentError(
                f"required containment binary {self.sandbox_binary!r} is unavailable",
                E_AGENT_CONTAINMENT_UNAVAILABLE,
            )
        cleaned_env = scrub_environment(request.environment)
        return ProcessRequest(
            command_text=request.command_text,
            working_directory_path=request.working_directory_path,
            environment=cleaned_env,
            timeout_seconds=request.timeout_seconds,
            session_uuid=request.session_uuid,
            intent_uuid=request.intent_uuid,
            reap_group_on_exit=request.reap_group_on_exit,
            capture_limit_bytes=request.capture_limit_bytes,
        )
