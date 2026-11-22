# Modern_Agent_Design (V10104-PKG104)

A config-routed agent runtime: hash-chained sessions, a supervised process group per tool call, a Gatekeeper that authorizes every action, and a swappable provider transport.

## Provider transports

| Transport | Select with | Notes |
|---|---|---|
| `DefaultProviderTransport` (REST) | default | Gemini REST with its own retry, breaker and key lookup |
| `AICoreTransport` | `component.provider.provider_transport.implementation` = `agent_core.engines.lib_bejson_modern_agent_provider_components.AICoreTransport` | Calls vendored AI_Core (`lib/AI_Core`, Release 301) for key rotation and model aliasing. Native tool calls on `geminirest`. |

`AICoreTransport` guarantees AI_Core never runs tools: every call passes `tool_loop_enabled=False`, and a startup self-check refuses a path that cannot carry tools. Tools run only through Gatekeeper, ToolExecutor and ProcessSupervisor.

### Tool channel
- `provider_tool_channel = native` (default): Gemini `functionCall`, passthrough parts echoed verbatim.
- `provider_tool_channel = xml` plus `provider_action_tags_enabled = true`: strict action tags for text-only providers (`exec`, `read_file`, `write_file`, `list_dir`). CDATA payloads, no entity decoding, fenced code, quotes, inline code and `<tool_output>` blocks are inert, and any malformed, truncated, unsupported or oversize tag rejects the whole response (error 257).

## Run
```bash
python3 run_agent.py --prompt "list the files here"
python3 run_agent.py --config      # effective provider settings
python3 run_agent.py --version
python3 run_agent.py --pull-free-models   # all free OpenRouter models -> data/free_models/
```
Exit codes: 0 ok, 10 path failure, 20 environment/credentials, 30 schema/config.

## Tests
```bash
python3 -m unittest discover -s dev/tests
```
133 tests. `test_phase7` (adapter, fail-closed), `test_phase8` (action tags + fuzz), `test_phase9` (end to end).

## Limits
Interactions (server-side state) is not supported by the adapter. OpenRouter and Groq are a separate AI_Core project.

## License
PolyForm Noncommercial 1.0.0. See `LICENSE`.

Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton
