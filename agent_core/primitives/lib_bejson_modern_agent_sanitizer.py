# Domains: [global, python, data_bejson, libraries_105]
"""
sanitizer.py | Boundary-layer sanitizer (Policy 10.9): strip surrounding whitespace on keys and string values | 10102 | 2026-11-10 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
"""
from typing import Any

VERSION = 10102


def sanitize_value(raw_value: Any) -> Any:
    """Strip leading/trailing whitespace from strings; recurse into lists and dicts."""
    if isinstance(raw_value, str):
        return raw_value.strip()
    if isinstance(raw_value, list):
        return [sanitize_value(item) for item in raw_value]
    if isinstance(raw_value, dict):
        return {sanitize_value(key): sanitize_value(item) for key, item in raw_value.items()}
    return raw_value


def sanitize_row(row_values: list) -> list:
    return [sanitize_value(cell_value) for cell_value in row_values]
