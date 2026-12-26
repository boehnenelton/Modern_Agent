# Domains: [global, python, testing]
"""
dev/test_live_multiturn.py | Multi-turn live API and tool verification suite for Modern_Agent
"""
import asyncio
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))

from agent_core.primitives.lib_bejson_modern_agent_config import ModularConfig
from agent_core.registry.lib_bejson_modern_agent_action_composer import compose_action_stack
from agent_core.registry.lib_bejson_modern_agent_component_router import ComponentRouter
from agent_core.registry.lib_bejson_modern_agent_event_loop_composer import compose_event_loop_stack
from agent_core.registry.lib_bejson_modern_agent_process_composer import compose_process_stack
from agent_core.registry.lib_bejson_modern_agent_provider_composer import (
    ProviderStack,
    compose_provider_stack,
)
from agent_core.registry.lib_bejson_modern_agent_session_composer import compose_session_stack
from agent_core.registry.lib_bejson_modern_agent_storage_composer import compose_storage_stack
from agent_core.spi.lib_bejson_modern_agent_interfaces import (
    ACTOR_ROLE_TOOL,
    CredentialResolverInterface,
    ProviderRequest,
    ProviderResponse,
    ProviderTransportInterface,
    ToolCallRequest,
)


class _MockCredentialResolver(CredentialResolverInterface):
    def resolve(self) -> tuple:
        return ("x-goog-api-key", "mock-multiturn-key")


class _MockMultiturnTransport(ProviderTransportInterface):
    """Deterministic transport exercising real write_file, read_file, and bash tools."""

    async def complete(self, request: ProviderRequest) -> ProviderResponse:
        last_msg = request.messages[-1] if request.messages else None
        if last_msg is not None and last_msg.actor_role_enum == ACTOR_ROLE_TOOL:
            return ProviderResponse(
                narrative_text=f"Tool result: {last_msg.content_text.strip()}",
                tool_calls=(),
                finish_reason="STOP",
            )
        prompt_text = last_msg.content_text if last_msg is not None else ""
        if "live_multiturn_proof.txt" in prompt_text and "write" in prompt_text.lower():
            return ProviderResponse(
                narrative_text="",
                tool_calls=(
                    ToolCallRequest(
                        "call_write_1",
                        "write_file",
                        {
                            "path": "live_multiturn_proof.txt",
                            "content": "MODERN_AGENT_MULTITURN_PASSED_42\n",
                        },
                    ),
                ),
                finish_reason="STOP",
            )
        if "read" in prompt_text.lower():
            return ProviderResponse(
                narrative_text="",
                tool_calls=(
                    ToolCallRequest(
                        "call_read_2",
                        "read_file",
                        {"path": "live_multiturn_proof.txt"},
                    ),
                ),
                finish_reason="STOP",
            )
        return ProviderResponse(
            narrative_text="",
            tool_calls=(
                ToolCallRequest(
                    "call_bash_3",
                    "bash",
                    {"command": "rm -f live_multiturn_proof.txt && echo CLEANUP_SUCCESS"},
                ),
            ),
            finish_reason="STOP",
        )


