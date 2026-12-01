"""
run_agent.py | Modern Agent launcher: --version --register --config --reset --help, one-shot or line-by-line turns | 10102 | 2026-11-17 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | 71c0e4a8-93d5-4b2f-8e16-a5f2d0c9b374
Exit codes: 0 success, 10 path/picker failure, 20 environment (credentials) failure, 30 schema/config validation failure.
"""
import argparse
import asyncio
import logging
import os
import shutil
import subprocess
import sys
from pathlib import Path

SCRIPT_PATH = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_PATH))
sys.dont_write_bytecode = True

from agent_core import lib_bejson_modern_agent_errors as errors  # noqa: E402
from agent_core.primitives.lib_bejson_modern_agent_config import ModularConfig  # noqa: E402

PROJECT_VERSION = "10109"
PACKAGE_VERSION = "113"
COLUMNS = 49
LOGGER = logging.getLogger("modern_agent.run")
SECRET_MARKERS = ("key", "token", "secret", "password")


def build_rule_line(character: str = "-") -> str:
    return character * COLUMNS


rule = build_rule_line


def exit_code_for(error: errors.AgentError) -> int:
    if error.code == errors.E_AGENT_AUTH_MISSING:
        return errors.EXIT_ENVIRONMENT_FAILURE
    if error.code in (errors.E_AGENT_PROVIDER_CAPABILITY_MISSING, errors.E_AGENT_ENGINE_PATH_REJECTED,
                      errors.E_AGENT_ENGINE_DISABLED, errors.E_AGENT_GATE_DISABLED_CASCADE):
        return errors.EXIT_SCHEMA_VALIDATION_FAILURE
    return errors.EXIT_SCHEMA_VALIDATION_FAILURE if error.code == errors.EXIT_SCHEMA_VALIDATION_FAILURE else 1


def show_config(config: ModularConfig) -> int:
    print(build_rule_line("="))
    print("Effective configuration (secrets hidden)")
    print(build_rule_line("="))
    for name, value in sorted(config._settings.items()):  # read-only display
        if name.startswith(("provider_", "component.provider", "subsystem.provider", "max_tool")):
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
    output_path = SCRIPT_PATH / "data" / "free_models" / "openrouter_free_models.104a.bejson"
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
    provider.credential_resolver.resolve()  # fail early with exit 20 when credentials are missing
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



def show_engines(config: ModularConfig) -> int:
    print(build_rule_line("="))
    print("Active canonical engines (23 SPI slots)")
    print(build_rule_line("="))
    for name, value in sorted(config._settings.items()):
        if name.endswith(".implementation"):
            slot = name.removeprefix("component.").removesuffix(".implementation")
            cls_name = str(value).rpartition(".")[2]
            print(f"{slot} -> {cls_name}")
    return errors.EXIT_SUCCESS


converse = run_conversation

def main(argv=None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s", stream=sys.stderr)
    parser = argparse.ArgumentParser(description="Modern Agent launcher", formatter_class=argparse.RawDescriptionHelpFormatter,
                                     epilog="Exit codes: 0 ok, 10 path failure, 20 environment failure, 30 schema/config failure.")
    parser.add_argument("--version", action="store_true", help="print project and package version")
    parser.add_argument("--register", action="store_true", help="register this project (needs PROJECT_INDEX_ROOT)")
    parser.add_argument("--config", action="store_true", help="show effective provider configuration")
    parser.add_argument("--list-engines", action="store_true", help="list active canonical engine implementations")
    parser.add_argument("--reset", action="store_true", help="delete sessions and shards (needs --yes)")
    parser.add_argument("--yes", action="store_true", help="confirm --reset")
    parser.add_argument("--pull-free-models", action="store_true", help="download all free OpenRouter models to data/free_models/")
    parser.add_argument("--prompt", default="", help="run one prompt then exit; omit for line-by-line stdin")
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
    try:
        return asyncio.run(run_conversation(config, arguments.prompt))
    except errors.AgentError as agent_error:
        print(f"Agent error {agent_error.code}: {agent_error}")
        return exit_code_for(agent_error)


if __name__ == "__main__":
    sys.exit(main())
