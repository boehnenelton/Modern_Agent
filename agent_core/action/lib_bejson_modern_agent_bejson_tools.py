# Domains: [global, python, bejson105, libraries_105]
"""
lib_bejson_modern_agent_bejson_tools.py | Hardened token-efficient native strict BEJSON 105/105a/105SF CRUD: create, inspect, validate, project columns, add field, add/delete row, and validated cell update | 10109 | 2026-12-18 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | 3c7e9a15-6b42-4d80-a1f9-2e5b8c0d4f72
"""
from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any, List, Optional, Tuple

from agent_core.primitives.lib_bejson_modern_agent_core_bootstrap import (
    core_add_record_105,
    core_atomic_write,
    core_create_105a,
    core_define_field,
    core_get_field_map,
    core_load_file,
    ResilientPIDLock,
    core_validate,
)
from agent_core.primitives.lib_bejson_modern_agent_row_digest import (
    DIGEST_FIELD_SUFFIX,
    compute_row_digest,
    digest_field_name,
    row_values_excluding_digest,
)

VERSION = 10109
MAX_PROJECTED_ROWS = 200
MAX_BEJSON_TOOL_BYTES = 5 * 1024 * 1024
MAX_BEJSON_FIELDS = 64
IMMUTABLE_BEJSON_FIELDS = frozenset({"record_uuid", "row_digest"})


def _is_immutable_field(field_name: str) -> bool:
    name = str(field_name or "")
    return name in IMMUTABLE_BEJSON_FIELDS or name.endswith(DIGEST_FIELD_SUFFIX)


def _refresh_doc_row_digests(doc: dict, row_indices=None) -> None:
    """Recompute trailing *_row_sha256_digest column if present (SEC-11)."""
    try:
        dname = digest_field_name(doc)
    except ValueError:
        return
    fmap = core_get_field_map(doc)
    d_idx = fmap[dname]
    values = doc.get("Values", [])
    indices = range(len(values)) if row_indices is None else row_indices
    for idx in indices:
        if 0 <= idx < len(values) and isinstance(values[idx], list) and len(values[idx]) > d_idx:
            row = values[idx]
            row[d_idx] = compute_row_digest(str(row[0]), row_values_excluding_digest(doc, row))
ALLOWED_PRIMITIVE_TYPES = frozenset({"string", "integer", "number", "boolean"})
_IDENTIFIER_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_\-]{0,63}$")


def _reject_json_constant(token: str) -> Any:
    raise ValueError(f"non-standard JSON constant {token!r} is not allowed in BEJSON")


def _strict_json_loads(raw_text: str) -> Any:
    return json.loads(raw_text, parse_constant=_reject_json_constant)


def _check_bejson_file_readable(target_path: Path) -> Tuple[bool, str]:
    if not target_path.is_file():
        return False, f"file not found: {target_path.name}"
    try:
        file_size = target_path.stat().st_size
    except OSError as exc:
        return False, f"cannot stat {target_path.name}: {exc}"
    if file_size > MAX_BEJSON_TOOL_BYTES:
        return (
            False,
            f"file {target_path.name} ({file_size} bytes) exceeds {MAX_BEJSON_TOOL_BYTES} byte BEJSON tool cap",
        )
    return True, ""


def _coerce_typed_value(raw_value: Any, field_type: str) -> Tuple[bool, Any, str]:
    ft = str(field_type or "").lower()
    if raw_value is None:
        return True, None, ""
    if ft == "string":
        if isinstance(raw_value, (dict, list)):
            return True, json.dumps(raw_value, separators=(",", ":"), sort_keys=True), ""
        return True, str(raw_value), ""
    if ft == "boolean":
        if isinstance(raw_value, bool):
            return True, raw_value, ""
        s = str(raw_value).strip().lower()
        if s in ("true", "1", "yes"):
            return True, True, ""
        if s in ("false", "0", "no"):
            return True, False, ""
        return False, None, f"cannot coerce {raw_value!r} to boolean"
    if ft == "integer":
        if isinstance(raw_value, bool):
            return False, None, "boolean is not a valid integer"
        if isinstance(raw_value, float):
            if not math.isfinite(raw_value) or not raw_value.is_integer():
                return False, None, f"cannot losslessly coerce non-integer float {raw_value!r} to integer"
            return True, int(raw_value), ""
        if isinstance(raw_value, str):
            s = raw_value.strip()
            if "." in s:
                return False, None, f"cannot losslessly coerce decimal string {raw_value!r} to integer"
        try:
            return True, int(raw_value), ""
        except (TypeError, ValueError):
            return False, None, f"cannot coerce {raw_value!r} to integer"
    if ft == "number":
        if isinstance(raw_value, bool):
            return False, None, "boolean is not a valid number"
        try:
            val = float(raw_value)
        except (TypeError, ValueError):
            return False, None, f"cannot coerce {raw_value!r} to number"
        if not math.isfinite(val):
            return False, None, f"non-finite number {raw_value!r} is not valid JSON/BEJSON"
        return True, val, ""
    if isinstance(raw_value, float) and not math.isfinite(raw_value):
        return False, None, f"non-finite number {raw_value!r} is not valid JSON/BEJSON"
    return True, raw_value, ""


