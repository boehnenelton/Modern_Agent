# Domains: [global, python, data_bejson, libraries_105]
"""
lib_bejson_modern_agent_process_inspector.py | Reads /proc: process identity (pid + start ticks), descendant snapshots, live group members | 10102 | 2026-11-10 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
Single concern: observation only. Never signals or spawns.
"""
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from agent_core.spi.lib_bejson_modern_agent_interfaces import ProcessIdentity, ProcessInspectorInterface

VERSION = 10102
PROC_ROOT_PATH = Path("/proc")  # kernel interface location, not a project path


def parse_stat_fields(stat_text: str) -> Optional[dict]:
    """Parse /proc/<pid>/stat; the command name may contain spaces and parentheses."""
    closing_index = stat_text.rfind(")")
    if closing_index < 0:
        return None
    remainder = stat_text[closing_index + 2:].split()
    if len(remainder) < 20:
        return None
    return {
        "state": remainder[0], "parent_pid": int(remainder[1]), "group_id": int(remainder[2]),
        "session_id": int(remainder[3]), "start_ticks": int(remainder[19]),
    }


class ProcInspector(ProcessInspectorInterface):
    def __init__(self, proc_root_path: Path = PROC_ROOT_PATH):
        self.proc_root_path = Path(proc_root_path)

    def _read_stat(self, process_id: int) -> Optional[dict]:
        try:
            return parse_stat_fields((self.proc_root_path / str(process_id) / "stat").read_text())
        except (OSError, ValueError):
            return None

    def _scan(self) -> Optional[Dict[int, dict]]:
        try:
            candidate_names = [entry.name for entry in self.proc_root_path.iterdir() if entry.name.isdigit()]
        except OSError:
            return None
        table: Dict[int, dict] = {}
        for name in candidate_names:
            stat_fields = self._read_stat(int(name))
            if stat_fields is not None:
                table[int(name)] = stat_fields
        return table or None

    def identity_of(self, process_id: int) -> Optional[ProcessIdentity]:
        stat_fields = self._read_stat(process_id)
        if stat_fields is None:
            return None
        return ProcessIdentity(process_id, stat_fields["start_ticks"])

    def snapshot_descendants(self, root_process_id: int) -> Tuple[List[ProcessIdentity], bool]:
        """Members of the root's session plus anything whose ancestry reaches the root."""
        table = self._scan()
        if table is None:
            return [], False
        children_by_parent: Dict[int, List[int]] = {}
        for process_id, stat_fields in table.items():
            children_by_parent.setdefault(stat_fields["parent_pid"], []).append(process_id)
        discovered = {process_id for process_id, stat_fields in table.items()
                      if stat_fields["session_id"] == root_process_id and process_id != root_process_id}
        frontier = [root_process_id] + list(discovered)
        while frontier:
            for child_pid in children_by_parent.get(frontier.pop(), []):
                if child_pid not in discovered and child_pid != root_process_id:
                    discovered.add(child_pid)
                    frontier.append(child_pid)
        return [ProcessIdentity(process_id, table[process_id]["start_ticks"])
                for process_id in sorted(discovered)], True

    def live_group_members(self, process_group_id: int) -> Optional[List[int]]:
        table = self._scan()
        if table is None:
            return None
        return [process_id for process_id, stat_fields in table.items()
                if stat_fields["group_id"] == process_group_id and stat_fields["state"] != "Z"]
