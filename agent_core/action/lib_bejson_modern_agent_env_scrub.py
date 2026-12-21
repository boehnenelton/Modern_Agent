# Domains: [global, python, data_bejson, libraries_105]
"""
lib_bejson_modern_agent_env_scrub.py | Shared pure Tier 5 subprocess environment scrubbing helpers (imported by any containment engine) | 10110 | 2026-12-19 | Elton Boehnen - boehnenelton2024@gmail.com - boehnenelton2024.pages.dev - github.com/boehnenelton | db830e7c-efba-4f7a-bb10-071edb1ca619
"""
from typing import Dict, Mapping

VERSION = 10110
SENSITIVE_ENV_SUBSTRINGS = ("KEY", "SECRET", "TOKEN", "PASSWORD", "CREDENTIAL", "SECUREENV", "DEFINITIONS_FILE")
SAFE_ENV_ALLOWLIST = frozenset({"PATH", "HOME", "LANG", "LC_ALL", "TERM", "TMPDIR", "USER", "LOGNAME", "SHELL"})
DANGEROUS_EXECUTION_ENV_VARS = frozenset({
    "LD_PRELOAD", "LD_LIBRARY_PATH", "LD_AUDIT",
    "DYLD_INSERT_LIBRARIES", "DYLD_LIBRARY_PATH",
    "PYTHONPATH", "PYTHONSTARTUP", "PYTHONHOME",
    "BASH_ENV", "ENV", "CDPATH", "PROMPT_COMMAND",
    "IFS", "GLOBIGNORE", "SHELLOPTS", "BASHOPTS",
})


def scrub_environment(raw_environment: Mapping[str, str]) -> Dict[str, str]:
    """Strip sensitive variables and loader/shell hijacking variables unless explicitly safe."""
    scrubbed: Dict[str, str] = {}
    for var_name, var_value in raw_environment.items():
        name_str = str(var_name)
        upper_name = name_str.upper()
        if upper_name in DANGEROUS_EXECUTION_ENV_VARS:
            continue
        if name_str in SAFE_ENV_ALLOWLIST:
            scrubbed[name_str] = str(var_value)
            continue
        if any(marker in upper_name for marker in SENSITIVE_ENV_SUBSTRINGS):
            continue
        scrubbed[name_str] = str(var_value)
    return scrubbed
