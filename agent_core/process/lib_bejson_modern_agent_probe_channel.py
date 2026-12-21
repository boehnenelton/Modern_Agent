# Domains: [global, python, data_bejson, libraries_105]
"""
lib_bejson_modern_agent_probe_channel.py | Null-delimited shell state probe on a dedicated pipe fd (not stdout) | 10102 | 2026-12-19 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | 5dcfb550-7e6d-4f99-8443-863b6f32cab9
Single concern: build the wrapper, own the pipe, parse the record. Never spawns the process.
"""
import asyncio
import os
import secrets
from typing import Dict

from agent_core.spi.lib_bejson_modern_agent_interfaces import (
    ProbeChannelInterface, ProbeHandleInterface, ProbeState,
)

VERSION = 10102
VOLATILE_ENV_NAMES = frozenset({"_", "SHLVL", "OLDPWD"})
VOLATILE_ENV_PREFIX = "__AGENT_"

# $1 command text, $2 probe fd number, $3 per-invocation sentinel. The shell is never replaced
# (no exec) so cd/export persist, and the EXIT trap fires on normal exit, failure, and catchable signals.
WRAPPER_SCRIPT = (
    'readonly __agent_fd=$2 __agent_sentinel=$3\n'
    "trap '__agent_ret=$?; unset LD_PRELOAD LD_LIBRARY_PATH DYLD_INSERT_LIBRARIES DYLD_LIBRARY_PATH; { printf \"%s%d\\0\" \"$__agent_sentinel\" \"$__agent_ret\"; "
    'pwd -P | tr -d "\\n"; printf "\\0"; env -0; printf "%sEND\\0" "$__agent_sentinel"; } '
    ">&\"$__agent_fd\"' EXIT\n"
    'eval "$1"'
)


class ProbeHandle(ProbeHandleInterface):
    def __init__(self, command_text: str, byte_cap: int):
        self._sentinel = secrets.token_hex(16)
        self._byte_cap = byte_cap
        self._read_fd, self._write_fd = os.pipe()  # non-inheritable until passed via pass_fds
        self.pass_fds = (self._write_fd,)
        self.argv_tail = ["-c", WRAPPER_SCRIPT, "agent_probe", command_text, str(self._write_fd), self._sentinel]
        self._closed_child_end = False

    def close_child_end(self) -> None:
        if not self._closed_child_end:
            os.close(self._write_fd)
            self._closed_child_end = True

    async def collect(self, wait_seconds: float) -> ProbeState:
        """Non-blocking read bounded by a byte cap and a deadline; stops at the end marker or EOF."""
        loop = asyncio.get_running_loop()
        end_marker = (self._sentinel + "END").encode() + b"\0"
        collected = bytearray()
        finished = asyncio.Event()
        os.set_blocking(self._read_fd, False)

        def on_readable() -> None:
            try:
                chunk = os.read(self._read_fd, 65536)
            except BlockingIOError:
                return
            except OSError:
                finished.set()
                return
            if not chunk:
                finished.set()
                return
            collected.extend(chunk)
            if collected.endswith(end_marker) or len(collected) >= self._byte_cap:
                finished.set()

        loop.add_reader(self._read_fd, on_readable)
        try:
            await asyncio.wait_for(finished.wait(), timeout=wait_seconds)
        except asyncio.TimeoutError:
            pass
        finally:
            loop.remove_reader(self._read_fd)
        return self._parse(bytes(collected))

    def _parse(self, raw_record: bytes) -> ProbeState:
        fields = raw_record.split(b"\0")
        sentinel_bytes = self._sentinel.encode()
        end_marker = sentinel_bytes + b"END"
        if len(fields) < 3 or not fields[0].startswith(sentinel_bytes) or end_marker not in fields:
            return ProbeState(captured=False)  # SIGKILL / truncated: caller keeps prior cwd and env
        try:
            exit_code = int(fields[0][len(sentinel_bytes):])
        except ValueError:
            return ProbeState(captured=False)
        environment: Dict[str, str] = {}
        for record in fields[2:fields.index(end_marker)]:
            name, separator, value = record.decode("utf-8", "surrogateescape").partition("=")
            if not separator or name in VOLATILE_ENV_NAMES or name.startswith(VOLATILE_ENV_PREFIX):
                continue
            environment[name] = value
        return ProbeState(True, exit_code, fields[1].decode("utf-8", "surrogateescape"), environment)

    def close(self) -> None:
        self.close_child_end()
        if self._read_fd >= 0:
            os.close(self._read_fd)
            self._read_fd = -1


class NullByteProbeChannel(ProbeChannelInterface):
    def __init__(self, byte_cap: int = 1048576):
        self.byte_cap = byte_cap

    def open(self, command_text: str) -> ProbeHandleInterface:
        return ProbeHandle(command_text, self.byte_cap)
