# Domains: [global, python, data_bejson, libraries_105]
"""
errors.py | Agent error registry (codes 520-599, Agent Core range reserved in libraries_105); Core codes are reused, never redefined | 10109 | 2026-12-03 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
"""
VERSION = 10109

AGENT_ERROR_RANGE_MINIMUM = 520
AGENT_ERROR_RANGE_MAXIMUM = 599

# Persistence
E_AGENT_ROW_DIGEST_MISMATCH = 521
E_AGENT_SHARD_CHAIN_BROKEN = 522
E_AGENT_SHARD_SEAL_VIOLATION = 523
E_AGENT_MIGRATION_FAILED = 524
E_AGENT_RECONCILE_FAILED = 525
# Process
E_AGENT_PROCESS_SPAWN_FAIL = 531
E_AGENT_PROCESS_ORPHAN_DETECTED = 532
E_AGENT_PROCESS_TIMEOUT = 533
E_AGENT_FD_LEAK = 534
E_AGENT_ESCAPEE_UNVERIFIED = 535
E_AGENT_PROBE_STATE_LOST = 536
# Network
E_AGENT_STREAM_OVERFLOW = 541
E_AGENT_AUTH_MISSING = 542
E_AGENT_QUERY_AUTH_LEAK_PREVENTED = 543
E_AGENT_PROVIDER_RETRY_EXHAUSTED = 544
E_AGENT_STREAM_DEADLINE = 545
E_AGENT_PROVIDER_CIRCUIT_OPEN = 546
E_AGENT_PROVIDER_RESPONSE_INVALID = 547
E_AGENT_PROVIDER_REQUEST_REJECTED = 548
# State
E_AGENT_GRAPH_POINTER_DESYNC = 551
E_AGENT_REVERT_LOCK_VIOLATION = 552
E_AGENT_SESSION_ISOLATION_BREACH = 553
E_AGENT_INVALID_STATE_TRANSITION = 554
E_AGENT_TOOL_LOOP_DEPTH_EXCEEDED = 555
E_AGENT_TURN_CANCELLED = 556
E_AGENT_SIDE_EFFECT_OUTCOME_UNKNOWN = 557
E_AGENT_TURN_IN_PROGRESS = 558
E_AGENT_SHUTDOWN_IN_PROGRESS = 559
# Security
E_AGENT_GATEKEEPER_DENIED = 561
E_AGENT_DELEGATION_ESCALATION = 562
E_AGENT_GATE_BYPASS = 563
E_AGENT_CAPABILITY_TOKEN_INVALID = 564
E_AGENT_CONFIRMATION_DECLINED = 565
E_AGENT_CONTAINMENT_UNAVAILABLE = 566
E_AGENT_PATH_CONFINEMENT_VIOLATION = 567
E_AGENT_UNKNOWN_TOOL = 568
# Registry
E_AGENT_ENGINE_DISABLED = 571
E_AGENT_GATE_DISABLED_CASCADE = 572
E_AGENT_ENGINE_SWITCH_FAILED = 573
E_AGENT_NO_HEALTHY_ENGINE = 574
E_AGENT_ENGINE_PATH_REJECTED = 575
E_AGENT_PROVIDER_CAPABILITY_MISSING = 576  # selected provider path cannot carry tools, or the adapter self-check failed
E_AGENT_ACTION_PARSE_FAILED = 577  # malformed, truncated, unsupported or oversize action tag; the whole turn is rejected
E_AGENT_FREE_MODELS_FETCH_FAILED = 578  # OpenRouter model list could not be fetched (network, HTTP status, timeout)
E_AGENT_FREE_MODELS_BAD_RESPONSE = 579  # OpenRouter model list had an unexpected shape; nothing was written

# HUD (Tier 7) — 587 permanently reserved-unused (native "TIMEOUT" token)
E_AGENT_HUD_DISABLED = 580               # subsystem/component off -> legacy stdin/stdout loop
E_AGENT_HUD_RENDER_OVERFLOW = 581        # strict guard: main >57 / submenu >46 visible cols
E_AGENT_HUD_SLOT_COLLISION = 582         # duplicate slot_id/hotkey or unknown router_component_name
E_AGENT_HUD_ENGINE_UNAVAILABLE = 583     # renderer + all .fallbacks unhealthy
E_AGENT_HUD_SWAP_FAILED = 584            # live viewport swap failed during hud_start()
E_AGENT_HUD_REPLAY_CORRUPT = 585         # replay schema/digest/gap-marker validation failure
E_AGENT_HUD_CAPABILITY_UNSUPPORTED = 586 # forced viewport conflicts with environment

EXIT_SUCCESS = 0
EXIT_PATH_SELECTION_FAILURE = 10
EXIT_ENVIRONMENT_FAILURE = 20
EXIT_SCHEMA_VALIDATION_FAILURE = 30


def agent_error_registry() -> dict:
    """Return {constant_name: code} for every agent-defined error."""
    return {
        constant_name: constant_value
        for constant_name, constant_value in globals().items()
        if constant_name.startswith("E_AGENT_") and isinstance(constant_value, int)
    }


class AgentError(Exception):
    """Raised for agent-layer failures; carries a numeric registry code."""

    def __init__(self, message: str, code: int):
        super().__init__(message)
        self.code = code
