# Domains: [global, python, bejson105, libraries_105]
"""
lib_bejson_modern_agent_constants.py | Centralized constants, defaults, and configuration gate discriminators | 10110 | 2026-12-18 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | 9b273a74-5c39-4ee5-84aa-8a8a37cf8470
"""
from dataclasses import dataclass
from typing import Dict, FrozenSet, Optional, Tuple

VERSION = 10110
RELATIONAL_ID = "e56e2ad2-b2ed-454f-ba2a-3517ea8bd850"

# ==============================================================================
# SECTION 1: TIMEOUTS & TIMING INTERVALS
# ==============================================================================

DEFAULT_STREAM_DEADLINE_SECONDS = 300.0
DEFAULT_REQUEST_TIMEOUT_SECONDS = 30.0
DEFAULT_CIRCUIT_COOLDOWN_SECONDS = 10.0
DEFAULT_CONFIRMATION_TIMEOUT_SECONDS = 10.0
DEFAULT_COMMAND_TIMEOUT_SECONDS = 30.0
DEFAULT_LOCK_TIMEOUT_SECONDS = 10
DEFAULT_PROCESS_GRACE_PERIOD_SECONDS = 1.5
DEFAULT_PROCESS_GROUP_EMPTY_DEADLINE_SECONDS = 2.0
DEFAULT_OUTPUT_DRAIN_SECONDS = 2.0
DEFAULT_SNAPSHOT_POLL_SECONDS = 0.1
DEFAULT_EXIT_POLL_SECONDS = 0.02
DEFAULT_INITIAL_BACKOFF_SECONDS = 0.1
DEFAULT_MAX_BACKOFF_SECONDS = 5.0
DEFAULT_BACKOFF_JITTER_FACTOR = 0.25
DEFAULT_FREE_MODELS_TIMEOUT_SECONDS = 30.0
DEFAULT_FREE_MODELS_BACKOFF_SECONDS = 0.5
DEFAULT_FREE_MODELS_MAX_ATTEMPTS = 3

# ==============================================================================
# SECTION 2: BUFFER, SIZE, & PAYLOAD LIMITS
# ==============================================================================

DEFAULT_SHARD_ROW_CAP = 256
DEFAULT_PAYLOAD_INLINE_CAP_BYTES = 65536         # 64 KiB turn payload before blob spill
DEFAULT_PROBE_BYTE_CAP = 1048576                 # 1 MiB probe channel buffer cap
DEFAULT_STREAM_PINNED_CAP_BYTES = 262144         # 256 KiB for tool calls / metadata
DEFAULT_STREAM_NARRATIVE_CAP_BYTES = 2097152     # 2 MiB for model narrative text
DEFAULT_STREAM_LINE_CAP_BYTES = 1048576          # 1 MiB per stream line/frame
DEFAULT_ACTION_TAGS_MAX_PAYLOAD_BYTES = 262144   # 256 KiB per action tag payload
DEFAULT_PIPE_CHUNK_BYTES = 65536                 # 64 KiB pipe read chunk
DEFAULT_FREE_MODELS_MAX_RESPONSE_BYTES = 33554432  # 32 MiB response cap

# ==============================================================================
# SECTION 3: ITERATION & RETRY COUNTS
# ==============================================================================

DEFAULT_MAX_TOOL_ITERATIONS_PER_TURN = 16
DEFAULT_PROVIDER_MAX_RETRIES = 3
DEFAULT_CIRCUIT_FAILURE_THRESHOLD = 3
DEFAULT_AI_CORE_MAX_KEY_RETRIES = 2
DEFAULT_ACTION_TAGS_MAX_PER_RESPONSE = 16
DEFAULT_CONTEXT_BUBBLE_REBUILD_INTERVAL = 5

# ==============================================================================
# SECTION 4: NETWORKING & PROTOCOL IDENTIFIERS
# ==============================================================================

