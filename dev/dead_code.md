# Dead Code
- **Domains**: `[global, document, python, data_bejson, libraries_105]`
None currently open as of V10110-PKG134. Removed deprecated `dev/tools/generate_component_config.py`, pruned dead `104a` fallback branches in `lib_bejson_modern_agent_bejson_tools.py`, and cleaned unused imports across `agent_core/`. `AiCoreGeminiRestTransportEngine` is the active default provider transport; `StdlibGeminiRestTransportEngine` is retained as the zero-AI_Core standby fallback engine.
