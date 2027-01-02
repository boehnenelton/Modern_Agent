# Domains: [global, python, bejson105, libraries_105]
"""
lib_bejson_modern_agent_interfaces.py | Abstract interfaces for every Phase 1 storage component; callers depend on these, never on concrete classes | 10102 | 2026-11-10 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | b1af475a-9da4-49e6-8991-9037523c1dd5
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Any, AsyncContextManager, List, Sequence, Awaitable, Callable, Set, Tuple, Optional

VERSION = 10102



@dataclass(frozen=True)
class EngineHealthReport:
    healthy: bool
    engine_name: str
    reason_text: str = ""
    capabilities: Tuple[str, ...] = ()


class EngineLifecycleMixin:
    """Optional lifecycle mixin for drop-in engines supporting preflight health checks and swap teardown."""

    def health_check(self) -> EngineHealthReport:
        return EngineHealthReport(healthy=True, engine_name=type(self).__name__)

    def capabilities(self) -> Tuple[str, ...]:
        return ()

    async def close(self) -> None:
        return None


class SanitizerInterface(ABC):
    @abstractmethod
    def sanitize_value(self, raw_value: Any) -> Any: ...

    @abstractmethod
    def sanitize_row(self, row_values: list) -> list: ...


class RowDigestInterface(ABC):
    @abstractmethod
    def compute_row_digest(self, record_uuid: str, row_values_excluding_digest: Sequence) -> str: ...


class AtomicWriterInterface(ABC):
    @abstractmethod
    def replace_content(self, destination_file_path: Path, serialized_document_bytes: bytes) -> None: ...

    @abstractmethod
    def write_document(self, destination_file_path: Path, document: dict) -> None: ...


class PathLockInterface(ABC):
    @abstractmethod
    def lock(self, target_resource_path: Path, timeout_seconds: int = 10) -> AsyncContextManager: ...


class SchemaRegistryInterface(ABC):
    @abstractmethod
    def entity_names(self) -> List[str]: ...

    @abstractmethod
    def entity_kind(self, entity_name: str) -> str: ...

    @abstractmethod
    def entity_prefix(self, entity_name: str) -> str: ...

    @abstractmethod
    def shard_kind(self, entity_name: str) -> str: ...

    @abstractmethod
    def entity_for_shard_kind(self, shard_kind: str) -> str: ...

    @abstractmethod
    def fields(self, entity_name: str) -> List[dict]: ...

    @abstractmethod
    def column(self, entity_name: str, name_suffix: str) -> str: ...


class EntityDocumentsInterface(ABC):
    @abstractmethod
    def build_entity_document(self, registry: SchemaRegistryInterface, entity_name: str, **custom_headers) -> dict: ...

    @abstractmethod
    def append_row(self, document: dict, values_without_uuid_and_digest: list) -> str: ...

    @abstractmethod
    def refresh_row_digest(self, document: dict, row: list) -> None: ...

    @abstractmethod
    def verify_document(self, document: dict) -> None: ...


class ShardStoreInterface(ABC):
    @abstractmethod
    async def append(self, session_uuid: str, shard_kind: str, values_without_uuid_and_digest: list) -> str: ...

    @abstractmethod
    def load_shards(self, session_uuid: str, shard_kind: str) -> List[dict]: ...

    @abstractmethod
    def verify_chain(self, session_uuid: str, shard_kind: str) -> None: ...

    @abstractmethod
    def write_blob(self, blob_directory_path: Path, payload_bytes: bytes) -> str: ...


# ---------------------------------------------------------------------------
# Tier 2: process supervision contracts
# ---------------------------------------------------------------------------
from dataclasses import dataclass, field  # noqa: E402
from typing import Mapping, Optional  # noqa: E402

PROCESS_STATE_SPAWNING = "SPAWNING"
PROCESS_STATE_RUNNING = "RUNNING"
PROCESS_STATE_TERMINATING = "TERMINATING"
PROCESS_STATE_KILLING = "KILLING"
PROCESS_STATE_REAPED = "REAPED"
PROCESS_STATE_FAILED = "FAILED"
PROCESS_STATE_ORPHAN_SWEPT = "ORPHAN_SWEPT"
PROCESS_STATE_UNKNOWN_AFTER_CRASH = "UNKNOWN_AFTER_CRASH"


@dataclass(frozen=True)
class ProcessIdentity:
    """pid plus kernel start time; the pair defeats PID reuse."""
    process_id: int
    start_ticks: int


@dataclass(frozen=True)
class ProbeState:
    """Shell state captured on the probe channel after a command finished."""
    captured: bool
    exit_code: Optional[int] = None
    working_directory_path: Optional[str] = None
    environment: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class ProcessRequest:
    command_text: str
    working_directory_path: Path
    environment: Mapping[str, str]
    timeout_seconds: float = 60.0
    session_uuid: str = ""
    intent_uuid: str = ""
    reap_group_on_exit: bool = True
    capture_limit_bytes: int = 1048576


@dataclass(frozen=True)
class ProcessResult:
    exit_code: int
    stdout_bytes: bytes
    stderr_bytes: bytes
    output_truncated: bool
    timed_out: bool
    probe_state: ProbeState
    identity: Optional[ProcessIdentity]
    escapees_swept: int = 0
    warning_codes: tuple = ()


class ProcessInspectorInterface(ABC):
    @abstractmethod
    def identity_of(self, process_id: int) -> Optional[ProcessIdentity]: ...

    @abstractmethod
    def snapshot_descendants(self, root_process_id: int) -> tuple:
        """Return (list[ProcessIdentity], verified_flag); verified False when /proc is unreadable."""

    @abstractmethod
    def live_group_members(self, process_group_id: int) -> Optional[List[int]]:
        """Non-zombie pids in the group, or None when /proc cannot answer."""


class ProbeHandleInterface(ABC):
    argv_tail: list
    pass_fds: tuple

    @abstractmethod
    def close_child_end(self) -> None: ...

    @abstractmethod
    async def collect(self, wait_seconds: float) -> ProbeState: ...

    @abstractmethod
    def close(self) -> None: ...


class ProbeChannelInterface(ABC):
    @abstractmethod
    def open(self, command_text: str) -> ProbeHandleInterface: ...


class ProcessRecorderInterface(ABC):
    @abstractmethod
    async def record(self, request: ProcessRequest, lifecycle_state: str,
                     process_group_id: int, identity: Optional[ProcessIdentity]) -> None: ...


class ProcessSupervisorInterface(ABC):
    @abstractmethod
    async def run(self, request: ProcessRequest) -> ProcessResult: ...


# ---------------------------------------------------------------------------
# Tier 3: Session, Turn Graph, and State Machine contracts
# ---------------------------------------------------------------------------
import types  # noqa: E402

AGENT_STATE_UNINITIALIZED = "UNINITIALIZED"
AGENT_STATE_IDLE = "IDLE"
AGENT_STATE_USER_PROMPT_INGESTED = "USER_PROMPT_INGESTED"
AGENT_STATE_DISPATCHING_PROVIDER = "DISPATCHING_PROVIDER"
AGENT_STATE_STREAMING_RESPONSE = "STREAMING_RESPONSE"
AGENT_STATE_ANALYZING_ACTION = "ANALYZING_ACTION"
AGENT_STATE_AWAITING_CONFIRMATION = "AWAITING_CONFIRMATION"
AGENT_STATE_RECORDING_INTENT = "RECORDING_INTENT"
AGENT_STATE_EXECUTING_SUBPROCESS = "EXECUTING_SUBPROCESS"
AGENT_STATE_OUTCOME_RECORDED = "OUTCOME_RECORDED"
AGENT_STATE_COMMITTING_TURN_TRANSACTION = "COMMITTING_TURN_TRANSACTION"
AGENT_STATE_CANCELLING = "CANCELLING"
AGENT_STATE_RECOVERING_ERROR = "RECOVERING_ERROR"
AGENT_STATE_TERMINATING = "TERMINATING"
AGENT_STATE_TERMINATED = "TERMINATED"

STATE_TRANSITION_MAP = {
    AGENT_STATE_UNINITIALIZED: {AGENT_STATE_IDLE},
    AGENT_STATE_IDLE: {AGENT_STATE_USER_PROMPT_INGESTED, AGENT_STATE_TERMINATING},
    AGENT_STATE_USER_PROMPT_INGESTED: {AGENT_STATE_DISPATCHING_PROVIDER, AGENT_STATE_CANCELLING, AGENT_STATE_RECOVERING_ERROR},
    AGENT_STATE_DISPATCHING_PROVIDER: {AGENT_STATE_STREAMING_RESPONSE, AGENT_STATE_CANCELLING, AGENT_STATE_RECOVERING_ERROR},
    AGENT_STATE_STREAMING_RESPONSE: {AGENT_STATE_ANALYZING_ACTION, AGENT_STATE_CANCELLING, AGENT_STATE_RECOVERING_ERROR},
    AGENT_STATE_ANALYZING_ACTION: {AGENT_STATE_COMMITTING_TURN_TRANSACTION, AGENT_STATE_AWAITING_CONFIRMATION, AGENT_STATE_RECORDING_INTENT,
                                   AGENT_STATE_CANCELLING, AGENT_STATE_RECOVERING_ERROR},
    AGENT_STATE_AWAITING_CONFIRMATION: {AGENT_STATE_RECORDING_INTENT, AGENT_STATE_COMMITTING_TURN_TRANSACTION, AGENT_STATE_ANALYZING_ACTION,
                                        AGENT_STATE_CANCELLING, AGENT_STATE_RECOVERING_ERROR},
    AGENT_STATE_RECORDING_INTENT: {AGENT_STATE_EXECUTING_SUBPROCESS, AGENT_STATE_CANCELLING, AGENT_STATE_RECOVERING_ERROR},
    AGENT_STATE_EXECUTING_SUBPROCESS: {AGENT_STATE_OUTCOME_RECORDED, AGENT_STATE_CANCELLING, AGENT_STATE_RECOVERING_ERROR},
    AGENT_STATE_OUTCOME_RECORDED: {AGENT_STATE_COMMITTING_TURN_TRANSACTION, AGENT_STATE_ANALYZING_ACTION,
                                   AGENT_STATE_CANCELLING, AGENT_STATE_RECOVERING_ERROR},
    AGENT_STATE_COMMITTING_TURN_TRANSACTION: {AGENT_STATE_IDLE, AGENT_STATE_DISPATCHING_PROVIDER, AGENT_STATE_CANCELLING,
                                              AGENT_STATE_RECOVERING_ERROR},
    AGENT_STATE_CANCELLING: {AGENT_STATE_IDLE, AGENT_STATE_TERMINATING},
    AGENT_STATE_RECOVERING_ERROR: {AGENT_STATE_IDLE, AGENT_STATE_TERMINATING},
    AGENT_STATE_TERMINATING: {AGENT_STATE_TERMINATED},
    AGENT_STATE_TERMINATED: set(),
}

AUDIT_PHASE_INTENT = "INTENT"
AUDIT_PHASE_COMPLETED = "COMPLETED"
AUDIT_PHASE_UNKNOWN = "UNKNOWN"

SIDE_EFFECT_NONE = "NONE"
SIDE_EFFECT_READ_ONLY = "READ_ONLY"
SIDE_EFFECT_MUTATING = "MUTATING"
SIDE_EFFECT_UNKNOWN = "UNKNOWN"


@dataclass(frozen=True)
class SessionStateContext:
    session_uuid: str
    working_directory_path: Path
    environment_variable_map: Mapping[str, str]
    active_turn_uuid: str
    context_version: int
    state_enum: str
    owner_pid: int
    owner_start_ticks: int
    head_turn_uuid: str = ""

    def __post_init__(self):
        # Enforce read-only mapping proxy over environment dict
        if not isinstance(self.environment_variable_map, types.MappingProxyType):
            object.__setattr__(
                self, "environment_variable_map", types.MappingProxyType(dict(self.environment_variable_map))
            )

    @property
    def expected_version(self) -> int:
        return self.context_version

    @property
    def environment(self) -> dict:
        return dict(self.environment_variable_map)

    def with_updates(self, **overrides) -> "SessionStateContext":
        current = {
            "session_uuid": self.session_uuid,
            "working_directory_path": self.working_directory_path,
            "environment_variable_map": self.environment_variable_map,
            "active_turn_uuid": self.active_turn_uuid,
            "context_version": self.context_version,
            "state_enum": self.state_enum,
            "owner_pid": self.owner_pid,
            "owner_start_ticks": self.owner_start_ticks,
            "head_turn_uuid": self.head_turn_uuid,
        }
        current.update(overrides)
        return SessionStateContext(**current)


@dataclass(frozen=True)
class TurnRequest:
    payload_content_text: str
    parent_uuid: str = ""
    actor_role_enum: str = "USER"
    token_count_metric: int = 0
    payload_blob_sha256: str = ""


@dataclass(frozen=True)
class AuditIntentRequest:
    turn_uuid: str
    tool_name: str
    surface_enum: str
    sanitized_arguments_json: str
    risk_level_enum: str
    confirmation_status_enum: str
    side_effect_class_enum: str


@dataclass(frozen=True)
class AuditCompletionRequest:
    intent_uuid: str
    exit_code: int = 0
    duration_ms: int = 0
    phase_enum: str = AUDIT_PHASE_COMPLETED



class StateMachineInterface(ABC):
    @abstractmethod
    def validate_transition(self, session_uuid: str, current_state: str, target_state: str) -> None:
        ...

    @abstractmethod
    def reset_session(self, session_uuid: str) -> None:
        ...


class AuditTrailInterface(ABC):
    @abstractmethod
    async def record_intent(self, session_uuid: str, intent_request: AuditIntentRequest) -> str:
        ...

    @abstractmethod
    async def record_completion(self, session_uuid: str, completion_request: AuditCompletionRequest,
                                turn_uuid: str = "", tool_name: str = "", surface_enum: str = "",
                                sanitized_arguments_json: str = "{}", risk_level_enum: str = "LOW",
                                confirmation_status_enum: str = "NOT_REQUIRED",
                                side_effect_class_enum: str = "NONE") -> str:
        ...

    @abstractmethod
    def get_revert_locked_turn_uuids(self, session_uuid: str) -> Set[str]:
        ...

    @abstractmethod
    def is_revert_locked(self, session_uuid: str, from_turn_uuid: str,
                         turn_ancestry_uuids: List[str]) -> bool:
        ...


class SessionManagerInterface(ABC):
    @abstractmethod
    async def create_session(self, working_directory_path: Path, environment: Mapping[str, str],
                             session_uuid: Optional[str] = None) -> SessionStateContext: ...

    @abstractmethod
    def get_session(self, session_uuid: str) -> SessionStateContext: ...

    @abstractmethod
    async def swap_context(self, expected_context: SessionStateContext, new_context: SessionStateContext) -> None: ...

    @abstractmethod
    async def transition_state(self, session_uuid: str, target_state: str) -> SessionStateContext: ...

    @abstractmethod
    async def commit_turn(self, session_uuid: str, turn_request: TurnRequest) -> str: ...

    @abstractmethod
    async def record_intent(self, session_uuid: str, intent_request: AuditIntentRequest) -> str: ...

    @abstractmethod
    async def record_completion(self, session_uuid: str, completion_request: AuditCompletionRequest) -> str: ...

    @abstractmethod
    def is_revert_locked(self, session_uuid: str, from_turn_uuid: str) -> bool: ...

    @abstractmethod
    def list_active_sessions(self) -> List[SessionStateContext]: ...


    def hydrate_messages(self, session_uuid: str, max_turns: int = 200) -> List["ProviderMessage"]:
        raise NotImplementedError("hydrate_messages is not implemented by this session_manager engine")

    async def compact_session(self, session_uuid: str, summary_text: str, kept_tail_turns: int = 4) -> str:
        raise NotImplementedError("compact_session is not implemented by this session_manager engine")


class ReconcilerInterface(ABC):
    @abstractmethod
    async def reconcile_startup(self) -> dict: ...


# ---------------------------------------------------------------------------
# Tier 4: Provider transport contracts
# ---------------------------------------------------------------------------
ACTOR_ROLE_USER = "USER"
ACTOR_ROLE_MODEL = "MODEL"
ACTOR_ROLE_TOOL = "TOOL"
ACTOR_ROLE_SYSTEM = "SYSTEM"


@dataclass(frozen=True)
class ToolCallRequest:
    call_identifier: str
    tool_name: str
    arguments: Mapping[str, Any]


@dataclass(frozen=True)
class ToolDeclaration:
    tool_name: str
    description_text: str
    parameters_schema: Mapping[str, Any]
    is_read_only: bool = False


@dataclass(frozen=True)
class ProviderMessage:
    """One conversation entry. MODEL entries may carry tool calls; TOOL entries carry one result."""
    actor_role_enum: str
    content_text: str = ""
    tool_calls: tuple = ()
    tool_result_call_identifier: str = ""
    tool_result_tool_name: str = ""
    wire_passthrough_parts: tuple = ()  # provider-opaque parts that must be echoed back verbatim


@dataclass(frozen=True)
class ProviderRequest:
    session_uuid: str
    messages: tuple
    tool_declarations: tuple = ()
    system_instruction_text: str = ""
    bubble_rebuilt: bool = False


@dataclass(frozen=True)
class ProviderResponse:
    narrative_text: str
    tool_calls: tuple
    finish_reason: str
    token_count_metric: int = 0
    wire_passthrough_parts: tuple = ()


class CredentialResolverInterface(ABC):
    @abstractmethod
    def resolve(self) -> tuple:
        """Return (header_name, header_value). Never logs the value."""


class ProviderTransportInterface(ABC):
    @abstractmethod
    async def complete(self, request: ProviderRequest) -> ProviderResponse: ...


# ---------------------------------------------------------------------------
# Tier 5: Gatekeeper, confirmation, containment, and tool execution contracts
# ---------------------------------------------------------------------------
SURFACE_BASH_SHELL = "BASH_SHELL"
SURFACE_PYTHON_INLINE = "PYTHON_INLINE"
SURFACE_FILE_SYSTEM = "FILE_SYSTEM"
SURFACE_DELEGATED_WORKER = "DELEGATED_WORKER"

RISK_LEVEL_READ_ONLY = "READ_ONLY"
RISK_LEVEL_LOW = "LOW"
RISK_LEVEL_MEDIUM = "MEDIUM"
RISK_LEVEL_HIGH = "HIGH"
RISK_LEVEL_CRITICAL = "CRITICAL"
RISK_LEVEL_ORDER = (RISK_LEVEL_READ_ONLY, RISK_LEVEL_LOW, RISK_LEVEL_MEDIUM, RISK_LEVEL_HIGH, RISK_LEVEL_CRITICAL)

CONFIRMATION_NOT_REQUIRED = "NOT_REQUIRED"
CONFIRMATION_APPROVED = "APPROVED"
CONFIRMATION_DECLINED = "DECLINED"
CONFIRMATION_TIMEOUT = "TIMEOUT"


@dataclass(frozen=True)
class ActionRequest:
    session_uuid: str
    turn_uuid: str
    tool_call: ToolCallRequest
    workspace_root_path: Path
    working_directory_path: Path
    capability_token: str = ""


@dataclass(frozen=True)
class RiskAssessment:
    surface_enum: str
    risk_level_enum: str
    side_effect_class_enum: str
    denied: bool = False
    reason_text: str = ""


@dataclass(frozen=True)
class AuthorizationDecision:
    decision_identifier: str
    allowed: bool
    assessment: RiskAssessment
    confirmation_status_enum: str
    sanitized_arguments_json: str
    error_code: int = 0
    reason_text: str = ""


@dataclass(frozen=True)
class ToolExecutionResult:
    output_text: str
    exit_code: int
    duration_ms: int
    new_working_directory_path: Optional[Path] = None
    new_environment: Optional[Mapping[str, str]] = None
    warning_codes: tuple = ()


class CapabilityTokenInterface(ABC):
    @abstractmethod
    def mint(self, session_uuid: str, allowed_tools: Sequence[str], allowed_surfaces: Sequence[str],
             maximum_risk_level: str, lifetime_seconds: int, parent_token: str = "") -> str: ...

    @abstractmethod
    def verify(self, token_text: str) -> Mapping[str, Any]: ...


class ConfirmationDispatcherInterface(ABC):
    @abstractmethod
    async def request_confirmation(self, action_request: ActionRequest, assessment: RiskAssessment) -> str:
        """Return CONFIRMATION_APPROVED, CONFIRMATION_DECLINED, or CONFIRMATION_TIMEOUT."""


class GatekeeperInterface(ABC):
    @abstractmethod
    def assess(self, action_request: ActionRequest) -> RiskAssessment: ...

    @abstractmethod
    async def authorize(self, action_request: ActionRequest, assessment: RiskAssessment) -> AuthorizationDecision: ...

    @abstractmethod
    def consume_decision(self, decision: AuthorizationDecision, action_request: ActionRequest) -> None:
        """Single-use check; raises E_AGENT_GATE_BYPASS for unknown, reused, or mismatched decisions."""


class ContainmentInterface(ABC):
    @abstractmethod
    def contain(self, request: ProcessRequest) -> ProcessRequest: ...


class ToolExecutorInterface(ABC):
    @abstractmethod
    def tool_declarations(self) -> tuple: ...

    @abstractmethod
    async def execute(self, action_request: ActionRequest, decision: AuthorizationDecision,
                      environment: Mapping[str, str]) -> ToolExecutionResult: ...


# ---------------------------------------------------------------------------
# Tier 6: Orchestrator contract
# ---------------------------------------------------------------------------
TURN_OUTCOME_COMPLETED = "COMPLETED"
TURN_OUTCOME_FAILED = "FAILED"
TURN_OUTCOME_CANCELLED = "CANCELLED"


@dataclass(frozen=True)
class TurnOutcome:
    session_uuid: str
    outcome_enum: str
    final_text: str = ""
    tool_iterations: int = 0
    error_code: int = 0
    error_text: str = ""


class OrchestratorInterface(ABC):
    @abstractmethod
    async def start(self) -> dict: ...

    @abstractmethod
    async def open_session(self, session_uuid: Optional[str] = None,
                           environment: Optional[Mapping[str, str]] = None) -> SessionStateContext: ...

    @abstractmethod
    async def run_turn(self, session_uuid: str, prompt_text: str) -> TurnOutcome: ...

    @abstractmethod
    async def cancel_turn(self, session_uuid: str) -> bool: ...

    @abstractmethod
    async def shutdown(self) -> None: ...

    async def steer_turn(self, session_uuid: str, prompt_text: str) -> bool:
        return False