def _load_bejson_dict(target_path: Path, *, require_single_table: bool = True) -> Tuple[Optional[dict], str]:
    ok_sz, sz_err = _check_bejson_file_readable(target_path)
    if not ok_sz:
        return None, sz_err
    try:
        raw_text = target_path.read_text(encoding="utf-8")
        strict_doc = _strict_json_loads(raw_text)
    except Exception as exc:
        return None, f"unreadable BEJSON file: {exc}"
    if not isinstance(strict_doc, dict):
        return None, f"not a BEJSON object: {target_path.name}"
    doc = core_load_file(str(target_path))
    if not isinstance(doc, dict):
        doc = strict_doc
    if require_single_table:
        if not isinstance(doc.get("Fields", []), list) or not isinstance(doc.get("Values", []), list):
            return None, f"malformed BEJSON structure in {target_path.name}"
    return doc, ""


def inspect_bejson_fields(target_path: Path) -> Tuple[bool, str]:
    doc, err = _load_bejson_dict(target_path, require_single_table=True)
    if doc is None:
        return False, err
    fmt_ver = doc.get("Format_Version", "unknown")
    rec_types = doc.get("Records_Type", [])
    fields = doc.get("Fields", [])
    values = doc.get("Values", [])
    lines = [
        f"File: {target_path.name} | Format_Version: {fmt_ver} | Records_Type: {rec_types} | Rows: {len(values)}",
    ]
    for idx, f in enumerate(fields):
        if isinstance(f, dict):
            lines.append(f"  [{idx}] {f.get('name')} ({f.get('type')})")
    return True, "\n".join(lines)


def validate_bejson_file(target_path: Path) -> Tuple[bool, str]:
    """Validate a BEJSON document (105/105a/105SF) using vendored BEJSON_Core validator."""
    doc, err = _load_bejson_dict(target_path, require_single_table=False)
    if doc is None:
        return False, err
    fmt_ver = doc.get("Format_Version", "unknown")
    rec_types = doc.get("Records_Type", [])
    fields = doc.get("Fields", [])
    values = doc.get("Values", [])
    res = core_validate(doc)
    if str(fmt_ver) == "105SF":
        header = f"File: {target_path.name} | Format_Version: {fmt_ver} | Records_Type: {rec_types}"
    else:
        f_len = len(fields) if isinstance(fields, list) else 0
        v_len = len(values) if isinstance(values, list) else 0
        header = (
            f"File: {target_path.name} | Format_Version: {fmt_ver} | "
            f"Records_Type: {rec_types} | Fields: {f_len} | Rows: {v_len}"
        )
    if res.valid:
        return True, f"VALID | {header}"
    err_lines = [f"INVALID | {header} | Errors ({len(res.errors)}):"]
    for item in list(res.errors)[:20]:
        err_lines.append(f"  - {item}")
    return False, "\n".join(err_lines)


def project_bejson_columns(
    target_path: Path,
    columns: List[str],
    start_row: int = 0,
    max_rows: int = 50,
) -> Tuple[bool, str]:
    doc, err = _load_bejson_dict(target_path, require_single_table=True)
    if doc is None:
        return False, err
    fmap = core_get_field_map(doc)
    req_cols = [c.strip() for c in columns if c.strip()]
    if not req_cols:
        req_cols = [f["name"] for f in doc.get("Fields", []) if isinstance(f, dict) and "name" in f]
    missing = [c for c in req_cols if c not in fmap]
    if missing:
        return False, f"unknown column(s): {', '.join(missing)}"
    values = doc.get("Values", [])
    start = max(0, int(start_row))
    limit = max(1, min(MAX_PROJECTED_ROWS, int(max_rows)))
    sliced = values[start : start + limit]
    out_rows = []
    for offset, row in enumerate(sliced):
        if not isinstance(row, list):
            continue
        out_rows.append({
            "row": start + offset,
            **{c: (row[fmap[c]] if fmap[c] < len(row) else None) for c in req_cols},
        })
    header = f"Projected {len(out_rows)}/{len(values)} rows (start={start}) from {target_path.name}"
    return True, header + "\n" + json.dumps(out_rows, indent=2)


