# Domains: [global, python, data_bejson, libraries_105]
"""
run_agent.py | Modern Agent launcher: --version --register --config --list-engines --reset --yes --pull-free-models --prompt --hud --hud-format --alt-screen --hud-replay --strict-hud | 10110 | 2026-12-19 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | 9a14628d-bbbf-4654-91bc-00636c29b3a8
Exit codes: 0 success, 10 path/picker failure, 20 environment (credentials/replay/strict-hud) failure, 30 schema/config validation failure.
"""
import argparse
import asyncio
import logging
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Sequence, Optional

SCRIPT_PATH = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_PATH))
sys.dont_write_bytecode = True

from agent_core import lib_bejson_modern_agent_constants as constants  # noqa: E402
from agent_core import lib_bejson_modern_agent_errors as errors  # noqa: E402
from agent_core.primitives.lib_bejson_modern_agent_config import ModularConfig  # noqa: E402

PROJECT_VERSION = constants.PROJECT_VERSION
PACKAGE_VERSION = "142"
COLUMNS = 49
LOGGER = logging.getLogger("modern_agent.run")
SECRET_MARKERS = ("key", "token", "secret", "password")


def build_rule_line(character: str = "-") -> str:
    return character * COLUMNS


rule = build_rule_line


def exit_code_for(error: errors.AgentError, strict_hud: bool = False) -> int:
    if error.code == errors.E_AGENT_AUTH_MISSING:
        return errors.EXIT_ENVIRONMENT_FAILURE
    if error.code == errors.E_AGENT_HUD_REPLAY_CORRUPT:
        return errors.EXIT_ENVIRONMENT_FAILURE
    if error.code in (errors.E_AGENT_HUD_ENGINE_UNAVAILABLE, errors.E_AGENT_HUD_CAPABILITY_UNSUPPORTED):
        return errors.EXIT_ENVIRONMENT_FAILURE if strict_hud else 1
    if error.code in (errors.E_AGENT_HUD_RENDER_OVERFLOW, errors.E_AGENT_HUD_SLOT_COLLISION, errors.E_AGENT_HUD_SWAP_FAILED):
        return 1
    if error.code in (
        errors.E_AGENT_PROVIDER_CAPABILITY_MISSING,
        errors.E_AGENT_ENGINE_PATH_REJECTED,
        errors.E_AGENT_ENGINE_DISABLED,
        errors.E_AGENT_GATE_DISABLED_CASCADE,
    ):
        return errors.EXIT_SCHEMA_VALIDATION_FAILURE
    return errors.EXIT_SCHEMA_VALIDATION_FAILURE if error.code == errors.EXIT_SCHEMA_VALIDATION_FAILURE else 1


def show_config(config: ModularConfig) -> int:
    print(build_rule_line("="))
    print("Effective configuration (secrets hidden)")
    print(build_rule_line("="))
    for name, value in sorted(config._settings.items()):
        if name.startswith(("provider_", "component.provider", "subsystem.provider", "max_tool", "hud.", "subsystem.hud")):
            shown = "<hidden>" if any(marker in name.lower() for marker in SECRET_MARKERS) and "reference" not in name else value
            print(f"{name}\n  {shown}"[: COLUMNS * 3])
    return errors.EXIT_SUCCESS


def _resolve_definitions_var(var_name: str) -> str:
    value = os.environ.get(var_name, "")
    if value:
        return value
    from agent_core.primitives.lib_bejson_modern_agent_core_bootstrap import core_get_field_map, core_load_file
    definitions_path = Path(os.environ.get("DEFINITIONS_FILE", "/storage/emulated/0/.env/user/definitions.json"))
    if definitions_path.is_file():
        doc = core_load_file(str(definitions_path))
        if isinstance(doc, dict) and isinstance(doc.get("Values"), list):
            fmap = core_get_field_map(doc)
            name_col, val_col = fmap.get("var_name", 0), fmap.get("var_value", 1)
            for row in doc["Values"]:
                if len(row) > max(name_col, val_col) and row[name_col] == var_name:
                    return str(row[val_col])
    return ""


