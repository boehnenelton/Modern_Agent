# Domains: [global, python, bejson105, agent_harness]
"""
lib_bejson_modern_agent_seeded_hooks.py | Default disabled-by-default domain-scoped lifecycle hook definitions for BEJSON MFDB v1.40 | 10110 | 2026-12-22 | Elton Boehnen - boehnenelton2024@gmail.com - boehnenelton2024.pages.dev - github.com/boehnenelton | 4994a754-6114-4045-bef3-b735bddfe227
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Tuple

if TYPE_CHECKING:
    from agent_core.action.lib_bejson_modern_agent_hook_runner import HookDefinition

VERSION = 10110


def build_default_seeded_hooks() -> Tuple["HookDefinition", ...]:
    """Return the 10 canonical disabled-by-default domain-scoped lifecycle hooks."""
    from agent_core.action.lib_bejson_modern_agent_hook_runner import (
        HOOK_EVENT_ON_STOP,
        HOOK_EVENT_POST_TOOL_USE,
        HOOK_EVENT_PRE_COMPACT,
        HOOK_EVENT_PRE_TOOL_USE,
        HOOK_FAIL_MODE_BLOCK,
        HOOK_FAIL_MODE_FEEDBACK,
        HOOK_FAIL_MODE_WARN,
        HookDefinition,
    )

    return (
        HookDefinition(
            hook_id="hook_pre_tool_guard",
            event_name=HOOK_EVENT_PRE_TOOL_USE,
            matcher="write_file,edit_file,append_file,delete_file",
            command="true",
            timeout_seconds=5.0,
            enabled=False,
            fail_mode=HOOK_FAIL_MODE_BLOCK,
            domain_scope="global",
            block_on_timeout=True,
            description="Global PreToolUse policy gate (enable and replace command to block disallowed edits).",
        ),
        HookDefinition(
            hook_id="hook_pre_guid_protection",
            event_name=HOOK_EVENT_PRE_TOOL_USE,
            matcher="write_file,edit_file,append_file",
            command="case \"$MODERN_AGENT_TARGET_PATH\" in bejson_project.json|*/bejson_project.json) if [ -f \"./$MODERN_AGENT_TARGET_PATH\" ]; then grep -q -- '\"Project_GUID\": \"GUID_PLACEHOLDER\"' \"./$MODERN_AGENT_TARGET_PATH\"; fi ;; *) true ;; esac",
            timeout_seconds=5.0,
            enabled=False,
            fail_mode=HOOK_FAIL_MODE_BLOCK,
            domain_scope="packaging",
            block_on_timeout=True,
            description="Prevent accidental removal of GUID_PLACEHOLDER inside bejson_project.json.",
        ),
        HookDefinition(
            hook_id="hook_post_python_syntax",
            event_name=HOOK_EVENT_POST_TOOL_USE,
            matcher="write_file,edit_file,append_file",
            command='case "$MODERN_AGENT_TARGET_PATH" in *.py) if [ -f "$MODERN_AGENT_TARGET_PATH" ]; then python3 -m py_compile "./$MODERN_AGENT_TARGET_PATH"; fi ;; esac',
            timeout_seconds=10.0,
            enabled=False,
            fail_mode=HOOK_FAIL_MODE_FEEDBACK,
            domain_scope="python",
            inject_stdout_to_model=True,
            description="Compile-check modified Python files after writes and feed syntax errors back to the model.",
        ),
        HookDefinition(
            hook_id="hook_post_shell_syntax",
            event_name=HOOK_EVENT_POST_TOOL_USE,
            matcher="write_file,edit_file,append_file",
            command='case "$MODERN_AGENT_TARGET_PATH" in *.sh) if [ -f "./$MODERN_AGENT_TARGET_PATH" ]; then sh -n -- "./$MODERN_AGENT_TARGET_PATH"; fi ;; esac',
            timeout_seconds=5.0,
            enabled=False,
            fail_mode=HOOK_FAIL_MODE_FEEDBACK,
            domain_scope="shell",
            inject_stdout_to_model=True,
            description="POSIX syntax check (sh -n) for modified shell scripts.",
        ),
        HookDefinition(
            hook_id="hook_post_bejson105_validate",
            event_name=HOOK_EVENT_POST_TOOL_USE,
            matcher="write_file,edit_file,append_file",
            command='case "$MODERN_AGENT_TARGET_PATH" in *.105.bejson|*.105a.bejson|*.105SF.bejson) if [ -f "$MODERN_AGENT_TARGET_PATH" ]; then python3 -m json.tool "./$MODERN_AGENT_TARGET_PATH" >/dev/null; fi ;; esac',
            timeout_seconds=10.0,
            enabled=False,
            fail_mode=HOOK_FAIL_MODE_FEEDBACK,
            domain_scope="bejson105",
            inject_stdout_to_model=True,
            description="Verify JSON well-formedness on BEJSON 105/105a/105SF files after writes.",
        ),
        HookDefinition(
            hook_id="hook_post_bejson104_validate",
            event_name=HOOK_EVENT_POST_TOOL_USE,
            matcher="write_file,edit_file,append_file",
            command='case "$MODERN_AGENT_TARGET_PATH" in *.104.bejson|*.104a.bejson) if [ -f "$MODERN_AGENT_TARGET_PATH" ]; then python3 -m json.tool "./$MODERN_AGENT_TARGET_PATH" >/dev/null; fi ;; esac',
            timeout_seconds=10.0,
            enabled=False,
            fail_mode=HOOK_FAIL_MODE_FEEDBACK,
            domain_scope="bejson104",
            inject_stdout_to_model=True,
            description="Verify JSON well-formedness on legacy BEJSON 104/104a files after writes.",
        ),
        HookDefinition(
            hook_id="hook_post_security_secret_scan",
            event_name=HOOK_EVENT_POST_TOOL_USE,
            matcher="write_file,edit_file,append_file",
            command='if [ -f "./$MODERN_AGENT_TARGET_PATH" ] && grep -En -- "(AIza[0-9A-Za-z_-]{30,}|sk-[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|xoxb-[0-9A-Za-z-]+)" "./$MODERN_AGENT_TARGET_PATH" >/dev/null 2>&1; then echo "WARNING: potential hardcoded API key detected in $MODERN_AGENT_TARGET_PATH" >&2; exit 1; fi',
            timeout_seconds=5.0,
            enabled=False,
            fail_mode=HOOK_FAIL_MODE_FEEDBACK,
            domain_scope="security",
            inject_stdout_to_model=True,
            description="Warn immediately when a potential hardcoded API key pattern is written to disk.",
        ),
        HookDefinition(
            hook_id="hook_post_web_unsafe_sink_check",
            event_name=HOOK_EVENT_POST_TOOL_USE,
            matcher="write_file,edit_file,append_file",
            command=r'case "$MODERN_AGENT_TARGET_PATH" in *.html|*.htm|*.js|*.jsx|*.tsx) if [ -f "$MODERN_AGENT_TARGET_PATH" ] && grep -En -- "(innerHTML[[:space:]]*=|document\.write\(|eval\()" "$MODERN_AGENT_TARGET_PATH" >/dev/null 2>&1; then echo "NOTE: unsafe DOM/JS sink detected in $MODERN_AGENT_TARGET_PATH" >&2; fi ;; esac',
            timeout_seconds=5.0,
            enabled=False,
            fail_mode=HOOK_FAIL_MODE_FEEDBACK,
            domain_scope="web_global",
            inject_stdout_to_model=True,
            description="Flag innerHTML/document.write/eval sinks in modified HTML/JS/JSX/TSX files.",
        ),
        HookDefinition(
            hook_id="hook_pre_compact_notice",
            event_name=HOOK_EVENT_PRE_COMPACT,
            matcher="*",
            command="true",
            timeout_seconds=5.0,
            enabled=False,
            fail_mode=HOOK_FAIL_MODE_WARN,
            domain_scope="global",
            min_token_pct=65.0,
            trigger_stage="any",
            description="Optional PreCompact checkpoint/telemetry hook invoked before five-stage context compaction.",
        ),
        HookDefinition(
            hook_id="hook_on_stop_proof_check",
            event_name=HOOK_EVENT_ON_STOP,
            matcher="*",
            command="true",
            timeout_seconds=10.0,
            enabled=False,
            fail_mode=HOOK_FAIL_MODE_WARN,
            domain_scope="global",
            max_retry_loops=1,
            require_zero_exit=False,
            description="Optional OnStop verification hook executed before committing a final model reply.",
        ),
    )