def validate_bejson_create(
    target_path: Path,
    records_type: str,
    raw_fields_json: Any,
) -> Tuple[bool, Optional[dict], str]:
    """Validate parameters and build an in-memory BEJSON 105a document without writing disk."""
    if target_path.exists():
        return False, None, f"refusing to overwrite existing file: {target_path.name}"
    rec_type = str(records_type or "").strip()
    if not _IDENTIFIER_RE.match(rec_type):
        return False, None, f"invalid records_type {rec_type!r}; must match [A-Za-z][A-Za-z0-9_-]{{0,63}}"
    parsed = raw_fields_json
    if isinstance(raw_fields_json, str):
        try:
            parsed = _strict_json_loads(raw_fields_json)
        except Exception as exc:
            return False, None, f"invalid fields_json: {exc}"
    if not isinstance(parsed, list) or not parsed:
        return False, None, "fields_json must be a non-empty JSON array of {name, type} objects"
    if len(parsed) > MAX_BEJSON_FIELDS:
        return False, None, f"fields_json exceeds maximum of {MAX_BEJSON_FIELDS} fields"
    seen: set[str] = set()
    field_specs: List[Tuple[str, str]] = []
    for idx, item in enumerate(parsed):
        if not isinstance(item, dict):
            return False, None, f"field[{idx}] must be a JSON object with 'name' and 'type'"
        fname = str(item.get("name", "")).strip()
        ftype = str(item.get("type", "")).strip().lower()
        if not _IDENTIFIER_RE.match(fname):
            return False, None, f"invalid field name {fname!r} at index {idx}"
        if _is_immutable_field(fname):
            return False, None, f"cannot declare reserved field name {fname!r}"
        if fname in seen:
            return False, None, f"duplicate field name {fname!r}"
        if ftype not in ALLOWED_PRIMITIVE_TYPES:
            return (
                False,
                None,
                f"invalid type {ftype!r} for field {fname!r}; 105a allows only {sorted(ALLOWED_PRIMITIVE_TYPES)}",
            )
        seen.add(fname)
        field_specs.append((fname, ftype))

    doc = core_create_105a(rec_type, [])
    for fname, ftype in field_specs:
        core_define_field(doc, fname, ftype)
    res = core_validate(doc)
    if not res.valid:
        return False, None, f"BEJSON validation failed: {res.errors}"
    return True, doc, ""


def create_bejson_file(target_path: Path, records_type: str, raw_fields_json: Any) -> Tuple[bool, str]:
    """Create a validated new BEJSON 105a file atomically under PID lock (no TOCTOU overwrite)."""
    target_path.parent.mkdir(parents=True, exist_ok=True)
    with ResilientPIDLock(str(target_path)):
        ok, doc, err = validate_bejson_create(target_path, records_type, raw_fields_json)
        if not ok or doc is None:
            return False, err
        core_atomic_write(str(target_path), doc)
        return True, f"created BEJSON 105a {target_path.name} (Records_Type={records_type}, Fields={len(doc['Fields'])})"


def validate_bejson_add_field(
    target_path: Path,
    field_name: str,
    field_type: str,
) -> Tuple[bool, Optional[dict], str, str, str]:
    """Validate appending a new typed field to a single-table BEJSON file without mutating disk."""
    doc, err = _load_bejson_dict(target_path, require_single_table=False)
    if doc is None:
        return False, None, "", "", err
    fmt_ver = str(doc.get("Format_Version", ""))
    if fmt_ver not in ("105", "105a"):
        return False, None, "", "", f"unsupported Format_Version {fmt_ver!r}; bejson_add_field requires strict BEJSON 105 or 105a"
    fields = doc.get("Fields", [])
    if not isinstance(fields, list) or not isinstance(doc.get("Values", []), list):
        return False, None, "", "", f"malformed BEJSON structure in {target_path.name}"
    if len(fields) >= MAX_BEJSON_FIELDS:
        return False, None, "", "", f"{target_path.name} already has {len(fields)} fields (max {MAX_BEJSON_FIELDS})"
    fname = str(field_name or "").strip()
    ftype = str(field_type or "").strip().lower()
    if not _IDENTIFIER_RE.match(fname):
        return False, None, "", "", f"invalid field name {fname!r}"
    if _is_immutable_field(fname):
        return False, None, "", "", f"cannot add reserved field name {fname!r}"
    existing_names = {str(f.get("name", "")) for f in fields if isinstance(f, dict)}
    if fname in existing_names:
        return False, None, "", "", f"field {fname!r} already exists in {target_path.name}"
    if ftype not in ALLOWED_PRIMITIVE_TYPES:
        return (
            False,
            None,
            "",
            "",
            f"invalid field type {ftype!r}; allowed primitive types: {sorted(ALLOWED_PRIMITIVE_TYPES)}",
        )
    return True, doc, fname, ftype, ""