def run_registration() -> int:
    chunker_root = _resolve_definitions_var("PROJECT_CHUNKER")
    if chunker_root:
        chunker_cli = Path(chunker_root) / "CLI" / "project_chunker.py"
        if chunker_cli.is_file():
            return subprocess.call([
                sys.executable, str(chunker_cli),
                str(SCRIPT_PATH), "--track", "--official-path", str(SCRIPT_PATH)
            ])
    index_root = _resolve_definitions_var("PROJECT_INDEX_ROOT")
    if not index_root:
        print("PROJECT_CHUNKER / PROJECT_INDEX_ROOT is not set; resolve it from definitions.json first.")
        return errors.EXIT_ENVIRONMENT_FAILURE
    candidates = [Path(index_root) / "cli_project_register.py", Path(index_root) / "Project_Registration.py"]
    for candidate in candidates:
        if candidate.is_file():
            return subprocess.call([sys.executable, str(candidate), "--register", str(SCRIPT_PATH)])
    print("No registration tool found under PROJECT_CHUNKER or PROJECT_INDEX_ROOT.")
    return errors.EXIT_PATH_SELECTION_FAILURE


def pull_free_models_command() -> int:
    from agent_core.provider.lib_bejson_modern_agent_free_models import pull_free_models
    output_path = SCRIPT_PATH / "data" / "free_models" / "openrouter_free_models.105a.bejson"
    try:
        result = pull_free_models(output_path)
    except errors.AgentError as pull_error:
        print(f"Free-model pull failed ({pull_error.code}): {pull_error}")
        return errors.EXIT_ENVIRONMENT_FAILURE if pull_error.code == errors.E_AGENT_FREE_MODELS_FETCH_FAILED else errors.EXIT_SCHEMA_VALIDATION_FAILURE
    print(build_rule_line())
    print(f"{result['free_count']} free models of {result['total_models']}")
    print(result["path"])
    print(build_rule_line())
    return errors.EXIT_SUCCESS


def reset_runtime(confirmed: bool) -> int:
    if not confirmed:
        print("--reset deletes sessions and shards. Re-run with --yes.")
        return errors.EXIT_SCHEMA_VALIDATION_FAILURE
    for relative in ("data/sessions", "db/shards", "db/entities"):
        target = SCRIPT_PATH / relative
        if target.is_dir():
            shutil.rmtree(target)
        target.mkdir(parents=True, exist_ok=True)
    print("Runtime state reset.")
    return errors.EXIT_SUCCESS


def run_hud_replay_command(
    config: ModularConfig,
    ledger_path: str,
    hud_format: str = "text",
    hud_mode: Optional[str] = None,
    strict_hud: bool = False,
) -> int:
    from agent_core.hud.lib_bejson_modern_agent_hud_replay import replay_hud_ledger
    from agent_core.registry.lib_bejson_modern_agent_component_router import ComponentRouter
    from agent_core.registry.lib_bejson_modern_agent_hud_composer import resolve_hud_renderer
    from agent_core.registry.lib_bejson_modern_agent_storage_composer import compose_storage_stack

    router = ComponentRouter(config)
    storage = compose_storage_stack(router, SCRIPT_PATH / "db")
    target_mode = hud_mode if hud_mode and hud_mode != constants.HUD_VIEWPORT_AUTO else constants.HUD_VIEWPORT_HEADLESS
    renderer = resolve_hud_renderer(router, target_mode, output_format=hud_format, strict_hud=strict_hud)
    replay_hud_ledger(Path(ledger_path), storage, renderer)
    return errors.EXIT_SUCCESS


