# Domains: [global, python, data_bejson, libraries_105]
"""
lib_bejson_modern_agent_context_bubble.py | Configures AI_Core BEJSON 105 Context Bubble, Core Necessity Instructions allotment, and built-in temper-disabled Modern Agent Profile | 10108 | 2026-11-23 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | 7e4a9b2c-1d83-4f65-9c12-8a3b6e5d4f10
"""
from __future__ import annotations

import logging
import sys
from pathlib import Path

from agent_core.primitives.lib_bejson_modern_agent_atomic_writer import atomic_replace_file_content
from typing import Any, Dict, Optional

from agent_core.lib_bejson_modern_agent_errors import (
    E_AGENT_PROVIDER_CAPABILITY_MISSING,
    AgentError,
)
from agent_core.primitives.lib_bejson_modern_agent_core_bootstrap import PROJECT_ROOT_PATH

VERSION = 10108
LOGGER = logging.getLogger("modern_agent.provider.context_bubble")

AI_CORE_DIRECTORY_PATH = PROJECT_ROOT_PATH / "lib" / "AI_Core"
AI_EXTENSIONS_DIRECTORY_PATH = PROJECT_ROOT_PATH / "lib" / "AI_Extensions"

DEFAULT_CONTEXT_DIRECTORY_PATH = PROJECT_ROOT_PATH / "data" / "context"
DEFAULT_PROFILES_DIRECTORY_PATH = PROJECT_ROOT_PATH / "data" / "profiles"
DEFAULT_CONFIG_DIRECTORY_PATH = PROJECT_ROOT_PATH / "config"

MODERN_AGENT_PROFILE_NAME = "Modern_Agent"
MODERN_AGENT_PROFILE_FILENAME = "modern_agent.105.bejson"
CORE_NECESSITY_ALLOTMENT_NAME = "core_necessity_instructions"
CORE_NECESSITY_FILENAME = "Core_Necessity_Instructions.md"

CORE_NECESSITY_DIRECTIVE = (
    "CORE NECESSITIES -- fundamental operational rules, tool semantics, workspace confinement, "
    "and fail-closed security constraints. Strict compliance required at all times."
)

DEFAULT_PERSISTENT_POLICY = (
    "# Modern Agent Persistent Policy\n\n"
    "- Operate strictly within authorized workspace boundaries.\n"
    "- Validate every tool invocation through Gatekeeper capability tokens.\n"
    "- Preserve BEJSON 105 structural integrity and record audit trails on every turn.\n"
    "- Never expose unmasked credentials, API keys, or secret environment variables.\n"
)

DEFAULT_CORE_NECESSITY_INSTRUCTIONS = (
    "# Modern Agent Core Necessity Instructions\n\n"
    "1. **Workspace Confinement**: Read, write, and execute only inside the declared workspace root. "
    "Reject any path traversal, symlink escape, or host root modification.\n"
    "2. **Gatekeeper & HMAC Authorization**: Every tool call must pass schema validation and "
    "single-use HMAC capability token verification before dispatch to ToolExecutor.\n"
    "3. **Process Containment**: Subprocesses run under ProcessSupervisor with bounded wall-clock "
    "timeouts, output byte caps, and clean process-group teardown.\n"
    "4. **Ground-Truth Verification**: Validate disk state, command exit codes, and file contents "
    "before reporting completion. Never fabricate paths, outputs, or test results.\n"
    "5. **Fail-Closed Discipline**: Abort and surface typed AgentError codes on malformed schemas, "
    "ambiguous permissions, or missing prerequisites.\n"
    "6. **BEJSON 105 Integrity**: Maintain Format 105 UUIDv4 headers, O(1) field-map lookups, "
    "and atomic writes for all persistent artifacts.\n"
)


