# NewAgent Command Usage Summary Report & Complete XML Command Reference
- **Domains**: `[global, document, python, data_bejson, libraries_105]`

**Report ID:** `NEWAGENT-CMD-XML-REF-2026-12-08`  
**Target Repository:** `/storage/emulated/0/Admin/Dev/Repos/NewAgent` (`V4.1.0-PKG143`, restored `2026-12-08`)  
**Primary Sources Analyzed:** `lib/lib_bejson_newagent_actions.py` (`v2.11.0`, 2,704 lines), `lib/lib_bejson_newagent_commands.py`, `lib/lib_bejson_newagent_engine_interactions.py`, `config/help.bejson` (43 slash commands), `config/hooks.bejson`, `config/triggers.bejson`  
**Date:** 2026-12-08  
**Author:** Antigravity (for Elton Boehnen · `boehnenelton2024@gmail.com`)  
**License:** PolyForm-Noncommercial-1.0.0  

---

## 1. Executive Summary: How NewAgent's Command Architecture Works

`NewAgent` (`V4.1.0-PKG143`) operates a **dual-surface command architecture** separating **User Control Commands** (43 interactive `/slash` commands) from **AI Agent Action Commands** (41 XML action tags executed sequentially in a gated queue).

### Key Architectural Characteristics
1. **Two Provider Execution Channels Sharing One Action Core:**
   - **REST Mode** (Gemini REST + OpenRouter): The model emits raw XML action tags directly in its response text. `parse_actions()` extracts up to **10 chained actions per turn**, ignoring tags inside Markdown fenced code blocks or inline backticks.
   - **Interactions Mode** (`lib_bejson_newagent_engine_interactions.py`): The exact same underlying `do_*` Python handlers are compiled into native Gemini `/v1beta/interactions` function declarations via `build_tool_declarations(do_map, scope="all"|"shell_only")` (cycled by `/toolscope`).
2. **Multi-Format Fallback Parser (`parse_actions`):**
   - Even though the system prompt instructs models to emit raw XML tags directly, `lib_bejson_newagent_actions.py` includes defensive fallback parsers (`_TOOL_CALL_BLOCK_PATTERN`, `_BRACKET_CALL_SPLIT_PATTERN`, `_DOTS_CALL_BLOCK_PATTERN`) that normalize stray `<|tool_call_start|>`, `<tool_call>`, `[tag(args)]`, or dots-style function blocks into canonical `{"tag", "attrs", "content"}` action dicts via `_map_tool_call_to_action()`.
3. **Sequential Execution Queue with Safety Gates (`run_action_queue`):**
   - **Pre-Action & Post-Action Hooks:** Consults `config/hooks.bejson` before and after each action.
   - **Dry-Run & Confirmation Gates:** `/dryrun` simulates mutating actions (`exec`, `exec_bg`, `write_file`, `edit_file`, `make_dir`, `delete_file`, `copy_file`, `restore_file`, `agy_skill` exec); `/gate` pauses risky actions for explicit user approval.
   - **Denylist & Output Caps:** Both foreground `<exec>` and background `<exec_bg>` check `is_command_denylisted(cmd, config["exec_denylist"])` and cap stdout/stderr via `exec_output_cap_bytes`.
   - **Persistent Foreground Shell State:** Foreground `<exec>` propagates `cwd` (`ctx["_cwd"]`) and environment changes (`ctx["_shell_env"]`) across turns; `<exec_bg>` snapshots `cwd` and `shell_env` at spawn time to avoid race conditions.
   - **Halt-on-Error Propagation:** Any action returning `[ERROR]`, `[BLOCKED]`, or `[TIMEOUT]` is coerced to `exit_code = 1`, halting the remaining queued actions immediately so failed steps never cascade.
   - **Structured Observation Feedback:** `assemble_results_payload()` wraps every result into:
     ```xml
     <{action_type}_result>
     source: {source}
     exit_code: {exit_code}
     {output}
     </{action_type}_result>
     ```