RETRYABLE_HTTP_STATUS_CODES: FrozenSet[int] = frozenset({408, 429, 500, 502, 503, 504})
DEFAULT_PROVIDER_AUTH_HEADER_NAME = "x-goog-api-key"
DEFAULT_PROVIDER_CREDENTIAL_KEY_REFERENCE = "GEMINI_KEY_1"
DEFAULT_PROVIDER_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
DEFAULT_PROVIDER_MODEL_NAME = "Gemini_3_8_Flash"
DEFAULT_PROVIDER_AI_CORE_PROVIDER = "geminirest"
DEFAULT_PROVIDER_TOOL_CHANNEL = "native"

# ==============================================================================
# SECTION 5: PROCESS & SECURITY INVARIANTS
# ==============================================================================

PR_SET_CHILD_SUBREAPER = 36
PROBE_SENTINEL_TOKEN_HEX_BYTES = 16              # 32 hex chars
DECISION_ID_HEX_BYTES = 12
CALL_ID_HEX_BYTES = 12
DEFAULT_LOG_LEVEL = "INFO"
DEFAULT_SANDBOX_BINARY = "bwrap"
DEFAULT_SHELL_EXECUTABLE = "bash"

VOLATILE_ENV_NAMES: FrozenSet[str] = frozenset({"_", "SHLVL", "OLDPWD"})
VOLATILE_ENV_PREFIX = "__AGENT_"

SENSITIVE_ENV_SUBSTRINGS: Tuple[str, ...] = (
    "KEY", "SECRET", "TOKEN", "PASSWORD", "PASSWD", "CREDENTIAL", "SECUREENV",
    "DEFINITIONS_FILE", "DATABASE_URL", "CONNECTION_STRING", "PAT", "AUTH",
    "OAUTH", "JWT", "BEARER", "COOKIE", "PRIVATE", "CERT",
)
SAFE_ENV_ALLOWLIST: FrozenSet[str] = frozenset({
    "PATH", "HOME", "LANG", "LC_ALL", "TERM", "TMPDIR", "USER", "LOGNAME", "SHELL",
})

READ_ONLY_SHELL_COMMANDS: FrozenSet[str] = frozenset({
    "ls", "cat", "head", "tail", "pwd", "echo", "true", "false",
    "stat", "wc", "uname", "whoami", "id", "date", "which",
})
DENIED_SHELL_EXECUTABLES: FrozenSet[str] = frozenset({
    "sudo", "su", "mkfs", "fdisk", "parted", "dd", "shutdown", "reboot",
    "halt", "poweroff", "mount", "umount", "insmod", "rmmod", "chroot",
})
DENIED_COMMAND_SUBSTRINGS: Tuple[str, ...] = (
    "rm -rf /",
    ":(){ :|:& };:",
    "secureenv_file.json",
    "/.env/secure",
)
SHELL_WRITE_OPERATORS: Tuple[str, ...] = (">", ">>", "| tee")

# ==============================================================================
# SECTION 6: CONFIGURATION GATES & FIELD DISCRIMINATORS
# ==============================================================================

GATE_DISCRIMINATOR_FIELD = "discriminator"

DISCRIMINATOR_SUBSYSTEM = "SUBSYSTEM"
DISCRIMINATOR_COMPONENT = "COMPONENT"
DISCRIMINATOR_SECURITY = "SECURITY"
DISCRIMINATOR_PROVIDER = "PROVIDER"
DISCRIMINATOR_STORAGE = "STORAGE"
DISCRIMINATOR_EXECUTION = "EXECUTION"

KNOWN_DISCRIMINATORS: FrozenSet[str] = frozenset({
    DISCRIMINATOR_SUBSYSTEM,
    DISCRIMINATOR_COMPONENT,
    DISCRIMINATOR_SECURITY,
    DISCRIMINATOR_PROVIDER,
    DISCRIMINATOR_STORAGE,
    DISCRIMINATOR_EXECUTION,
})


@dataclass(frozen=True)
class GateDescriptor:
    key: str
    discriminator: str
    default_enabled: bool
    description: str