async def run_conversation(config: ModularConfig, first_prompt: str) -> int:
    from agent_core.registry.lib_bejson_modern_agent_action_composer import compose_action_stack
    from agent_core.registry.lib_bejson_modern_agent_component_router import ComponentRouter
    from agent_core.registry.lib_bejson_modern_agent_event_loop_composer import compose_event_loop_stack
    from agent_core.registry.lib_bejson_modern_agent_process_composer import compose_process_stack
    from agent_core.registry.lib_bejson_modern_agent_provider_composer import compose_provider_stack
    from agent_core.registry.lib_bejson_modern_agent_session_composer import compose_session_stack
    from agent_core.registry.lib_bejson_modern_agent_storage_composer import compose_storage_stack

    router = ComponentRouter(config)
    data_dir, db_dir = SCRIPT_PATH / "data", SCRIPT_PATH / "db"
    storage = compose_storage_stack(router, db_dir)
    process = compose_process_stack(router, storage)
    session = compose_session_stack(router, storage, process, data_dir)
    action = compose_action_stack(router, storage, process)
    provider = compose_provider_stack(router)
    provider.credential_resolver.resolve()
    orchestrator = compose_event_loop_stack(router, session, provider, action, data_dir).orchestrator
    await orchestrator.start()
    context = await orchestrator.open_session()
    session_uuid = context.session_uuid
    prompts = [first_prompt] if first_prompt else None
    try:
        while True:
            if prompts is not None:
                if not prompts:
                    break
                prompt_text = prompts.pop(0)
            else:
                print("You> ", end="", flush=True)
                prompt_text = sys.stdin.readline()
                if not prompt_text or not prompt_text.strip():
                    break
            outcome = await orchestrator.run_turn(session_uuid, prompt_text.strip())
            print(build_rule_line())
            print(outcome.final_text or f"[{outcome.outcome_enum}] error {outcome.error_code}")
            print(build_rule_line())
            if outcome.error_code:
                return errors.EXIT_SCHEMA_VALIDATION_FAILURE if outcome.error_code == errors.E_AGENT_ACTION_PARSE_FAILED else 1
    finally:
        await orchestrator.shutdown()
    return errors.EXIT_SUCCESS


