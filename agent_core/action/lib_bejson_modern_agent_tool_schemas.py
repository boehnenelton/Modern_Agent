# Domains: [global, python, bejson105, libraries_105]
"""
lib_bejson_modern_agent_tool_schemas.py | Canonical BUILTIN_TOOL_DECLARATIONS schema catalog for all 34 hardened Gatekeeper-confined tools | 10110 | 2026-12-18 | Elton Boehnen - boehnenelton2024@gmail.com - boehnenelton2024.pages.dev - github.com/boehnenelton | c9d6cb42-d70f-484a-8132-07f6b6391569
"""
from agent_core.spi.lib_bejson_modern_agent_interfaces import ToolDeclaration

VERSION = 10110

BUILTIN_TOOL_DECLARATIONS = (
    ToolDeclaration(
        tool_name="bash",
        description_text="Execute a POSIX shell command inside the session workspace.",
        parameters_schema={
            "type": "object",
            "properties": {"command": {"type": "string"}},
            "required": ["command"],
        },
    ),
    ToolDeclaration(
        tool_name="read_file",
        description_text="Read UTF-8 text from a file inside the session workspace, optionally sliced by 1-indexed start_line and end_line.",
        parameters_schema={
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "start_line": {"type": "integer"},
                "end_line": {"type": "integer"},
            },
            "required": ["path"],
        },
        is_read_only=True,
    ),
    ToolDeclaration(
        tool_name="read_tail",
        description_text="Stream and read the last N lines (default 40, max 500) of a workspace file with bounded memory and output caps.",
        parameters_schema={
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "lines": {"type": "integer"},
            },
            "required": ["path"],
        },
        is_read_only=True,
    ),
    ToolDeclaration(
        tool_name="file_info",
        description_text="Inspect metadata for a workspace path: kind, byte size, UTC mtime, line count, and SHA-256 digest.",
        parameters_schema={
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
        },
        is_read_only=True,
    ),
    ToolDeclaration(
        tool_name="write_file",
        description_text="Atomically write UTF-8 text to a file inside the session workspace (snapshots prior copy automatically).",
        parameters_schema={
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "content": {"type": "string"},
            },
            "required": ["path", "content"],
        },
    ),
    ToolDeclaration(
        tool_name="append_file",
        description_text="Atomically append UTF-8 text to an existing or new workspace file with automatic pre-write backup.",
        parameters_schema={
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "content": {"type": "string"},
            },
            "required": ["path", "content"],
        },
    ),
    ToolDeclaration(
        tool_name="edit_file",
        description_text="Surgically replace old_text with new_text in an existing workspace file with automatic pre-write backup.",
        parameters_schema={
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "old_text": {"type": "string"},
                "new_text": {"type": "string"},
                "replace_all": {"type": "boolean"},
            },
            "required": ["path", "old_text", "new_text"],
        },
    ),
    ToolDeclaration(
        tool_name="copy_file",
        description_text="Copy a file within the confined workspace (snapshots overwritten destination automatically; set overwrite=true to replace).",
        parameters_schema={
            "type": "object",
            "properties": {
                "source": {"type": "string"},
                "destination": {"type": "string"},
                "overwrite": {"type": "boolean"},
            },
            "required": ["source", "destination"],
        },
    ),
    ToolDeclaration(
        tool_name="move_file",
        description_text="Move or rename a file within the confined workspace (snapshots source and any overwritten destination automatically).",
        parameters_schema={
            "type": "object",
            "properties": {
                "source": {"type": "string"},
                "destination": {"type": "string"},
                "overwrite": {"type": "boolean"},
            },
            "required": ["source", "destination"],
        },
    ),
    ToolDeclaration(
        tool_name="list_directory",
        description_text="List entries in a directory inside the session workspace.",
        parameters_schema={
            "type": "object",
            "properties": {"path": {"type": "string"}},
        },
        is_read_only=True,
    ),
    ToolDeclaration(
        tool_name="tree_view",
        description_text="Render a bounded recursive directory tree inside the session workspace.",
        parameters_schema={
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "depth": {"type": "integer"},
            },
        },
        is_read_only=True,
    ),
    ToolDeclaration(
        tool_name="find_files",
        description_text="Find files matching a glob pattern inside the session workspace.",
        parameters_schema={
            "type": "object",
            "properties": {
                "pattern": {"type": "string"},
                "path": {"type": "string"},
                "max_results": {"type": "integer"},
            },
            "required": ["pattern"],
        },
        is_read_only=True,
    ),
    ToolDeclaration(
        tool_name="fuzzy_find",
        description_text="Fuzzy-match file paths inside the session workspace by partial name, tokens, or subsequence.",
        parameters_schema={
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "path": {"type": "string"},
                "max_results": {"type": "integer"},
            },
            "required": ["query"],
        },
        is_read_only=True,
    ),
    ToolDeclaration(
        tool_name="search_text",
        description_text="Search UTF-8 workspace files for a regex or literal text pattern with bounded output.",
        parameters_schema={
            "type": "object",
            "properties": {
                "pattern": {"type": "string"},
                "path": {"type": "string"},
                "max_matches": {"type": "integer"},
                "regex": {"type": "boolean"},
            },
            "required": ["pattern"],
        },
        is_read_only=True,
    ),
    ToolDeclaration(
        tool_name="count_matches",
        description_text="Count regex or literal pattern occurrences per file and in total across a workspace path.",
        parameters_schema={
            "type": "object",
            "properties": {
                "pattern": {"type": "string"},
                "path": {"type": "string"},
                "regex": {"type": "boolean"},
            },
            "required": ["pattern"],
        },
        is_read_only=True,
    ),
    ToolDeclaration(
        tool_name="make_dir",
        description_text="Create a directory (and parents) inside the session workspace.",
        parameters_schema={
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
        },
    ),
    ToolDeclaration(
        tool_name="delete_file",
        description_text="Snapshot and delete a file inside the session workspace.",
        parameters_schema={
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
        },
    ),
    ToolDeclaration(
        tool_name="diff_file",
        description_text="Compute unified diff of a workspace file against its latest pre-write backup snapshot.",
        parameters_schema={
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
        },
        is_read_only=True,
    ),
    ToolDeclaration(
        tool_name="list_backups",
        description_text="List recent pre-write backup snapshots recorded in the workspace BEJSON 105a backup ledger.",
        parameters_schema={
            "type": "object",
            "properties": {"limit": {"type": "integer"}},
        },
        is_read_only=True,
    ),
    ToolDeclaration(
        tool_name="checkpoint",
        description_text="Save a named rollback checkpoint referencing current workspace backup snapshots.",
        parameters_schema={
            "type": "object",
            "properties": {"label": {"type": "string"}},
            "required": ["label"],
        },
    ),
    ToolDeclaration(
        tool_name="restore_file",
        description_text="Restore a file from a backup_id or rollback a named checkpoint.",
        parameters_schema={
            "type": "object",
            "properties": {"target": {"type": "string"}},
        },
    ),
    ToolDeclaration(
        tool_name="bejson_create",
        description_text="Create a new validated BEJSON 105a file from records_type and fields_json array (refuses to overwrite existing files).",
        parameters_schema={
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "records_type": {"type": "string"},
                "fields_json": {"type": "string"},
            },
            "required": ["path", "records_type", "fields_json"],
        },
    ),
    ToolDeclaration(
        tool_name="bejson_fields",
        description_text="Inspect Format_Version, Records_Type, row count, and typed Fields of a BEJSON file.",
        parameters_schema={
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
        },
        is_read_only=True,
    ),
    ToolDeclaration(
        tool_name="bejson_validate",
        description_text="Validate a BEJSON 105/105a/105SF file against vendored BEJSON_Core schema rules.",
        parameters_schema={
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
        },
        is_read_only=True,
    ),
    ToolDeclaration(
        tool_name="bejson_columns",
        description_text="Project selected columns and bounded row slices from a BEJSON file via O(1) field_map.",
        parameters_schema={
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "columns": {"type": "string"},
                "start_row": {"type": "integer"},
                "max_rows": {"type": "integer"},
            },
            "required": ["path"],
        },
        is_read_only=True,
    ),
    ToolDeclaration(
        tool_name="bejson_add_field",
        description_text="Backup, append a typed primitive field to a BEJSON file (null-padding existing rows), validate, and write atomically.",
        parameters_schema={
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "field_name": {"type": "string"},
                "field_type": {"type": "string"},
            },
            "required": ["path", "field_name", "field_type"],
        },
    ),
    ToolDeclaration(
        tool_name="bejson_set_value",
        description_text="Backup, type-check, validate, and atomically update one BEJSON cell by row_index and field_name.",
        parameters_schema={
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "row_index": {"type": "integer"},
                "field_name": {"type": "string"},
                "value": {"type": "string"},
            },
            "required": ["path", "row_index", "field_name", "value"],
        },
    ),
    ToolDeclaration(
        tool_name="bejson_add_row",
        description_text="Pre-validate, backup, and atomically append a typed row (JSON object or array) to a BEJSON file.",
        parameters_schema={
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "row_json": {"type": "string"},
            },
            "required": ["path", "row_json"],
        },
    ),
    ToolDeclaration(
        tool_name="bejson_delete_row",
        description_text="Pre-validate, backup, and atomically delete one row by 0-based row_index from a BEJSON file.",
        parameters_schema={
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "row_index": {"type": "integer"},
            },
            "required": ["path", "row_index"],
        },
    ),
    ToolDeclaration(
        tool_name="verify_python_syntax",
        description_text="Parse one Python file or a bounded directory of .py files using stdlib ast.parse without executing code.",
        parameters_schema={
            "type": "object",
            "properties": {"path": {"type": "string"}},
        },
        is_read_only=True,
    ),
    ToolDeclaration(
        tool_name="checklist_create",
        description_text="Create a persistent BEJSON 105a session checklist (tasks separated by ';' or newline).",
        parameters_schema={
            "type": "object",
            "properties": {
                "title": {"type": "string"},
                "tasks": {"type": "string"},
            },
            "required": ["title", "tasks"],
        },
    ),
    ToolDeclaration(
        tool_name="checklist_add",
        description_text="Append a task item to the active BEJSON 105a session checklist.",
        parameters_schema={
            "type": "object",
            "properties": {"task": {"type": "string"}},
            "required": ["task"],
        },
    ),
    ToolDeclaration(
        tool_name="checklist_check",
        description_text="Mark a session checklist task_id complete (or reopen with done=false).",
        parameters_schema={
            "type": "object",
            "properties": {
                "task_id": {"type": "integer"},
                "done": {"type": "boolean"},
            },
            "required": ["task_id"],
        },
    ),
    ToolDeclaration(
        tool_name="checklist_view",
        description_text="Display the active BEJSON 105a session checklist and completion counts.",
        parameters_schema={"type": "object", "properties": {}},
        is_read_only=True,
    ),
)