4. **Autonomous Multi-Turn Continuation:**
   - Controlled by `/ac` (`auto_continue`) and explicit `<request_continue>reason</request_continue>` (sets `ctx["_continue_requested"] = True`), guarded against infinite loops by auto-continue guards.

---

## 2. Complete XML Command List (All 41 `_VALID_ACTION_TAGS`)

Every tag below is registered in `_VALID_ACTION_TAGS` (`lib/lib_bejson_newagent_actions.py` lines 1717–1728) and dispatched in `run_action_queue()` (lines 2340–2617).

### 2.1 Shell & Background Process Control (5 Tags)

| # | XML Syntax | Self-Closing | Dry-Run / Denylist | Purpose & Behavior |
| :-: | :--- | :---: | :---: | :--- |
| 1 | `<exec>cmd</exec>` | No | Both | Executes a foreground bash command in `cwd`; updates persistent `cwd` and `_shell_env`; triggers stale checklist cleanup on `cd`. |
| 2 | `<exec_bg>cmd</exec_bg>` | No | Both | Spawns an async background shell process via `TaskManager.spawn_task()` with snapshot `cwd`/`_shell_env`; returns `task-N` ID. |
| 3 | `<task_status>task_id</task_status>` | No | Read-Only | Queries status (`RUNNING`/`DONE`), return code, and buffered output chunks of a background task. |
| 4 | `<task_kill>task_id</task_kill>` | No | Mutating | Terminates a running background task by `task_id`. |
| 5 | `<task_list/>` or `<task_list></task_list>` | Yes | Read-Only | Lists all tracked background tasks and their current states. |

### 2.2 Filesystem Read, Inspect & Search (7 Tags)

| # | XML Syntax | Self-Closing | Purpose & Behavior |
| :-: | :--- | :---: | :--- |
| 6 | `<read_file>path</read_file>` | No | Reads file content relative to `cwd` (or absolute path). |
| 7 | `<list_dir>path</list_dir>` | No | Lists directory entries in `path` (defaults to `cwd`). |
| 8 | `<tree_view depth="3">path</tree_view>` | No | Renders a recursive directory tree up to `depth` (default `3`, minimum `1`). |
| 9 | `<diff_file>path</diff_file>` | No | Computes unified diff of `path` against its last backup snapshot. |
| 10 | `<find_files>pattern</find_files>` | No | Searches for files matching glob/name pattern under `cwd`. |
| 11 | `<search_text>pattern</search_text>` | No | Searches file contents under `cwd` for text/regex pattern (output-capped). |
| 12 | `<fuzzy_find>query</fuzzy_find>` | No | Performs fuzzy filename matching under `cwd` for quick path discovery. |

### 2.3 Filesystem Write, Edit, Backup & Rollback (7 Tags)

| # | XML Syntax | Self-Closing | Dry-Run | Purpose & Behavior |
| :-: | :--- | :---: | :---: | :--- |
| 13 | `<write_file path="...">content</write_file>` | No | Yes | Backs up existing file (if present) and writes full UTF-8 content to `path`. |
| 14 | `<edit_file path="..."><old>old</old><new>new</new></edit_file>` | No | Yes | Surgical search-and-replace edit using nested `<old>` and `<new>` blocks; records backup first. |
| 15 | `<make_dir>path</make_dir>` | No | Yes | Creates directory (and parent directories) at `path`. |
| 16 | `<delete_file>path</delete_file>` | No | Yes | Backs up and deletes the file at `path`. |
| 17 | `<copy_file src="..." dst="..."/>` | Yes | Yes | Copies file from `src` to `dst` (also supports paired `<copy_file ...></copy_file>`). |
| 18 | `<restore_file>backup_id</restore_file>` | No | Yes | Restores a single file from its backup snapshot ID (`backup_log.bejson`). |
| 19 | `<checkpoint>label</checkpoint>` | No | No | Saves a named rollback checkpoint grouping live backup IDs in `checkpoints.bejson` (restorable via `/rollback <label>`). |