async def run_hud_conversation(
    config: ModularConfig,
    first_prompt: str,
    *,
    hud_mode: str,
    hud_format: str = "text",
    alt_screen_mode: Optional[str] = None,
    strict_hud: bool = False,
) -> int:
    """Acyclic Tier 7 HUD startup order (§10 / I6)."""
    if not config.subsystem_enabled("hud") or not config.component_enabled("hud", "telemetry_bus"):
        return await run_conversation(config, first_prompt)

    from agent_core.hud.lib_bejson_modern_agent_hud_capabilities import (
        detect_terminal_capabilities,
        resolve_viewport_mode,
    )
    from agent_core.hud.lib_bejson_modern_agent_hud_confirmation_bridge import HudConfirmationBridge
    from agent_core.hud.lib_bejson_modern_agent_hud_controller import HudController
    from agent_core.hud.lib_bejson_modern_agent_hud_init_args_factory import ComponentInitArgsFactory
    from agent_core.hud.lib_bejson_modern_agent_hud_replay import HudReplayLedger
    from agent_core.registry.lib_bejson_modern_agent_action_composer import compose_action_stack
    from agent_core.registry.lib_bejson_modern_agent_component_router import ComponentRouter
    from agent_core.registry.lib_bejson_modern_agent_event_loop_composer import compose_event_loop_stack
    from agent_core.registry.lib_bejson_modern_agent_hud_composer import compose_hud_stack
    from agent_core.registry.lib_bejson_modern_agent_process_composer import compose_process_stack
    from agent_core.registry.lib_bejson_modern_agent_provider_composer import compose_provider_stack
    from agent_core.registry.lib_bejson_modern_agent_session_composer import compose_session_stack
    from agent_core.registry.lib_bejson_modern_agent_storage_composer import compose_storage_stack
    from agent_core.spi.lib_bejson_modern_agent_hud_interfaces import TelemetryBusInterface

    caps = detect_terminal_capabilities()
    resolved_mode = resolve_viewport_mode(
        hud_mode,
        str(config.get("hud.viewport.mode", "auto")),
        caps,
        has_prompt=bool(first_prompt),
    )
    interactive = resolved_mode != constants.HUD_VIEWPORT_HEADLESS
    overlay_path = SCRIPT_PATH / "config" / "profiles" / "hud_interactive.105a.bejson"
    if interactive and overlay_path.is_file():
        config = config.with_overlay_file(overlay_path)

    # Step 2: router -> bus -> wrapper context -> bridge
    router = ComponentRouter(config)
    bus = router.resolve("hud", "telemetry_bus", TelemetryBusInterface)
    if hasattr(bus, "bind_loop"):
        bus.bind_loop(asyncio.get_running_loop())
    router.set_wrapper_context(telemetry_bus=bus)
    bridge = HudConfirmationBridge(
        bus,
        interactive_enabled=interactive,
        timeout_seconds=float(config.get("gatekeeper_confirmation_timeout_seconds", constants.DEFAULT_CONFIRMATION_TIMEOUT_SECONDS)),
    )

    # Step 3-6: Tiers 1-6 (zero HUD kwargs on Tiers 1-4 & 6; decision_callback on Tier 5)
    data_dir, db_dir = SCRIPT_PATH / "data", SCRIPT_PATH / "db"
    storage = compose_storage_stack(router, db_dir)
    process = compose_process_stack(router, storage)
    session = compose_session_stack(router, storage, process, data_dir)
    provider = compose_provider_stack(router)
    _cred_hdr, _cred_secret = provider.credential_resolver.resolve()
    if isinstance(_cred_secret, str) and _cred_secret:
        if hasattr(bus, "register_secret"):
            bus.register_secret(_cred_secret)
        bridge._redactor.register_secret(_cred_secret)
    action = compose_action_stack(router, storage, process, decision_callback=bridge.decision_callback)
    orchestrator = compose_event_loop_stack(router, session, provider, action, data_dir).orchestrator

    # Step 7: Tier 7 HUD stack + controller
    hud_stack = compose_hud_stack(
        router,
        config,
        storage_stack=storage,
        session_stack=session,
        provider_stack=provider,
        action_stack=action,
        orchestrator=orchestrator,
        confirmation_bridge=bridge,
        cli_viewport=resolved_mode,
        has_prompt=bool(first_prompt),
        output_format=hud_format,
        alt_screen_mode=alt_screen_mode,
        capabilities=caps,
        strict_hud=strict_hud,
    )
    await orchestrator.start()
    context = await orchestrator.open_session()
    session_uuid = context.session_uuid
    bridge.set_active_session(session_uuid)

    replay_ledger = (
        HudReplayLedger(storage, session_uuid, logs_dir=data_dir / "logs")
        if bool(config.get("hud.replay_log_enabled", True))
        else None
    )
    factory = ComponentInitArgsFactory(
        config,
        storage_stack=storage,
        process_stack=process,
        session_stack=session,
        provider_stack=provider,
        action_stack=action,
        data_root_path=data_dir,
    )
    controller = HudController(
        router,
        bus,
        hud_stack.renderer,
        hud_stack.initial_snapshot,
        slot_registry=hud_stack.slot_registry,
        confirmation_bridge=bridge,
        replay_ledger=replay_ledger,
        init_args_factory=factory,
        orchestrator=orchestrator,
    )
    effective_interactive = hud_stack.renderer.engine_mode_id() != constants.HUD_VIEWPORT_HEADLESS
    bridge.set_interactive_enabled(effective_interactive)
    await controller.start(capture_logging=effective_interactive, install_terminal_guard=effective_interactive)
    try:
        if first_prompt:
            outcome = await orchestrator.run_turn(session_uuid, first_prompt.strip())
            await bus.drain()
            if outcome.error_code:
                return errors.EXIT_SCHEMA_VALIDATION_FAILURE if outcome.error_code == errors.E_AGENT_ACTION_PARSE_FAILED else 1
        else:
            has_reader = getattr(controller.renderer, "has_active_input_reader", None)
            if callable(has_reader) and has_reader():
                await controller.wait_until_quit()
            else:
                from agent_core.spi.lib_bejson_modern_agent_hud_interfaces import HudCommand
                while not controller._quit_requested:
                    line = await asyncio.to_thread(sys.stdin.readline)
                    if not line:
                        break
                    text = line.strip()
                    if not text:
                        continue
                    parser_fn = (
                        getattr(controller.renderer, "parse_mobile_command", None)
                        or getattr(controller.renderer, "parse_slash_command", None)
                    )
                    if callable(parser_fn):
                        cmd = parser_fn(text, controller.snapshot)
                    elif text.lower() in ("q", "/exit"):
                        cmd = HudCommand("quit", {})
                    else:
                        cmd = HudCommand("prompt", {"text": text, "session_uuid": controller.snapshot.active_session_uuid or session_uuid})
                    if cmd is not None:
                        await controller.handle_command(cmd)
    finally:
        await controller.stop()
        await orchestrator.shutdown()
    return errors.EXIT_SUCCESS