GATE_REGISTRY: Dict[str, GateDescriptor] = {
    # --- SUBSYSTEM GATES (Master domain activators) ---
    "subsystem.storage.enabled": GateDescriptor(
        key="subsystem.storage.enabled",
        discriminator=DISCRIMINATOR_SUBSYSTEM,
        default_enabled=True,
        description="Master gate for the multi-shard storage subsystem.",
    ),
    "subsystem.process.enabled": GateDescriptor(
        key="subsystem.process.enabled",
        discriminator=DISCRIMINATOR_SUBSYSTEM,
        default_enabled=True,
        description="Master gate for the process supervision subsystem.",
    ),
    "subsystem.session.enabled": GateDescriptor(
        key="subsystem.session.enabled",
        discriminator=DISCRIMINATOR_SUBSYSTEM,
        default_enabled=True,
        description="Master gate for session management and state machine.",
    ),
    "subsystem.provider.enabled": GateDescriptor(
        key="subsystem.provider.enabled",
        discriminator=DISCRIMINATOR_SUBSYSTEM,
        default_enabled=True,
        description="Master gate for model provider and transport subsystem.",
    ),
    "subsystem.action.enabled": GateDescriptor(
        key="subsystem.action.enabled",
        discriminator=DISCRIMINATOR_SUBSYSTEM,
        default_enabled=True,
        description="Master gate for Gatekeeper and action execution subsystem.",
    ),
    "subsystem.event_loop.enabled": GateDescriptor(
        key="subsystem.event_loop.enabled",
        discriminator=DISCRIMINATOR_SUBSYSTEM,
        default_enabled=True,
        description="Master gate for the multi-session orchestrator event loop.",
    ),

    # --- COMPONENT GATES (Modular engine toggles) ---
    "component.storage.sanitizer.enabled": GateDescriptor(
        key="component.storage.sanitizer.enabled",
        discriminator=DISCRIMINATOR_COMPONENT,
        default_enabled=True,
        description="Gate for storage key/value string sanitizer.",
    ),
    "component.storage.row_digest.enabled": GateDescriptor(
        key="component.storage.row_digest.enabled",
        discriminator=DISCRIMINATOR_COMPONENT,
        default_enabled=True,
        description="Gate for BEJSON 105 row digest computation.",
    ),
    "component.storage.atomic_writer.enabled": GateDescriptor(
        key="component.storage.atomic_writer.enabled",
        discriminator=DISCRIMINATOR_COMPONENT,
        default_enabled=True,
        description="Gate for atomic tempfile replace writer.",
    ),
    "component.storage.path_lock.enabled": GateDescriptor(
        key="component.storage.path_lock.enabled",
        discriminator=DISCRIMINATOR_COMPONENT,
        default_enabled=True,
        description="Gate for coordinated two-tier path locking.",
    ),
    "component.storage.schema_registry.enabled": GateDescriptor(
        key="component.storage.schema_registry.enabled",
        discriminator=DISCRIMINATOR_COMPONENT,
        default_enabled=True,
        description="Gate for MFDB schema registry validation.",
    ),
    "component.storage.entity_documents.enabled": GateDescriptor(
        key="component.storage.entity_documents.enabled",
        discriminator=DISCRIMINATOR_COMPONENT,
        default_enabled=True,
        description="Gate for BEJSON entity document builder.",
    ),
    "component.storage.shard_store.enabled": GateDescriptor(
        key="component.storage.shard_store.enabled",
        discriminator=DISCRIMINATOR_COMPONENT,
        default_enabled=True,
        description="Gate for append-only session shard store.",
    ),
    "component.process.process_inspector.enabled": GateDescriptor(
        key="component.process.process_inspector.enabled",
        discriminator=DISCRIMINATOR_COMPONENT,
        default_enabled=True,
        description="Gate for POSIX /proc process inspector.",
    ),
    "component.process.probe_channel.enabled": GateDescriptor(
        key="component.process.probe_channel.enabled",
        discriminator=DISCRIMINATOR_COMPONENT,
        default_enabled=True,
        description="Gate for dedicated pipe shell state probe.",
    ),
    "component.process.process_recorder.enabled": GateDescriptor(
        key="component.process.process_recorder.enabled",
        discriminator=DISCRIMINATOR_COMPONENT,
        default_enabled=True,
        description="Gate for lifecycle process state recording.",
    ),
    "component.process.process_supervisor.enabled": GateDescriptor(
        key="component.process.process_supervisor.enabled",
        discriminator=DISCRIMINATOR_COMPONENT,
        default_enabled=True,
        description="Gate for process-group supervisor.",
    ),
    "component.session.state_machine.enabled": GateDescriptor(
        key="component.session.state_machine.enabled",
        discriminator=DISCRIMINATOR_COMPONENT,
        default_enabled=True,
        description="Gate for strict 15-state session lifecycle validator.",
    ),
    "component.session.audit_trail.enabled": GateDescriptor(
        key="component.session.audit_trail.enabled",
        discriminator=DISCRIMINATOR_COMPONENT,
        default_enabled=True,
        description="Gate for append-only audit trail logger.",
    ),
    "component.session.session_manager.enabled": GateDescriptor(
        key="component.session.session_manager.enabled",
        discriminator=DISCRIMINATOR_COMPONENT,
        default_enabled=True,
        description="Gate for session coordinator and context manager.",
    ),
    "component.session.reconciler.enabled": GateDescriptor(
        key="component.session.reconciler.enabled",
        discriminator=DISCRIMINATOR_COMPONENT,
        default_enabled=True,
        description="Gate for startup session and state reconciler.",
    ),
    "component.provider.credential_resolver.enabled": GateDescriptor(
        key="component.provider.credential_resolver.enabled",
        discriminator=DISCRIMINATOR_COMPONENT,
        default_enabled=True,
        description="Gate for secureenv credential resolver.",
    ),
    "component.provider.provider_transport.enabled": GateDescriptor(
        key="component.provider.provider_transport.enabled",
        discriminator=DISCRIMINATOR_COMPONENT,
        default_enabled=True,
        description="Gate for zero-SDK REST provider transport.",
    ),
    "component.action.capability_tokens.enabled": GateDescriptor(
        key="component.action.capability_tokens.enabled",
        discriminator=DISCRIMINATOR_COMPONENT,
        default_enabled=True,
        description="Gate for HMAC-SHA256 capability tokens.",
    ),
    "component.action.confirmation_dispatcher.enabled": GateDescriptor(
        key="component.action.confirmation_dispatcher.enabled",
        discriminator=DISCRIMINATOR_COMPONENT,
        default_enabled=True,
        description="Gate for user confirmation dispatcher.",
    ),
    "component.action.gatekeeper.enabled": GateDescriptor(
        key="component.action.gatekeeper.enabled",
        discriminator=DISCRIMINATOR_COMPONENT,
        default_enabled=True,
        description="Gate for security gatekeeper and risk classifier.",
    ),
    "component.action.containment.enabled": GateDescriptor(
        key="component.action.containment.enabled",
        discriminator=DISCRIMINATOR_COMPONENT,
        default_enabled=True,
        description="Gate for subprocess containment and env scrubbing.",
    ),
    "component.action.tool_executor.enabled": GateDescriptor(
        key="component.action.tool_executor.enabled",
        discriminator=DISCRIMINATOR_COMPONENT,
        default_enabled=True,
        description="Gate for tool executor.",
    ),
    "component.event_loop.orchestrator.enabled": GateDescriptor(
        key="component.event_loop.orchestrator.enabled",
        discriminator=DISCRIMINATOR_COMPONENT,
        default_enabled=True,
        description="Gate for multi-session orchestrator.",
    ),

    # --- SECURITY GATES (Sandbox, containment, and boundary enforcement) ---
    "containment_require_namespace_sandbox": GateDescriptor(
        key="containment_require_namespace_sandbox",
        discriminator=DISCRIMINATOR_SECURITY,
        default_enabled=False,
        description="Gate requiring external namespace sandbox (e.g. bwrap) before execution.",
    ),
    "process_escapee_sweep_enabled": GateDescriptor(
        key="process_escapee_sweep_enabled",
        discriminator=DISCRIMINATOR_SECURITY,
        default_enabled=True,
        description="Gate for sweeping surviving process descendants across process groups.",
    ),
    "process_subreaper_enabled": GateDescriptor(
        key="process_subreaper_enabled",
        discriminator=DISCRIMINATOR_SECURITY,
        default_enabled=False,
        description="Gate for requesting PR_SET_CHILD_SUBREAPER orphan containment.",
    ),
    "gate.security.path_confinement_enabled": GateDescriptor(
        key="gate.security.path_confinement_enabled",
        discriminator=DISCRIMINATOR_SECURITY,
        default_enabled=True,
        description="Gate for strict workspace directory path confinement and symlink resolution.",
    ),
    "gate.security.denied_commands_guard_enabled": GateDescriptor(
        key="gate.security.denied_commands_guard_enabled",
        discriminator=DISCRIMINATOR_SECURITY,
        default_enabled=True,
        description="Gate blocking denied shell executables and destructive command substrings.",
    ),
    "gate.security.env_scrubbing_enabled": GateDescriptor(
        key="gate.security.env_scrubbing_enabled",
        discriminator=DISCRIMINATOR_SECURITY,
        default_enabled=True,
        description="Gate scrubbing sensitive credentials from subprocess environment variables.",
    ),

    # --- PROVIDER GATES (Network channels, key rotation, and model discovery) ---
    "provider_action_tags_enabled": GateDescriptor(
        key="provider_action_tags_enabled",
        discriminator=DISCRIMINATOR_PROVIDER,
        default_enabled=False,
        description="Gate for strict XML action-tag tokenizer fallback channel.",
    ),
    "provider_ai_core_use_key_rotation": GateDescriptor(
        key="provider_ai_core_use_key_rotation",
        discriminator=DISCRIMINATOR_PROVIDER,
        default_enabled=True,
        description="Gate for rotating AI_Core API credentials on 429/401/403 errors.",
    ),
    "gate.provider.circuit_breaker_enabled": GateDescriptor(
        key="gate.provider.circuit_breaker_enabled",
        discriminator=DISCRIMINATOR_PROVIDER,
        default_enabled=True,
        description="Gate tripping circuit breaker after repeated provider failures.",
    ),
    "gate.provider.query_leak_guard_enabled": GateDescriptor(
        key="gate.provider.query_leak_guard_enabled",
        discriminator=DISCRIMINATOR_PROVIDER,
        default_enabled=True,
        description="Gate rejecting any request URL containing auth tokens in query parameters.",
    ),
    "gate.provider.free_models_pull_enabled": GateDescriptor(
        key="gate.provider.free_models_pull_enabled",
        discriminator=DISCRIMINATOR_PROVIDER,
        default_enabled=True,
        description="Gate allowing retrieval and caching of free OpenRouter model catalog.",
    ),
    "gate.provider.context_bubble_enabled": GateDescriptor(
        key="gate.provider.context_bubble_enabled",
        discriminator=DISCRIMINATOR_PROVIDER,
        default_enabled=True,
        description="Gate enabling AI_Core BEJSON 105 Context Bubble with Core Necessity Instructions and built-in temper-disabled profile.",
    ),

    # --- STORAGE GATES (Persistence invariants, sealing, and locking) ---
    "gate.storage.payload_blob_spill_enabled": GateDescriptor(
        key="gate.storage.payload_blob_spill_enabled",
        discriminator=DISCRIMINATOR_STORAGE,
        default_enabled=True,
        description="Gate spilling oversized turn payloads to content-addressed blob storage.",
    ),
    "gate.storage.shard_sealing_enabled": GateDescriptor(
        key="gate.storage.shard_sealing_enabled",
        discriminator=DISCRIMINATOR_STORAGE,
        default_enabled=True,
        description="Gate sealing shards and calculating SHA-256 hash chains at row cap.",
    ),
    "gate.storage.two_tier_locking_enabled": GateDescriptor(
        key="gate.storage.two_tier_locking_enabled",
        discriminator=DISCRIMINATOR_STORAGE,
        default_enabled=True,
        description="Gate enforcing async lock + ResilientPIDLock two-tier synchronization.",
    ),
    "gate.storage.three_tier_memory_enabled": GateDescriptor(
        key="gate.storage.three_tier_memory_enabled",
        discriminator=DISCRIMINATOR_STORAGE,
        default_enabled=True,
        description="Gate enabling Three-Tier Skeptical Memory pointer index and system preamble injection.",
    ),
    "gate.storage.memory_idle_consolidation_enabled": GateDescriptor(
        key="gate.storage.memory_idle_consolidation_enabled",
        discriminator=DISCRIMINATOR_STORAGE,
        default_enabled=True,
        description="Gate enabling /memory dream idle consolidation, deduplication, and stale-path pruning.",
    ),
    "gate.registry.local_only_default": GateDescriptor(
        key="gate.registry.local_only_default",
        discriminator=DISCRIMINATOR_STORAGE,
        default_enabled=True,
        description="Gate keeping registration and registry logging local inside data/registry/ by default across devices.",
    ),
    "gate.registry.external_sync_enabled": GateDescriptor(
        key="gate.registry.external_sync_enabled",
        discriminator=DISCRIMINATOR_STORAGE,
        default_enabled=False,
        description="Opt-in gate allowing --register to forward to external PROJECT_CHUNKER/PROJECT_INDEX_ROOT registries.",
    ),

    # --- EXECUTION GATES (Event loop bounds and signal handling) ---
    "gate.execution.signal_handlers_enabled": GateDescriptor(
        key="gate.execution.signal_handlers_enabled",
        discriminator=DISCRIMINATOR_EXECUTION,
        default_enabled=False,
        description="Gate installing OS signal handlers for graceful event loop termination.",
    ),
    "gate.execution.tool_loop_bound_enforced": GateDescriptor(
        key="gate.execution.tool_loop_bound_enforced",
        discriminator=DISCRIMINATOR_EXECUTION,
        default_enabled=True,
        description="Gate enforcing maximum tool loop iteration depth per turn.",
    ),
    "gate.execution.loop_detector_enabled": GateDescriptor(
        key="gate.execution.loop_detector_enabled",
        discriminator=DISCRIMINATOR_EXECUTION,
        default_enabled=True,
        description="Gate enabling rolling SHA-256 LoopDetector (repeat, oscillation, error streak) during turns.",
    ),
    "gate.execution.concurrent_read_batching_enabled": GateDescriptor(
        key="gate.execution.concurrent_read_batching_enabled",
        discriminator=DISCRIMINATOR_EXECUTION,
        default_enabled=True,
        description="Gate enabling concurrent asyncio.gather() batching for contiguous read-only tool calls.",
    ),
    "gate.hud.chat_expand_toggle_enabled": GateDescriptor(
        key="gate.hud.chat_expand_toggle_enabled",
        discriminator=DISCRIMINATOR_COMPONENT,
        default_enabled=True,
        description="Gate enabling the E letter toggle for collapsed vs expanded responses in Direct Chat.",
    ),
    "gate.hud.chat_exec_cmd_row_enabled": GateDescriptor(
        key="gate.hud.chat_exec_cmd_row_enabled",
        discriminator=DISCRIMINATOR_COMPONENT,
        default_enabled=True,
        description="Gate enabling the dedicated Exec command status row in Direct Chat.",
    ),
}