def _ensure_vendor_paths() -> None:
    """Adds vendored AI_Core and AI_Extensions directories to sys.path when present."""
    for vendor_directory in (AI_CORE_DIRECTORY_PATH, AI_EXTENSIONS_DIRECTORY_PATH):
        if vendor_directory.is_dir() and str(vendor_directory) not in sys.path:
            sys.path.insert(0, str(vendor_directory))


def _import_ai_core_bubble_modules() -> Dict[str, Any]:
    """Imports AI_Core context bubble, allotment, and profile modules lazily."""
    _ensure_vendor_paths()
    try:
        import lib_bejson_AI_Core_bubble_allotments as allotments_module
        import lib_bejson_AI_Core_context_bubble as bubble_module
        import lib_bejson_AI_Core_profiles as profiles_module
    except ImportError as import_error:
        raise AgentError(
            f"AI_Core context bubble modules are not importable from {AI_CORE_DIRECTORY_PATH}: {import_error}",
            E_AGENT_PROVIDER_CAPABILITY_MISSING,
        ) from import_error

    compile_profile_fn = None
    try:
        from lib_bejson_AI_Extensions_profile_compiler import compiler_compile_profile
        compile_profile_fn = compiler_compile_profile
    except ImportError:
        LOGGER.debug("AI_Extensions compiler_compile_profile unavailable; using built-in profile renderer fallback.")

    return {
        "allotments": allotments_module,
        "bubble": bubble_module,
        "profiles": profiles_module,
        "compiler_fn": compile_profile_fn,
    }


def build_builtin_modern_agent_profile_document() -> Dict[str, Any]:
    """
    Constructs the canonical Format 105 AI_Profile_v3 document for Modern Agent
    with zero affective / temper extensions attached.
    """
    modules = _import_ai_core_bubble_modules()
    profiles_module = modules["profiles"]

    profile_document = profiles_module.ai_profiles_create(
        name=MODERN_AGENT_PROFILE_NAME,
        archetype="Autonomous_System_Executor",
        persona=(
            "Hardened, fail-closed terminal agent orchestrator enforcing workspace confinement, "
            "process containment, and HMAC capability token authorization."
        ),
        instruction=(
            "You are Modern Agent, an autonomous, security-hardened terminal execution assistant. "
            "Adhere strictly to workspace boundaries, enforce gatekeeper token verification, "
            "validate tool schemas, and execute commands deterministically with grounded verification."
        ),
        Active=True,
        Max_Response_Tokens=42000,
        Temperature=0.2,
        Thinking_Supported=True,
        Forbidden_Topics=[],
        Contextual_Knowledge=(
            "Role: Systems_Engineer. Specialties: Process_Supervision, Workspace_Confinement, "
            "Tool_Orchestration, BEJSON_105_Integrity. Ground all technical actions strictly in "
            "verified disk state and authorized workspace paths."
        ),
    )

    if not profiles_module.ai_profiles_validate(profile_document):
        problems = profiles_module.ai_profiles_problems(profile_document)
        raise AgentError(
            f"Built-in Modern Agent profile failed BEJSON 105 validation: {problems}",
            E_AGENT_PROVIDER_CAPABILITY_MISSING,
        )
    return profile_document


