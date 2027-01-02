# Domains: [global, python, bejson105, libraries_105]
"""
lib_bejson_modern_agent_containment.py | Subprocess containment: scrubbed environment, real bwrap namespace wrapping, and availability detection | 10110 | 2026-12-29 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
"""
import shlex
import shutil
from pathlib import Path

from agent_core.lib_bejson_modern_agent_errors import E_AGENT_CONTAINMENT_UNAVAILABLE, AgentError
from agent_core.spi.lib_bejson_modern_agent_interfaces import ContainmentInterface, ProcessRequest

VERSION = 10110
from agent_core.action.lib_bejson_modern_agent_env_scrub import scrub_environment  # noqa: E402


class DefaultContainment(ContainmentInterface):
    """Scrubs sensitive environment variables and wraps commands in bubblewrap when enabled (SEC-06, SEC-07)."""

    def __init__(
        self,
        require_namespace_sandbox: bool = False,
        sandbox_binary: str = "bwrap",
        env_scrubbing_enabled: bool = True,
    ):
        self.require_namespace_sandbox = bool(require_namespace_sandbox)
        self.sandbox_binary = sandbox_binary
        self.env_scrubbing_enabled = bool(env_scrubbing_enabled)

    def is_sandbox_available(self) -> bool:
        return shutil.which(self.sandbox_binary) is not None

    def _wrap_in_bwrap(self, command_text: str, working_directory_path: Path) -> str:
        bwrap_path = shutil.which(self.sandbox_binary)
        if not bwrap_path:
            raise AgentError(
                f"required containment binary {self.sandbox_binary!r} is unavailable",
                E_AGENT_CONTAINMENT_UNAVAILABLE,
            )
        wd = str(Path(working_directory_path).resolve())
        argv = [
            bwrap_path,
            "--unshare-pid",
            "--die-with-parent",
            "--ro-bind", "/usr", "/usr",
            "--ro-bind", "/bin", "/bin",
            "--ro-bind", "/lib", "/lib",
            "--proc", "/proc",
            "--dev", "/dev",
            "--tmpfs", "/tmp",
            "--bind", wd, wd,
            "--chdir", wd,
            "--",
            "/bin/sh", "-c", command_text,
        ]
        return shlex.join(argv)

    def contain(self, request: ProcessRequest) -> ProcessRequest:
        if self.require_namespace_sandbox and not self.is_sandbox_available():
            raise AgentError(
                f"required containment binary {self.sandbox_binary!r} is unavailable",
                E_AGENT_CONTAINMENT_UNAVAILABLE,
            )
        cleaned_env = scrub_environment(request.environment) if self.env_scrubbing_enabled else dict(request.environment)
        effective_command = (
            self._wrap_in_bwrap(request.command_text, request.working_directory_path)
            if self.require_namespace_sandbox
            else request.command_text
        )
        return ProcessRequest(
            command_text=effective_command,
            working_directory_path=request.working_directory_path,
            environment=cleaned_env,
            timeout_seconds=request.timeout_seconds,
            session_uuid=request.session_uuid,
            intent_uuid=request.intent_uuid,
            reap_group_on_exit=request.reap_group_on_exit,
            capture_limit_bytes=request.capture_limit_bytes,
        )
