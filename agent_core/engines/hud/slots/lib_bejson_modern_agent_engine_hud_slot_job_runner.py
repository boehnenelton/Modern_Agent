# Domains: [global, python, bejson105, libraries_105]
"""
lib_bejson_modern_agent_engine_hud_slot_job_runner.py | Active JobRunnerSlotEngine wired to vendored lib/Job (job_core, job_validator) for inspecting BEJSON JobMaker job files and vendored AI_Extensions status | 10109 | 2026-12-17 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | 5e9c1a73-3b48-4d62-8f19-2a7e4c6b9d03
"""
from __future__ import annotations
import logging
_AST_AUDIT_LOG = logging.getLogger(__name__)

import sys
from typing import Any, List, Optional, Tuple

from agent_core.hud.lib_bejson_modern_agent_hud_formatting import clip_visible
from agent_core.primitives.lib_bejson_modern_agent_core_bootstrap import PROJECT_ROOT_PATH
from agent_core.provider.lib_bejson_modern_agent_extensions_pipeline import VendoredExtensionsPipeline
from agent_core.spi.lib_bejson_modern_agent_hud_interfaces import (
    HudCommand,
    HudPanelSlotInterface,
    HudSnapshot,
)
from agent_core.spi.lib_bejson_modern_agent_interfaces import EngineHealthReport

VERSION = 10109
_JOB_LIB_DIR = PROJECT_ROOT_PATH / "lib" / "Job"
_CORE_LIB_DIR = PROJECT_ROOT_PATH / "lib" / "Core"


def _load_job_validator() -> Optional[Any]:
    for p in (_CORE_LIB_DIR, _JOB_LIB_DIR):
        s = str(p)
        if p.is_dir() and s not in sys.path:
            sys.path.insert(0, s)
    try:
        import lib_bejson_Job_job_validator as job_validator  # type: ignore
        return job_validator
    except Exception as _exc:
        _AST_AUDIT_LOG.debug("suppressed error in %s:%d: %s", __name__, 33, _exc)
        return None


class JobRunnerSlotEngine(HudPanelSlotInterface):
    """Live read-only HUD panel wired to vendored lib/Job and lib/AI_Extensions."""

    def __init__(self, slot_descriptor: Any = None, config: Any = None, **ignored: Any):
        self._desc = slot_descriptor
        self._config = config
        self._slot_id = str(getattr(slot_descriptor, "slot_id", "slot.job_runner"))
        self._jobs_dir = PROJECT_ROOT_PATH / "data" / "jobs"
        self._ext_pipeline = VendoredExtensionsPipeline(enabled=True)

    def slot_id(self) -> str:
        return self._slot_id

    def health_check(self) -> EngineHealthReport:
        return EngineHealthReport(
            healthy=True,
            engine_name=type(self).__name__,
            capabilities=self.capabilities(),
        )

    def capabilities(self) -> Tuple[str, ...]:
        return ("active", "job_runner", "read_only")

    def telemetry_badge(self, snapshot: HudSnapshot) -> str:
        jobs = list(self._jobs_dir.glob("*.bejson")) if self._jobs_dir.is_dir() else []
        return f"J:{len(jobs)}"

    def _build_lines(self, snapshot: HudSnapshot) -> List[str]:
        job_val = _load_job_validator()
        lines: List[str] = [
            f"lib/Job engine: {'READY' if job_val is not None else 'UNAVAILABLE'}",
            f"AI_Extensions: {', '.join(self._ext_pipeline.loaded_plugin_ids) or 'none'}",
        ]
        if self._jobs_dir.is_dir():
            job_files = sorted(self._jobs_dir.glob("*.bejson"))
            lines.append(f"Jobs in data/jobs/: {len(job_files)}")
            for jf in job_files[:6]:
                status = "detected"
                if job_val is not None and hasattr(job_val, "validate_job_file"):
                    try:
                        res = job_val.validate_job_file(str(jf))
                        status = "VALID" if getattr(res, "valid", False) else "INVALID"
                    except Exception:
                        status = "ERR"
                lines.append(f"  {jf.name}: {status}")
        else:
            lines.append("Jobs in data/jobs/: 0 (directory not created)")
        return lines

    def render_mobile_submenu_lines(self, snapshot: HudSnapshot, max_width: int) -> Tuple[str, ...]:
        return tuple(clip_visible(line, max_width) for line in self._build_lines(snapshot))

    def render_desktop_pane_lines(self, snapshot: HudSnapshot, width: int, height: int) -> Tuple[str, ...]:
        return tuple(clip_visible(line, width) for line in self._build_lines(snapshot)[: max(1, height)])

    def handle_slot_input(self, raw_input: str, snapshot: HudSnapshot) -> Optional[HudCommand]:
        return None