def ensure_builtin_modern_agent_profile(
    profiles_dir: Path = DEFAULT_PROFILES_DIRECTORY_PATH,
) -> Path:
    """
    Ensures data/profiles/modern_agent.105.bejson exists on disk and validates cleanly
    as AI_Profile_v3 with zero affective/temper extensions.
    """
    modules = _import_ai_core_bubble_modules()
    profiles_module = modules["profiles"]
    target_dir = Path(profiles_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    profile_path = target_dir / MODERN_AGENT_PROFILE_FILENAME

    if profile_path.is_file():
        try:
            existing_doc = profiles_module.ai_profiles_load(profile_path)
            if profiles_module.ai_profiles_validate(existing_doc):
                return profile_path
        except Exception as load_error:  # noqa: BLE001 - regenerate invalid/legacy profile cleanly
            LOGGER.warning("Existing Modern Agent profile invalid (%s); regenerating.", load_error)

    profile_doc = build_builtin_modern_agent_profile_document()
    profiles_module.ai_profiles_save(profile_doc, profile_path)
    return profile_path


def compile_modern_agent_profile(
    profile_doc: Optional[Dict[str, Any]] = None,
    profiles_dir: Path = DEFAULT_PROFILES_DIRECTORY_PATH,
) -> str:
    """
    Compiles Modern Agent's Format 105 AI_Profile_v3 profile into a system instruction payload.
    """
    modules = _import_ai_core_bubble_modules()
    profiles_module = modules["profiles"]
    compile_profile_fn = modules["compiler_fn"]

    if profile_doc is None:
        profile_path = Path(profiles_dir) / MODERN_AGENT_PROFILE_FILENAME
        if profile_path.is_file():
            try:
                loaded_doc = profiles_module.ai_profiles_load(profile_path)
                if profiles_module.ai_profiles_validate(loaded_doc):
                    profile_doc = loaded_doc
            except Exception as load_error:  # noqa: BLE001
                LOGGER.warning("Failed loading profile from %s (%s); using built-in.", profile_path, load_error)
        if profile_doc is None:
            profile_doc = build_builtin_modern_agent_profile_document()

    if compile_profile_fn is not None:
        return str(compile_profile_fn(profile_doc)).strip()

    profile_row = profiles_module.ai_profiles_row(profile_doc)
    fallback_sections = [
        f"Name: {profile_row.get('Name', MODERN_AGENT_PROFILE_NAME)} ({profile_row.get('Archetype', '')})",
        f"Persona: {profile_row.get('Persona', '')}",
        f"System Instruction: {profile_row.get('System_Instruction', '')}",
    ]
    return "\n\n".join(section for section in fallback_sections if section).strip()


def build_core_necessity_instructions(bubble_ctx: Any) -> str:
    """
    Allotment builder for `core_necessity_instructions`.
    Checks extras override first, then Core_Necessity_Instructions.md in context_dir/config_dir,
    and falls back to DEFAULT_CORE_NECESSITY_INSTRUCTIONS.
    """
    char_limit = max(1, int(getattr(bubble_ctx, "budget_chars", 8192))) + 1024
    extras = getattr(bubble_ctx, "extras", None) or {}
    explicit_text = extras.get(CORE_NECESSITY_ALLOTMENT_NAME)
    if isinstance(explicit_text, str) and explicit_text.strip():
        return explicit_text.strip()[:char_limit]

    context_dir = Path(getattr(bubble_ctx, "context_dir", DEFAULT_CONTEXT_DIRECTORY_PATH))
    config_dir = Path(getattr(bubble_ctx, "config_dir", DEFAULT_CONFIG_DIRECTORY_PATH))
    for candidate_path in (context_dir / CORE_NECESSITY_FILENAME, config_dir / CORE_NECESSITY_FILENAME):
        if candidate_path.is_file():
            try:
                content = candidate_path.read_text(encoding="utf-8", errors="replace").strip()
                if content:
                    return content[:char_limit]
            except OSError as read_error:
                LOGGER.warning("Core necessity instructions unreadable at %s: %s", candidate_path, read_error)

    return DEFAULT_CORE_NECESSITY_INSTRUCTIONS.strip()[:char_limit]


def make_modern_agent_profile_builder(
    profiles_dir: Path = DEFAULT_PROFILES_DIRECTORY_PATH,
) -> Any:
    """
    Creates the `profile` allotment builder that resolves:
    1. Explicit `profile_instruction` string in extras
    2. Explicit `profile_doc` or `profile_path` in extras
    3. Built-in Modern Agent Profile (Format 105, temper disabled)
    """
    resolved_profiles_dir = Path(profiles_dir)

    def build_modern_agent_profile_allotment(bubble_ctx: Any) -> str:
        char_limit = max(1, int(getattr(bubble_ctx, "budget_chars", 8192))) + 1024
        extras = getattr(bubble_ctx, "extras", None) or {}

        explicit_instruction = extras.get("profile_instruction")
        if isinstance(explicit_instruction, str) and explicit_instruction.strip():
            return explicit_instruction.strip()[:char_limit]

        explicit_doc = extras.get("profile_doc")
        if isinstance(explicit_doc, dict):
            return compile_modern_agent_profile(
                profile_doc=explicit_doc,
                profiles_dir=resolved_profiles_dir,
            )[:char_limit]

        explicit_path = extras.get("profile_path")
        if explicit_path:
            modules = _import_ai_core_bubble_modules()
            loaded_doc = modules["profiles"].ai_profiles_load(Path(explicit_path))
            return compile_modern_agent_profile(
                profile_doc=loaded_doc,
                profiles_dir=resolved_profiles_dir,
            )[:char_limit]

        return compile_modern_agent_profile(profiles_dir=resolved_profiles_dir)[:char_limit]

    return build_modern_agent_profile_allotment


def setup_modern_agent_context_bubble(
    context_dir: Path = DEFAULT_CONTEXT_DIRECTORY_PATH,
    config_dir: Path = DEFAULT_CONFIG_DIRECTORY_PATH,
    profiles_dir: Path = DEFAULT_PROFILES_DIRECTORY_PATH,
    rebuild_interval: int = 5,
) -> Dict[str, Path]:
    """
    Initializes Modern Agent's Context Bubble directories, built-in temper-disabled profile,
    Core Necessity Instructions file, and registers all 7 allotments (<= BUBBLE_MAX_ALLOTMENTS=12).
    """
    modules = _import_ai_core_bubble_modules()
    allotments_module = modules["allotments"]
    bubble_module = modules["bubble"]

    resolved_context_dir = Path(context_dir)
    resolved_config_dir = Path(config_dir)
    resolved_profiles_dir = Path(profiles_dir)

    resolved_context_dir.mkdir(parents=True, exist_ok=True)
    resolved_config_dir.mkdir(parents=True, exist_ok=True)
    resolved_profiles_dir.mkdir(parents=True, exist_ok=True)

    # 1. Materialize built-in Modern Agent profile (temper disabled)
    profile_path = ensure_builtin_modern_agent_profile(resolved_profiles_dir)

    # 2. Materialize Core Necessity Instructions markdown if absent
    core_necessities_path = resolved_context_dir / CORE_NECESSITY_FILENAME
    if not core_necessities_path.is_file():
        atomic_replace_file_content(core_necessities_path, DEFAULT_CORE_NECESSITY_INSTRUCTIONS.encode("utf-8"))

    # 3. Register standard AI_Core allotments + Modern Agent core_necessity_instructions & built-in profile
    allotments_module.register_builtin_allotments()
    bubble_module.ai_bubble_register_allotment(
        CORE_NECESSITY_ALLOTMENT_NAME,
        build_core_necessity_instructions,
        label="Core Necessity Instructions",
        rank=7,
        pct=15.0,
        directive=CORE_NECESSITY_DIRECTIVE,
    )
    bubble_module.ai_bubble_register_allotment(
        "profile",
        make_modern_agent_profile_builder(resolved_profiles_dir),
        label="Modern Agent Profile",
        rank=2,
        pct=20.0,
        directive=allotments_module.DIRECTIVES["profile"],
    )

    # 4. Initialize context_bubble.105a.bejson and Persistent_Policy.md
    bubble_paths = bubble_module.ai_bubble_init(
        context_dir=resolved_context_dir,
        config_dir=resolved_config_dir,
        policy_text=DEFAULT_PERSISTENT_POLICY,
        default_interval=rebuild_interval,
    )

    return {
        "config": Path(bubble_paths["config"]),
        "policy": Path(bubble_paths["policy"]),
        "core_necessities": core_necessities_path,
        "profile": profile_path,
    }