def get_gate_descriptor(gate_key: str) -> Optional[GateDescriptor]:
    """Retrieve GateDescriptor metadata for a gate key, or None if uncatalogued."""
    return GATE_REGISTRY.get(gate_key)


def get_gates_by_discriminator(discriminator: str) -> Dict[str, GateDescriptor]:
    """Filter all registered gates matching the given discriminator category."""
    if discriminator not in KNOWN_DISCRIMINATORS:
        raise ValueError(f"Unknown discriminator {discriminator!r}; must be one of {sorted(KNOWN_DISCRIMINATORS)}")
    return {k: v for k, v in GATE_REGISTRY.items() if v.discriminator == discriminator}

# ==============================================================================
# SECTION 7: TIER 7 HUD (Rev 4)
# ==============================================================================

PROJECT_VERSION = "10110"                  # single source for HUD version tag; repo sync PR 4 (D8)

HUD_MOBILE_MAX_COLS = 57
HUD_SUBMENU_FRAME_COLS = 57                # 57-col unified mobile TUI frame
HUD_SUBMENU_MIN_FRAME_COLS = 30
HUD_SUBMENU_MAX_COLS = 57
HUD_CLI_MAX_COLS = 49

HUD_DESKTOP_MIN_COLS = 80
HUD_DESKTOP_WIDE_COLS = 120
HUD_DESKTOP_TEXTUAL_MIN_COLS = 100
HUD_DESKTOP_MIN_ROWS = 12                  # M12: DECSTBM health_check requires rows >= 12
HUD_TEXTUAL_MIN_VERSION = "8.0.0"          # floor; recommended pin textual==8.2.8 (PyPI-verified June 2026; run_async(inline=False))

