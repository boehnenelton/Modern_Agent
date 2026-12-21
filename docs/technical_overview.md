# Technical Overview
- **Domains**: `[global, document, python, data_bejson, libraries_105]`
agent_core/engines/lib_bejson_modern_agent_ai_core_transport / AICoreProviderTransport (credential_resolver, ai_core_dispatcher, tool_channel, action_tags_enabled)
agent_core/engines/lib_bejson_modern_agent_ai_core_transport / build_ai_core_payload (request)
agent_core/engines/lib_bejson_modern_agent_ai_core_transport / map_envelope (envelope, request)
agent_core/engines/lib_bejson_modern_agent_ai_core_transport / verify_ready ()
agent_core/provider/lib_bejson_modern_agent_action_tags / parse_action_tags (text, max_tags, max_payload_bytes, response_was_truncated)
agent_core/provider/lib_bejson_modern_agent_action_tags / render_action_tag (tool_name, arguments)
agent_core/provider/lib_bejson_modern_agent_action_tags / wrap_tool_output (tool_name, call_identifier, output_text)
agent_core/process/lib_bejson_modern_agent_process_group / wait_for_root_exit (process)
run_agent.py / main (argv)
agent_core/provider/lib_bejson_modern_agent_free_models / pull_free_models (output_path, url, fetcher, timeout_seconds, max_attempts)
agent_core/provider/lib_bejson_modern_agent_free_models / is_free_model (model_record)
run_agent.py / pull_free_models_command ()
agent_core/registry/lib_bejson_modern_agent_hud_composer / compose_hud_stack (router, config, ..., strict_hud)
agent_core/hud/lib_bejson_modern_agent_hud_controller / HudController, RenderScheduler
agent_core/hud/lib_bejson_modern_agent_hud_confirmation_bridge / HudConfirmationBridge
agent_core/hud/lib_bejson_modern_agent_hud_reducer / reduce_hud_state (snapshot, event)
agent_core/hud/lib_bejson_modern_agent_hud_replay / HudReplayLedger, load_and_validate_replay_events, replay_hud_ledger
agent_core/hud/lib_bejson_modern_agent_hud_terminal_guard / TerminalGuard
agent_core/engines/hud/lib_bejson_modern_agent_engine_hud_bus_async / AsyncRingTelemetryBusEngine
agent_core/engines/hud/lib_bejson_modern_agent_engine_hud_mobile_tuipref / MobileTuiPrefHudEngine
agent_core/engines/hud/lib_bejson_modern_agent_engine_hud_desktop_decstbm / DesktopDecstbmHudEngine
agent_core/engines/hud/lib_bejson_modern_agent_engine_hud_desktop_textual / DesktopTextualHudEngine
agent_core/engines/hud/lib_bejson_modern_agent_engine_hud_headless_cli / HeadlessCliHudEngine