### 2.4 Native BEJSON Schema & Record Manipulation (8 Tags)

All BEJSON tags validate via `lib_bejson_Core_bejson_validator` and write atomically via `bejson_core_atomic_write` using O(1) field maps.

| # | XML Syntax | Attributes | Purpose & Behavior |
| :-: | :--- | :--- | :--- |
| 20 | `<bejson_create path="..." version="104a" records_type="MyType">[{"name":"id","type":"string"}]</bejson_create>` | `path`, `version` (`104`/`104a`/`104db`), `records_type` or `record_types` | Creates a **new** validated BEJSON file (rejects invalid types or complex types in `104a`; refuses to overwrite existing files). |
| 21 | `<bejson_fields>path</bejson_fields>` | None | Inspects and lists all declared `Fields` (names and types) of a BEJSON file. |
| 22 | `<bejson_add_field path="...">{"name":"x","type":"string"}</bejson_add_field>` | `path` | Appends a new typed field to `Fields` and null-pads existing rows. |
| 23 | `<bejson_delete_field path="...">field_name</bejson_delete_field>` | `path` | Removes a field and its corresponding column across all `Values` rows. |
| 24 | `<bejson_create_record path="...">["val1", 2, true]</bejson_create_record>` | `path` | Validates and appends a new record row to `Values`. |
| 25 | `<bejson_delete_record path="..." row="N"></bejson_delete_record>` | `path`, `row` | Deletes row index `N` from `Values`. |
| 26 | `<bejson_set_value path="..." row="N" field="name">new_val</bejson_set_value>` | `path`, `row`, `field` (or `col`) | Type-checked update of a single cell by field name (or column index). |
| 27 | `<bejson_columns path="..." columns="col1,col2" rows="0-9"></bejson_columns>` | `path`, `columns`, `rows` (optional, max 200) | Token-efficient column projection via field map; avoids reading entire large BEJSON files. |

### 2.5 Persistent Checklists & JobMaker Integration (5 Tags)

| # | XML Syntax | Self-Closing | Purpose & Behavior |
| :-: | :--- | :---: | :--- |
| 28 | `<checklist_create title="Job name">task 1; task 2; task 3</checklist_create>` | No | Creates a persistent BEJSON checklist in `cwd`; auto-injected into context while incomplete and auto-cleaned 24h after completion. |
| 29 | `<checklist_check path="checklist_x.bejson" task_id="1"></checklist_check>` | No | Marks task `task_id` complete in the specified checklist. |
| 30 | `<checklist_add path="checklist_x.bejson">new task</checklist_add>` | No | Appends a new task to an existing checklist. |
| 31 | `<checklist_view path="checklist_x.bejson"></checklist_view>` | No | Displays all tasks and completion states of the checklist. |
| 32 | `<job_task_done id="task_id"/>` | Yes | Marks `task_id` complete in the user-started active JobMaker job; auto-archives to `jobs/complete` when all tasks finish. |

### 2.6 Persistent Directory Context, HTML Reports & Changelogs (4 Tags)

| # | XML Syntax | Attributes | Purpose & Behavior |
| :-: | :--- | :--- | :--- |
| 33 | `<context_set section="Purpose">Text...</context_set>` | `section` | Upserts a named standing-context section into `cwd/context.bejson` (auto-injected on every future turn in that directory). |
| 34 | `<html_report title="...">body</html_report>` | `title` | Creates a styled standalone HTML report in `cwd`. |
| 35 | `<html_report_append path="report_x.html">more</html_report_append>` | `path` | Appends a new section to an existing HTML report. |
| 36 | `<project_log version="v1.2.3">notes</project_log>` | `version` | Walks upward from `cwd` to locate `.bejson_project.json` and appends a changelog entry. |

### 2.7 Network, Environment, TTS, Autonomy & Skills (5 Tags)