HUD_MAX_REFRESH_HZ = 10                    # clamp: min(int(config), HUD_MAX_REFRESH_HZ)
HUD_MIN_FRAME_INTERVAL_SEC = 1.0 / HUD_MAX_REFRESH_HZ
HUD_EVENT_QUEUE_MAXSIZE = 1024
HUD_TRANSCRIPT_RING_MAX_ITEMS = 500
HUD_TOOL_TIMELINE_MAX_ITEMS = 64
HUD_LOG_RING_MAX_ITEMS = 200
HUD_CONTEXT_BAR_SEGMENTS = 15
HUD_REPLAY_PAYLOAD_MAX_BYTES = 8192

HUD_CONFIRM_RESULT_APPROVED = "APPROVED"   # exact PolicyConfirmationDispatcher tokens
HUD_CONFIRM_RESULT_DECLINED = "DECLINED"
HUD_CONFIRM_RESULT_TIMEOUT = "TIMEOUT"
HUD_CONFIRM_ARMING_DELAY_SEC = 0.350
HUD_CONFIRM_NONCE_HEX_LEN = 3
HUD_CONFIRM_GUARD_MARGIN_SEC = 0.5         # bridge guard = dispatcher timeout + margin (H6)

HUD_ESC_SEQUENCE_WINDOW_SEC = 0.050        # M9: bare Esc vs Alt+M disambiguation
HUD_DOUBLE_INTERRUPT_WINDOW_SEC = 1.5      # D12: double Ctrl+C while IDLE exits

