#!/usr/bin/env python3
# Domains: [global, python, data_bejson, libraries_105]
"""
sync_to_libraries_105.py | Deterministic mirror sync from Modern_Agent/agent_core to Libraries_105/Lib_PY/Modern_Agent
with casing transform (lib_bejson_modern_agent_* -> lib_bejson_Modern_Agent_*) and Option B +180 error-code offset
(521-579 -> 701-759; HUD 580-599 -> 790-809 to avoid AI_Extensions 760-764 / Standardized_Entities 770-774) preserving 45-to-45 BEJSON/data/errors.bejson ledger parity.
"""
from __future__ import annotations

import argparse
import re
import shutil
import sys
from pathlib import Path
from typing import Dict, List, Tuple

_SCRIPT_DIR = Path(__file__).resolve().parent
_DEFAULT_MA_ROOT = _SCRIPT_DIR.parent.parent
_DEFAULT_L105_ROOT = _DEFAULT_MA_ROOT.parent / "Libraries_105"

_ERR_CONST_RE = re.compile(r"^(\s*E_AGENT_[A-Z0-9_]+\s*(?::\s*[^=]+)?=\s*)(\d{3})(\b.*)$")


def _transform_rel_path(rel_path: Path) -> Path:
    parts = [p.replace("lib_bejson_modern_agent_", "lib_bejson_Modern_Agent_") for p in rel_path.parts]
    return Path(*parts)


def _transform_source(text: str, *, is_errors_module: bool) -> str:
    out = text.replace("lib_bejson_modern_agent_", "lib_bejson_Modern_Agent_")
    out = re.sub(r"\bfrom\s+agent_core\.", "from Lib_PY.Modern_Agent.", out)
    out = re.sub(r"\bimport\s+agent_core\.", "import Lib_PY.Modern_Agent.", out)
    out = out.replace('"agent_core.engines.', '"Lib_PY.Modern_Agent.engines.')
    out = out.replace("'agent_core.engines.", "'Lib_PY.Modern_Agent.engines.")
    out = out.replace('PROJECT_ROOT_PATH / "lib" / "Core"', 'PROJECT_ROOT_PATH / "Core"')
    out = out.replace('_PROJECT_ROOT / "lib"', '_PROJECT_ROOT')
    if is_errors_module:
        new_lines: List[str] = []
        for ln in out.splitlines(keepends=True):
            if ln.startswith("AGENT_ERROR_RANGE_MINIMUM"):
                new_lines.append("AGENT_ERROR_RANGE_MINIMUM = int(700)\n")
                continue
            if ln.startswith("AGENT_ERROR_RANGE_MAXIMUM"):
                new_lines.append("AGENT_ERROR_RANGE_MAXIMUM = int(809)\n")
                continue
            m = _ERR_CONST_RE.match(ln.rstrip("\r\n"))
            if m:
                code = int(m.group(2))
                if 521 <= code <= 579:
                    ln = f"{m.group(1)}{code + 180}{m.group(3)}\n"
                elif 580 <= code <= 599:
                    ln = f"{m.group(1)}{code + 210}{m.group(3)}\n"
            new_lines.append(ln)
        out = "".join(new_lines)
    return out


def compute_sync_plan(ma_root: Path, l105_root: Path) -> List[Tuple[Path, Path, str]]:
    src_root = ma_root / "agent_core"
    dst_root = l105_root / "Lib_PY/Modern_Agent"
    plan: List[Tuple[Path, Path, str]] = []
    for src in sorted(src_root.rglob("*.py")):
        if "__pycache__" in src.parts:
            continue
        rel = src.relative_to(src_root)
        dst = dst_root / _transform_rel_path(rel)
        is_err = src.name == "lib_bejson_modern_agent_errors.py"
        transformed = _transform_source(src.read_text(encoding="utf-8"), is_errors_module=is_err)
        plan.append((src, dst, transformed))
    return plan


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Sync Modern_Agent/agent_core to Libraries_105/Lib_PY/Modern_Agent.")
    parser.add_argument("--ma-root", default=str(_DEFAULT_MA_ROOT))
    parser.add_argument("--l105-root", default=str(_DEFAULT_L105_ROOT))
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--apply", action="store_true")
    args = parser.parse_args(argv)

    ma_root = Path(args.ma_root).resolve()
    l105_root = Path(args.l105_root).resolve()
    plan = compute_sync_plan(ma_root, l105_root)

    added, updated, unchanged = 0, 0, 0
    for _src, dst, content in plan:
        if not dst.exists():
            added += 1
        elif dst.read_text(encoding="utf-8") != content:
            updated += 1
        else:
            unchanged += 1
        if args.apply:
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_text(content, encoding="utf-8")

    tag = "APPLIED" if args.apply else "DRY-RUN"
    print(f"[{tag}] Modern_Agent -> Lib_PY/Modern_Agent: total={len(plan)} added={added} updated={updated} unchanged={unchanged}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