| # | XML Syntax | Self-Closing | Purpose & Behavior |
| :-: | :--- | :---: | :--- |
| 37 | `<http_get>url</http_get>` | No | Fetches text content from an HTTP/HTTPS URL. |
| 38 | `<env_get>VAR_NAME</env_get>` | No | Reads a non-secret environment variable value. |
| 39 | `<speak>text</speak>` | No | Dispatches text-to-speech output (`termux-tts-speak` / local TTS sink). |
| 40 | `<request_continue>reason</request_continue>` | No | Requests an autonomous follow-up turn (`ctx["_continue_requested"] = True`). |
| 41 | `<agy_skill name="..." action="list|info|exec" script="..."/>` | Yes | Interacts with the config-gated Antigravity (`agy`) skills layer (`list`, `info`, or dry-run-aware `exec`). |

---

## 3. Interactive User Slash Commands Summary (43 Commands in `config/help.bejson`)

| Category | Commands |
| :--- | :--- |
| **General (8)** | `/help [topic\|cmd]`, `/about`, `/status`, `/stats`, `/config`, `/clear`, `/cls`, `/exit` |
| **Models & Engines (4)** | `/model [num\|id\|sync]`, `/engine` (REST ↔ Interactions), `/toolscope` (`all` ↔ `shell_only`), `/resumemode` |
| **API Keys (1)** | `/keys [deactivate\|flag\|unflag\|ledger]` (always hash-addressed, never raw key) |
| **Files & Rollback (6)** | `/cd <path>`, `/goto <path>`, `/backups`, `/restore <id>`, `/checkpoints`, `/rollback <lbl>` |
| **Session & Logs (4)** | `/history`, `/export [path]`, `/sessions`, `/logs2md [path]` |
| **Context & Memory (7)** | `/ctxlog [n]`, `/budget [name val]`, `/observer`, `/init`, `/amnesia`, `/rebirth`, `/geminimd [on\|off\|status]` |
| **Input & Output (6)** | `/ml`, `/spk`, `/snip [cmd]`, `/feed`, `/speak`, `/ac` |
| **Safety & Debug (3)** | `/dryrun`, `/gate`, `/debug` |
| **Jobs & Skills (4)** | `/jobs`, `/jobstart <name>`, `/skills [on\|off\|list\|info]`, `/cfgmenu [1-7\|get\|set\|toggle\|validate\|probe]` |

---

## 4. High-Value Patterns to Carry Forward to `Modern_Agent`

Comparing `NewAgent`'s 41-tag command suite against `Modern_Agent`'s current 4-tool executor (`bash`, `read_file`, `write_file`, `list_directory`) highlights the exact tools that deliver the highest leverage when wrapped behind `Modern_Agent`'s HMAC-SHA256 `Gatekeeper`:

1. **Surgical File Editing & Inspection (`edit_file`, `tree_view`, `find_files`, `search_text`, `diff_file`):** Eliminates full-file rewrites and reduces shell-command abuse for routine code inspection.
2. **Token-Efficient Native BEJSON Tools (`bejson_create`, `bejson_fields`, `bejson_columns`, `bejson_set_value`):** Prevents reading multi-thousand-line BEJSON files into context and guarantees schema validity before hitting disk.
3. **Checkpoint & Rollback Primitives (`checkpoint`, `restore_file`):** Pairs naturally with `Modern_Agent`'s `AtomicWriterInterface` and hash-chained audit shards.
4. **Persistent Working Memory & Multi-Step Tracking (`checklist_*`, `context_set`, `request_continue`):** Lets `Modern_Agent` track multi-step plans across turns without bloating the prompt or losing state.
5. **Dual-Channel Parity (`REST XML` + `Interactions native function_call`):** `NewAgent`'s pattern of routing both XML tags and native function calls into the exact same underlying `do_*` executor functions avoids duplicating validation, gating, or logging logic.

---

*Generated from direct inspection of `/storage/emulated/0/Admin/Dev/Repos/NewAgent` (`V4.1.0-PKG143`).*  
*Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton*