def add_bejson_field(target_path: Path, field_name: str, field_type: str) -> Tuple[bool, str]:
    """Append a typed field to a BEJSON file under PID lock, refresh digests, validate, and write atomically."""
    with ResilientPIDLock(str(target_path)):
        ok, doc, fname, ftype, err = validate_bejson_add_field(target_path, field_name, field_type)
        if not ok or doc is None:
            return False, err
        core_define_field(doc, fname, ftype)
        _refresh_doc_row_digests(doc)
        res = core_validate(doc)
        if not res.valid:
            return False, f"BEJSON validation failed: {res.errors}"
        core_atomic_write(str(target_path), doc)
        return True, f"added field {fname} ({ftype}) to {target_path.name} (total fields={len(doc['Fields'])})"


def validate_bejson_delete_row(
    target_path: Path,
    row_index: int,
) -> Tuple[bool, Optional[dict], Optional[int], str]:
    """Validate deleting a row by 0-based row_index without mutating disk."""
    doc, err = _load_bejson_dict(target_path, require_single_table=False)
    if doc is None:
        return False, None, None, err
    fmt_ver = str(doc.get("Format_Version", ""))
    if fmt_ver not in ("105", "105a"):
        return False, None, None, f"unsupported Format_Version {fmt_ver!r}; bejson_delete_row requires strict BEJSON 105 or 105a"
    values = doc.get("Values", [])
    if not isinstance(values, list):
        return False, None, None, f"malformed BEJSON Values in {target_path.name}"
    r_idx = int(row_index)
    if r_idx < 0 or r_idx >= len(values):
        return False, None, None, f"row_index {r_idx} out of range (0..{max(0, len(values) - 1)})"
    return True, doc, r_idx, ""


def delete_bejson_row(target_path: Path, row_index: int) -> Tuple[bool, str]:
    """Delete one row from a BEJSON file under PID lock, validate, and write atomically."""
    with ResilientPIDLock(str(target_path)):
        ok, doc, r_idx, err = validate_bejson_delete_row(target_path, row_index)
        if not ok or doc is None or r_idx is None:
            return False, err
        doc["Values"].pop(r_idx)
        res = core_validate(doc)
        if not res.valid:
            return False, f"BEJSON validation failed: {res.errors}"
        core_atomic_write(str(target_path), doc)
        return True, f"deleted row[{r_idx}] from {target_path.name} (remaining rows={len(doc['Values'])})"


def validate_bejson_cell_update(
    target_path: Path,
    row_index: int,
    field_name: str,
    raw_value: Any,
) -> Tuple[bool, Optional[dict], Optional[int], Optional[int], Any, str]:
    """Validate a BEJSON cell update without mutating disk."""
    doc, err = _load_bejson_dict(target_path, require_single_table=False)
    if doc is None:
        return False, None, None, None, None, err
    fmt_ver = str(doc.get("Format_Version", ""))
    if fmt_ver not in ("105", "105a"):
        return False, None, None, None, None, f"unsupported Format_Version {fmt_ver!r}; bejson_set_value requires strict BEJSON 105 or 105a"
    if not isinstance(doc.get("Fields"), list) or not isinstance(doc.get("Values"), list):
        return False, None, None, None, None, f"malformed BEJSON structure in {target_path.name}"
    if _is_immutable_field(field_name):
        return False, None, None, None, None, f"cannot mutate immutable column {field_name!r}"
    fmap = core_get_field_map(doc)
    if field_name not in fmap:
        return False, None, None, None, None, f"unknown field {field_name!r} in {target_path.name}"
    col_idx = fmap[field_name]
    if col_idx == 0:
        return False, None, None, None, None, f"cannot mutate immutable column {field_name!r}"
    values = doc.get("Values", [])
    r_idx = int(row_index)
    if r_idx < 0 or r_idx >= len(values):
        return False, None, None, None, None, f"row_index {r_idx} out of range (0..{max(0, len(values) - 1)})"
    if not isinstance(values[r_idx], list) or col_idx >= len(values[r_idx]):
        return False, None, None, None, None, f"row[{r_idx}] does not have column index {col_idx}"
    field_def = next((f for f in doc.get("Fields", []) if isinstance(f, dict) and f.get("name") == field_name), {})
    ok, typed_val, err = _coerce_typed_value(raw_value, str(field_def.get("type", "")))
    if not ok:
        return False, None, None, None, None, err
    return True, doc, r_idx, col_idx, typed_val, ""


