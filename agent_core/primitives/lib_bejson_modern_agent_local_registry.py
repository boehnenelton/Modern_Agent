# Domains: [global, python, bejson105, libraries_105]
"""
lib_bejson_modern_agent_local_registry.py | Local-first BEJSON 105a subfolder registry logger & project registration store (data/registry/) | 10110 | 2026-12-27 | Elton Boehnen - boehnenelton2024@gmail.com - boehnenelton2024.pages.dev - github.com/boehnenelton | 7a4c91d2-6b3e-4f88-9a21-5d8e2c7f3b04
"""
from __future__ import annotations

import json
import logging
import platform
from pathlib import Path
from typing import Any, Dict, Optional

from agent_core.primitives.lib_bejson_modern_agent_core_bootstrap import (
    PROJECT_ROOT_PATH,
    ResilientPIDLock,
    core_add_record_105,
    core_atomic_write,
    core_create_105a,
    core_define_field,
    core_get_field_map,
    core_load_file,
    utc_now_iso,
)

VERSION = 10110
LOGGER = logging.getLogger("modern_agent.local_registry")

DEFAULT_LOCAL_REGISTRY_SUBDIR = "data/registry"
LOCAL_REGISTRY_LOG_FILENAME = "registry_log.105a.bejson"
LOCAL_PROJECT_REG_FILENAME = "project_registration.105a.bejson"


def _read_config_value(config: Any, key: str, default: Any) -> Any:
    if config is None:
        return default
    getter = getattr(config, "get", None)
    if callable(getter):
        val = getter(key, default)
        return default if val is None else val
    return default


def resolve_local_registry_dir(
    project_root: Path = PROJECT_ROOT_PATH,
    config: Any = None,
) -> Path:
    """Resolve and create the confined local registry subfolder (default: <project_root>/data/registry)."""
    root = Path(project_root).resolve()
    configured = str(_read_config_value(config, "registry.local_dir", DEFAULT_LOCAL_REGISTRY_SUBDIR) or "").strip()
    if not configured:
        configured = DEFAULT_LOCAL_REGISTRY_SUBDIR

    raw_path = Path(configured)
    if raw_path.is_absolute():
        candidate = raw_path.resolve()
    else:
        candidate = (root / raw_path).resolve()

    try:
        candidate.relative_to(root)
    except ValueError:
        LOGGER.warning(
            "registry.local_dir %r escapes project root %s; falling back to %s",
            configured,
            root,
            DEFAULT_LOCAL_REGISTRY_SUBDIR,
        )
        candidate = (root / DEFAULT_LOCAL_REGISTRY_SUBDIR).resolve()

    candidate.mkdir(parents=True, exist_ok=True)
    return candidate


def _read_project_manifest(project_root: Path) -> Dict[str, str]:
    manifest_path = Path(project_root) / "bejson_project.json"
    info = {
        "project_name": "Modern_Agent_Design",
        "project_version": str(VERSION),
        "package_version": "",
        "project_guid": "GUID_PLACEHOLDER",
    }
    if not manifest_path.is_file():
        return info
    try:
        doc = core_load_file(str(manifest_path))
        if isinstance(doc, dict) and isinstance(doc.get("Values"), list) and doc["Values"]:
            fmap = core_get_field_map(doc)
            row = doc["Values"][0]
            for field_key, out_key in (
                ("Project_Name", "project_name"),
                ("Project_Version", "project_version"),
                ("Package_Version", "package_version"),
                ("Project_GUID", "project_guid"),
            ):
                col = fmap.get(field_key)
                if col is not None and col < len(row) and row[col] is not None:
                    info[out_key] = str(row[col])
    except Exception as exc:
        LOGGER.warning("Unable to read bejson_project.json for local registry metadata: %s", exc)
    return info