def show_engines(config: ModularConfig) -> int:
    impl_entries = sorted(
        (name, value) for name, value in config._settings.items() if name.endswith(".implementation")
    )
    print(build_rule_line("="))
    print(f"Active canonical engines ({len(impl_entries)} SPI slots)")
    print(build_rule_line("="))
    for name, value in impl_entries:
        slot = name.removeprefix("component.").removesuffix(".implementation")
        cls_name = str(value).rpartition(".")[2]
        print(f"{slot} -> {cls_name}")
    return errors.EXIT_SUCCESS


converse = run_conversation


def main(argv: Optional[Sequence[str]] = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s", stream=sys.stderr)
    parser = argparse.ArgumentParser(
        description="Modern Agent launcher",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="Exit codes: 0 ok, 10 path failure, 20 environment failure, 30 schema/config failure.",
    )
    parser.add_argument("--version", action="store_true", help="print project and package version")
    parser.add_argument("--register", action="store_true", help="register this project (needs PROJECT_INDEX_ROOT)")
    parser.add_argument("--config", action="store_true", help="show effective provider configuration")
    parser.add_argument("--list-engines", action="store_true", help="list active canonical engine implementations")
    parser.add_argument("--reset", action="store_true", help="delete sessions and shards (needs --yes)")
    parser.add_argument("--yes", action="store_true", help="confirm --reset")
    parser.add_argument("--pull-free-models", action="store_true", help="download all free OpenRouter models to data/free_models/")
    parser.add_argument("--prompt", default="", help="run one prompt then exit; omit for line-by-line stdin")
    parser.add_argument(
        "--hud",
        choices=("auto", "mobile", "desktop", "desktop-textual", "headless"),
        default=None,
        help="enable Tier 7 HUD presentation microkernel in the selected viewport mode",
    )
    parser.add_argument("--hud-format", choices=("text", "ndjson"), default="text", help="headless HUD output format")
    parser.add_argument("--alt-screen", choices=("default", "always", "never"), default=None, help="alt-screen policy override")
    parser.add_argument("--hud-replay", default="", help="validate and replay a .105a.bejson hud_replay ledger")
    parser.add_argument("--strict-hud", action="store_true", help="fail with exit 20 instead of degrading when requested HUD engine is unavailable")
    arguments = parser.parse_args(argv)

    if arguments.version:
        print(f"Modern_Agent_Design V{PROJECT_VERSION}-PKG{PACKAGE_VERSION}")
        return errors.EXIT_SUCCESS
    if arguments.register:
        return run_registration()
    if arguments.pull_free_models:
        return pull_free_models_command()
    if arguments.reset:
        return reset_runtime(arguments.yes)
    try:
        config = ModularConfig.from_file()
    except errors.AgentError as config_error:
        print(f"Configuration invalid: {config_error}")
        return errors.EXIT_SCHEMA_VALIDATION_FAILURE
    if arguments.config:
        return show_config(config)
    if arguments.list_engines:
        return show_engines(config)
    if arguments.hud_replay:
        try:
            return run_hud_replay_command(config, arguments.hud_replay, hud_format=arguments.hud_format, hud_mode=arguments.hud, strict_hud=arguments.strict_hud)
        except errors.AgentError as replay_error:
            print(f"HUD replay error {replay_error.code}: {replay_error}")
            return exit_code_for(replay_error, strict_hud=arguments.strict_hud)
    try:
        if arguments.hud is not None:
            return asyncio.run(
                run_hud_conversation(
                    config,
                    arguments.prompt,
                    hud_mode=arguments.hud,
                    hud_format=arguments.hud_format,
                    alt_screen_mode=arguments.alt_screen,
                    strict_hud=arguments.strict_hud,
                )
            )
        return asyncio.run(run_conversation(config, arguments.prompt))
    except errors.AgentError as agent_error:
        print(f"Agent error {agent_error.code}: {agent_error}")
        return exit_code_for(agent_error, strict_hud=arguments.strict_hud)
    except KeyboardInterrupt:
        print("Interrupted.")
        return 130
    except Exception as unexpected_error:
        LOGGER.exception("unhandled runtime error in run_agent.main")
        print(f"Unexpected internal error ({type(unexpected_error).__name__}). Check logs for details.")
        return errors.EXIT_ENVIRONMENT_FAILURE


if __name__ == "__main__":
    sys.exit(main())