def set_bejson_cell_value(
    target_path: Path,
    row_index: int,
    field_name: str,
    raw_value: Any,
) -> Tuple[bool, str]:
    with ResilientPIDLock(str(target_path)):
        ok, doc, r_idx, col_idx, typed_val, err = validate_bejson_cell_update(
            target_path, row_index, field_name, raw_value
        )
        if not ok or doc is None or r_idx is None or col_idx is None:
            return False, err
        doc["Values"][r_idx][col_idx] = typed_val
        _refresh_doc_row_digests(doc, [r_idx])
        res = core_validate(doc)
        if not res.valid:
            return False, f"BEJSON validation failed: {res.errors}"
        core_atomic_write(str(target_path), doc)
        return True, f"updated {target_path.name} row[{r_idx}].{field_name} = {typed_val!r}"


def validate_bejson_row_append(
    target_path: Path,
    raw_row_json: Any,
) -> Tuple[bool, Optional[dict], Optional[List[Any]], str]:
    """Validate a new BEJSON row payload (JSON object or array) without mutating disk."""
    doc, err = _load_bejson_dict(target_path, require_single_table=False)
    if doc is None:
        return False, None, None, err
    fmt_ver = str(doc.get("Format_Version", ""))
    if fmt_ver not in ("105", "105a"):
        return False, None, None, f"unsupported Format_Version {fmt_ver!r}; bejson_add_row requires strict BEJSON 105 or 105a"
    fields = doc.get("Fields", [])
    if not isinstance(fields, list) or not fields or not isinstance(doc.get("Values", []), list):
        return False, None, None, f"no single-table Fields/Values defined in {target_path.name}"

    parsed = raw_row_json
    if isinstance(raw_row_json, str):
        try:
            parsed = _strict_json_loads(raw_row_json)
        except Exception as exc:
            return False, None, None, f"invalid row_json: {exc}"

    user_fields = []
    for f in fields:
        if not isinstance(f, dict):
            continue
        fname = str(f.get("name", ""))
        if _is_immutable_field(fname):
            continue
        user_fields.append((fname, str(f.get("type", ""))))

    coerced: List[Any] = []
    if isinstance(parsed, dict):
        allowed_names = {fn for fn, _ in user_fields}
        for key in parsed.keys():
            if _is_immutable_field(key):
                return False, None, None, f"cannot specify immutable column {key!r}"
            if key not in allowed_names:
                return False, None, None, f"unknown field {key!r} in {target_path.name}"
        for fname, ftype in user_fields:
            raw_val = parsed.get(fname, None)
            ok, typed_val, err = _coerce_typed_value(raw_val, ftype)
            if not ok:
                return False, None, None, f"field {fname!r}: {err}"
            coerced.append(typed_val)
    elif isinstance(parsed, list):
        if len(parsed) != len(user_fields):
            return (
                False,
                None,
                None,
                f"row_json array length {len(parsed)} does not match expected {len(user_fields)} field(s)",
            )
        for (fname, ftype), raw_val in zip(user_fields, parsed):
            ok, typed_val, err = _coerce_typed_value(raw_val, ftype)
            if not ok:
                return False, None, None, f"field {fname!r}: {err}"
            coerced.append(typed_val)
    else:
        return False, None, None, "row_json must be a JSON object or JSON array"

    return True, doc, coerced, ""


def append_bejson_row(target_path: Path, raw_row_json: Any) -> Tuple[bool, str]:
    """Validate and atomically append a typed row under PID lock, refreshing row digest if present."""
    with ResilientPIDLock(str(target_path)):
        ok, doc, coerced, err = validate_bejson_row_append(target_path, raw_row_json)
        if not ok or doc is None or coerced is None:
            return False, err
        # If document has trailing *_row_sha256_digest column, append placeholder then recompute
        has_digest = False
        try:
            digest_field_name(doc)
            has_digest = True
        except ValueError:
            has_digest = False
        row_payload = list(coerced)
        if has_digest:
            row_payload.append("")
        core_add_record_105(doc, row_payload)
        row_idx = len(doc.get("Values", [])) - 1
        if has_digest:
            _refresh_doc_row_digests(doc, [row_idx])
        res = core_validate(doc)
        if not res.valid:
            return False, f"BEJSON validation failed: {res.errors}"
        core_atomic_write(str(target_path), doc)
        return True, f"appended row[{row_idx}] to {target_path.name} (total rows={row_idx + 1})"