HUD_ACCENT_HEX = "#DE2626"
HUD_ACCENT_RGB = (222, 38, 38)

HUD_VIEWPORT_AUTO = "auto"
HUD_VIEWPORT_MOBILE = "mobile"
HUD_VIEWPORT_DESKTOP = "desktop"
HUD_VIEWPORT_DESKTOP_TEXTUAL = "desktop-textual"
HUD_VIEWPORT_HEADLESS = "headless"
HUD_ALTSCREEN_DEFAULT = "default"
HUD_ALTSCREEN_ALWAYS = "always"
HUD_ALTSCREEN_NEVER = "never"

# Non-rebindable safety actions (M9: extended; cbreak delivers \x04 for Ctrl+D, not EOF)
HUD_PROTECTED_KEYBIND_IDS = frozenset({
    "cli.exit", "cli.escape", "cli.enter", "cli.eof",
    "cli.interrupt", "cli.tool_timeline", "cli.viewport_mobile",
})

# state -> (mobile_badge, desktop_badge, osc_prefix) — all 15 AGENT_STATE_*
HUD_STATE_DISPLAY_MAP = {
    "UNINITIALIZED": ("INIT", "initializing", "INIT"),
    "IDLE": ("IDLE", "idle", "READY"),
    "USER_PROMPT_INGESTED": ("INGEST", "ingesting", "BUSY"),
    "DISPATCHING_PROVIDER": ("SEND", "dispatching", "THINK"),
    "STREAMING_RESPONSE": ("STREAM", "streaming", "THINK"),
    "ANALYZING_ACTION": ("PARSE", "analyzing", "WORK"),
    "AWAITING_CONFIRMATION": ("GATE!", "CONFIRM REQ", "ACTION"),
    "RECORDING_INTENT": ("AUDIT", "audit-intent", "WORK"),
    "EXECUTING_SUBPROCESS": ("TOOL", "tool-exec", "TOOL"),
    "OUTCOME_RECORDED": ("RECORD", "recorded", "WORK"),
    "COMMITTING_TURN_TRANSACTION": ("COMMIT", "committing", "WORK"),
    "CANCELLING": ("CANCEL", "cancelling", "STOP"),
    "RECOVERING_ERROR": ("ERROR", "recovering", "ERR"),
    "TERMINATING": ("STOPNG", "terminating", "STOP"),
    "TERMINATED": ("EXIT", "terminated", "EXIT"),
}