def _build_registry_log_document() -> Dict[str, Any]:
    doc = core_create_105a(
        "LocalRegistryEvent",
        [],
        Schema_Version="1.0.0",
        Registry_Scope="local_subfolder",
    )
    core_define_field(doc, "event_type", "string")
    core_define_field(doc, "status", "string")
    core_define_field(doc, "project_name", "string")
    core_define_field(doc, "project_version", "string")
    core_define_field(doc, "package_version", "string")
    core_define_field(doc, "host_platform", "string")
    core_define_field(doc, "local_path", "string")
    core_define_field(doc, "details_json", "string")
    core_define_field(doc, "recorded_at_utc", "string")
    return doc


def record_local_registry_event(
    event_type: str,
    details: Optional[Dict[str, Any]] = None,
    *,
    project_root: Path = PROJECT_ROOT_PATH,
    config: Any = None,
    status: str = "OK",
    filename: str = LOCAL_REGISTRY_LOG_FILENAME,
) -> Path:
    """Atomically append a local registry log event inside the project's data/registry/ subfolder."""
    root = Path(project_root).resolve()
    registry_dir = resolve_local_registry_dir(root, config=config)
    log_path = registry_dir / filename
    manifest = _read_project_manifest(root)
    host_sig = f"{platform.system()}-{platform.machine()}".strip("-") or "unknown"
    details_str = json.dumps(details or {}, sort_keys=True, default=str)

    with ResilientPIDLock(str(log_path)):
        doc = core_load_file(str(log_path)) if log_path.is_file() else None
        if not isinstance(doc, dict) or "Fields" not in doc or "Values" not in doc:
            doc = _build_registry_log_document()
        core_add_record_105(
            doc,
            [
                str(event_type),
                str(status),
                manifest["project_name"],
                manifest["project_version"],
                manifest["package_version"],
                host_sig,
                str(root),
                details_str,
                utc_now_iso(),
            ],
        )
        core_atomic_write(str(log_path), doc)
    return log_path


def register_project_locally(
    *,
    project_root: Path = PROJECT_ROOT_PATH,
    config: Any = None,
) -> Dict[str, Any]:
    """Record project registration locally inside data/registry/ (default cross-device behavior)."""
    root = Path(project_root).resolve()
    registry_dir = resolve_local_registry_dir(root, config=config)
    reg_path = registry_dir / LOCAL_PROJECT_REG_FILENAME
    manifest = _read_project_manifest(root)
    host_sig = f"{platform.system()}-{platform.machine()}".strip("-") or "unknown"
    now_utc = utc_now_iso()

    doc = core_create_105a(
        "LocalProjectRegistration",
        [],
        Schema_Version="1.0.0",
        Registry_Scope="local_subfolder",
        Updated_At_UTC=now_utc,
    )
    core_define_field(doc, "project_name", "string")
    core_define_field(doc, "project_version", "string")
    core_define_field(doc, "package_version", "string")
    core_define_field(doc, "project_guid", "string")
    core_define_field(doc, "local_project_path", "string")
    core_define_field(doc, "host_platform", "string")
    core_define_field(doc, "registered_at_utc", "string")
    core_add_record_105(
        doc,
        [
            manifest["project_name"],
            manifest["project_version"],
            manifest["package_version"],
            manifest["project_guid"],
            str(root),
            host_sig,
            now_utc,
        ],
    )

    with ResilientPIDLock(str(reg_path)):
        core_atomic_write(str(reg_path), doc)

    log_path = record_local_registry_event(
        "PROJECT_REGISTER",
        {
            "registration_file": str(reg_path.relative_to(root)),
            "project_guid": manifest["project_guid"],
        },
        project_root=root,
        config=config,
        status="OK",
    )
    return {
        "registry_dir": str(registry_dir),
        "registration_path": str(reg_path),
        "log_path": str(log_path),
        "project_name": manifest["project_name"],
        "project_version": manifest["project_version"],
        "package_version": manifest["package_version"],
        "host_platform": host_sig,
        "registered_at_utc": now_utc,
    }
