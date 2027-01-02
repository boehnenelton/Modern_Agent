# Domains: [global, python, bejson105, libraries_105]
"""
lib_bejson_modern_agent_free_models.py | Pull every free OpenRouter model from the public models API into a BEJSON 105a file (atomic write, fail loudly) | 10110 | 2026-12-18 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | fbcb6e89-9a0f-4e8b-8052-bb56d89bc518
Source is GET /api/v1/models (the data behind the website's model list); no key needed. Free means an id ending in
":free" or every present price field equal to zero. Dynamic routers report -1 and are never free.
"""
import json
import logging
import random
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from agent_core.lib_bejson_modern_agent_errors import (
    E_AGENT_FREE_MODELS_BAD_RESPONSE, E_AGENT_FREE_MODELS_FETCH_FAILED, AgentError,
)
from agent_core.primitives.lib_bejson_modern_agent_core_bootstrap import core_create_105a, core_module

VERSION = 10110
LOGGER = logging.getLogger("modern_agent.provider.free_models")
OPENROUTER_MODELS_URL = "https://openrouter.ai/api/v1/models?output_modalities=all"
MAX_RESPONSE_BYTES = 33554432
PRICE_FIELDS = ("prompt", "completion", "request", "image")
FIELD_NAMES = ("model_id", "name", "provider", "context_length", "input_modalities", "output_modalities",
               "supported_parameters", "is_free_variant", "created")
FIELD_TYPES = ("string", "string", "string", "integer", "string", "string", "string", "boolean", "integer")
Fetcher = Callable[[str, float], bytes]


def fetch_models_bytes(url: str, timeout_seconds: float) -> bytes:
    request = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "modern-agent/10106"})
    with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
        body = response.read(MAX_RESPONSE_BYTES + 1)
    if len(body) > MAX_RESPONSE_BYTES:
        raise AgentError("model list exceeds the size cap", E_AGENT_FREE_MODELS_BAD_RESPONSE)
    return body


def _price(value: Any) -> Optional[Decimal]:
    if value is None or value == "":
        return None
    try:
        return Decimal(str(value))
    except InvalidOperation:
        return Decimal(-1)  # unparseable counts as not free


def is_free_model(model_record: Dict[str, Any]) -> bool:
    model_id = str(model_record.get("id", ""))
    pricing = model_record.get("pricing")
    prices = {name: _price(pricing.get(name)) for name in PRICE_FIELDS} if isinstance(pricing, dict) else {}
    if any(price is not None and price < 0 for price in prices.values()):
        return False  # dynamic routers (-1) and anything unparseable
    if model_id.endswith(":free"):
        return True
    if prices.get("prompt") is None or prices.get("completion") is None:
        return False
    return all(price == 0 for price in prices.values() if price is not None)


def _join(value: Any) -> str:
    return ",".join(str(item) for item in value) if isinstance(value, (list, tuple)) else ""


def extract_free_models(payload: Any) -> List[List[Any]]:
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
        raise AgentError("models response has no data list", E_AGENT_FREE_MODELS_BAD_RESPONSE)
    rows: List[List[Any]] = []
    seen = set()
    for record in payload["data"]:
        if not isinstance(record, dict) or not record.get("id"):
            raise AgentError("model record without an id", E_AGENT_FREE_MODELS_BAD_RESPONSE)
        model_id = str(record["id"])
        if model_id in seen or not is_free_model(record):
            continue
        seen.add(model_id)
        architecture = record.get("architecture") if isinstance(record.get("architecture"), dict) else {}
        context_length = record.get("context_length")
        created = record.get("created")
        rows.append([
            model_id, str(record.get("name", "")), model_id.split("/", 1)[0] if "/" in model_id else "",
            int(context_length) if isinstance(context_length, (int, float)) and not isinstance(context_length, bool) else 0,
            _join(architecture.get("input_modalities")), _join(architecture.get("output_modalities")),
            _join(record.get("supported_parameters")), model_id.endswith(":free"),
            int(created) if isinstance(created, (int, float)) and not isinstance(created, bool) else 0])
    rows.sort(key=lambda row: row[0])
    return rows


def build_document(rows: List[List[Any]], source_url: str, total_models: int, pulled_at: str) -> Dict[str, Any]:
    fields = [{"name": name, "type": kind} for name, kind in zip(FIELD_NAMES, FIELD_TYPES)]
    return core_create_105a(
        "FreeModel",
        fields,
        rows,
        Source_URL=source_url,
        Pulled_At=pulled_at,
        Total_Models=total_models,
        Free_Count=len(rows),
    )


def pull_free_models(output_path: Path, url: str = OPENROUTER_MODELS_URL, fetcher: Fetcher = fetch_models_bytes,
                     timeout_seconds: float = 30.0, max_attempts: int = 3, backoff_seconds: float = 0.5,
                     config: Any = None) -> Dict[str, Any]:
    """Fetch, filter, validate, then atomically write. Honors gate.provider.free_models_pull_enabled."""
    if config is not None and hasattr(config, "gate_enabled"):
        if not config.gate_enabled("gate.provider.free_models_pull_enabled", True):
            raise AgentError("free_models pull disabled by gate.provider.free_models_pull_enabled", E_AGENT_FREE_MODELS_FETCH_FAILED)
    last_error: Optional[Exception] = None
    body = b""
    for attempt in range(max_attempts):
        try:
            body = fetcher(url, timeout_seconds)
            break
        except AgentError:
            raise
        except urllib.error.HTTPError as http_error:
            last_error = http_error
            status_code = http_error.code
            try:
                http_error.close()
            except OSError:
                pass
            if status_code not in (408, 429, 500, 502, 503, 504):
                raise AgentError(f"models endpoint returned HTTP {status_code}", E_AGENT_FREE_MODELS_FETCH_FAILED) from http_error
        except (urllib.error.URLError, TimeoutError, OSError) as network_error:
            last_error = network_error
        LOGGER.warning("model list fetch failed (attempt %s of %s): %s", attempt + 1, max_attempts, type(last_error).__name__)
        if attempt + 1 < max_attempts:
            base_delay = backoff_seconds * (2 ** attempt)
            time.sleep(base_delay + random.uniform(0.0, base_delay * 0.25))
    else:
        raise AgentError(f"could not fetch the model list: {type(last_error).__name__}", E_AGENT_FREE_MODELS_FETCH_FAILED) from last_error
    try:
        payload = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as parse_error:
        raise AgentError("models response is not valid JSON", E_AGENT_FREE_MODELS_BAD_RESPONSE) from parse_error
    rows = extract_free_models(payload)
    document = build_document(rows, url, len(payload["data"]), datetime.now(timezone.utc).isoformat(timespec="seconds"))
    if not core_module.bejson_core_is_valid(document):
        raise AgentError("generated document failed BEJSON validation", E_AGENT_FREE_MODELS_BAD_RESPONSE)
    if not core_module.bejson_core_atomic_write(str(output_path), document):
        raise AgentError(f"could not write {output_path}", E_AGENT_FREE_MODELS_FETCH_FAILED)
    LOGGER.info("wrote %s free models (of %s) to %s", len(rows), len(payload["data"]), output_path)
    return {"path": str(output_path), "free_count": len(rows), "total_models": len(payload["data"])}