async def run_multiturn_test(use_live: bool = False):
    print("=" * 49)
    mode_label = "LIVE" if use_live else "MOCKED TRANSPORT"
    print(f"MODERN_AGENT MULTI-TURN VERIFICATION ({mode_label})")
    print("=" * 49)

    config = ModularConfig.from_file()
    router = ComponentRouter(config)
    tmp_dir = None if use_live else Path(tempfile.mkdtemp(prefix="modern_agent_multiturn_")).resolve()
    data_dir = (REPO_ROOT / "data") if use_live else (tmp_dir / "data")
    db_dir = (REPO_ROOT / "db") if use_live else (tmp_dir / "db")

    storage = compose_storage_stack(router, db_dir)
    process = compose_process_stack(router, storage)
    session = compose_session_stack(router, storage, process, data_dir)
    action = compose_action_stack(router, storage, process)
    if use_live:
        provider = compose_provider_stack(router)
        provider.credential_resolver.resolve()
        print("[✓] Provider credential resolved successfully.")
    else:
        provider = ProviderStack(_MockCredentialResolver(), _MockMultiturnTransport())
        print("[✓] Mocked provider transport initialized.")

    loop = compose_event_loop_stack(router, session, provider, action, data_dir)
    orchestrator = loop.orchestrator

    await orchestrator.start()
    session_context = await orchestrator.open_session()
    session_uuid = session_context.session_uuid
    workspace_path = session_context.working_directory_path
    print(f"[✓] Session opened: {session_uuid}")
    print(f"    Workspace: {workspace_path}")
    print("-" * 49)

    results = []

    try:
        # Turn 1: Tool Call - write_file
        print("\n--- TURN 1: Calling write_file ---")
        t1_start = time.monotonic()
        p1 = (
            "Please write a file named 'live_multiturn_proof.txt' containing "
            "the text 'MODERN_AGENT_MULTITURN_PASSED_42'. Confirm when done."
        )
        print(f"User > {p1}")
        out1 = await orchestrator.run_turn(session_uuid, p1)
        t1_duration = time.monotonic() - t1_start
        print(f"Agent > {out1.final_text.strip()}")
        print(f"Outcome: {out1.outcome_enum} (duration: {t1_duration:.2f}s)")

        created_file = workspace_path / "live_multiturn_proof.txt"
        file_created = created_file.is_file()
        file_content = created_file.read_text(encoding="utf-8") if file_created else ""
        print(f"Disk check: file exists={file_created}, content={file_content.strip()!r}")
        assert file_created, "Turn 1 failed: file was not created on disk"
        assert "MODERN_AGENT_MULTITURN_PASSED_42" in file_content, "Turn 1 failed: content mismatch"
        results.append(("Turn 1 (write_file)", True, t1_duration))

        # Turn 2: Context Memory & Tool Call - read_file
        print("\n--- TURN 2: Calling read_file (context memory) ---")
        t2_start = time.monotonic()
        p2 = "Now read that file you just wrote and state the exact verification code inside it."
        print(f"User > {p2}")
        out2 = await orchestrator.run_turn(session_uuid, p2)
        t2_duration = time.monotonic() - t2_start
        print(f"Agent > {out2.final_text.strip()}")
        print(f"Outcome: {out2.outcome_enum} (duration: {t2_duration:.2f}s)")
        assert "MODERN_AGENT_MULTITURN_PASSED_42" in out2.final_text, "Turn 2 failed: model did not report content"
        results.append(("Turn 2 (read_file)", True, t2_duration))

        # Turn 3: Tool Call - bash cleanup
        print("\n--- TURN 3: Calling bash tool (cleanup & echo) ---")
        t3_start = time.monotonic()
        p3 = "Use bash to remove 'live_multiturn_proof.txt' and echo 'CLEANUP_SUCCESS'."
        print(f"User > {p3}")
        out3 = await orchestrator.run_turn(session_uuid, p3)
        t3_duration = time.monotonic() - t3_start
        print(f"Agent > {out3.final_text.strip()}")
        print(f"Outcome: {out3.outcome_enum} (duration: {t3_duration:.2f}s)")
        assert not created_file.is_file(), "Turn 3 failed: file was not removed"
        assert "CLEANUP_SUCCESS" in out3.final_text or "CLEANUP_SUCCESS" in str(out3), "Turn 3 failed: cleanup message missing"
        results.append(("Turn 3 (bash)", True, t3_duration))

    finally:
        await orchestrator.shutdown()
        if tmp_dir is not None:
            shutil.rmtree(tmp_dir, ignore_errors=True)
        print("\n[✓] Orchestrator shutdown complete.")

    print("\n" + "=" * 49)
    print("LIVE MULTI-TURN TEST SUMMARY")
    print("=" * 49)
    all_ok = True
    for name, passed, dur in results:
        status_str = "PASS" if passed else "FAIL"
        print(f"  [{status_str}] {name:<22} in {dur:.2f}s")
        if not passed:
            all_ok = False
    print("=" * 49)
    print("ALL MULTI-TURN TESTS PASSED!" if all_ok else "SOME TESTS FAILED!")
    return 0 if all_ok else 1


if __name__ == "__main__":
    live_flag = "--live" in sys.argv[1:] or os.environ.get("MODERN_AGENT_LIVE") == "1"
    sys.exit(asyncio.run(run_multiturn_test(use_live=live_flag)))
