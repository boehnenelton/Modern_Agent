# Domains: [global, python, testing]
"""Phase 14 tests: Gatekeeper-wrapped CognitiveToolExecutorWrapper with real Format 105 reads/writes (zero stubs)."""
from __future__ import annotations

import asyncio
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

_MA_ROOT = Path(__file__).resolve().parent.parent.parent
if str(_MA_ROOT) not in sys.path:
    sys.path.insert(0, str(_MA_ROOT))
if str(_MA_ROOT / "lib/Core") not in sys.path:
    sys.path.insert(0, str(_MA_ROOT / "lib/Core"))

from lib_bejson_Core_mfdb_validator import validate_mfdb_database  # noqa: E402
from agent_core.engines.action.lib_bejson_modern_agent_engine_action_tools_cognitive_wrapper import (  # noqa: E402
    CognitiveToolExecutorWrapper,
)
from agent_core.lib_bejson_modern_agent_errors import AgentError  # noqa: E402
from agent_core.spi.lib_bejson_modern_agent_interfaces import (  # noqa: E402
    ActionRequest,
    AuthorizationDecision,
    RiskAssessment,
    ToolCallRequest,
    ToolDeclaration,
    ToolExecutionResult,
    ToolExecutorInterface,
)


class _StubGatekeeper:
    def __init__(self, allow: bool = True) -> None:
        self.allow = allow
        self.consumed = 0

    def consume_decision(self, decision: AuthorizationDecision, action_request: ActionRequest) -> None:
        if not self.allow or not decision.allowed:
            raise AgentError("Gatekeeper denied", 563)
        self.consumed += 1


class _StubInnerExecutor(ToolExecutorInterface):
    def __init__(self, gatekeeper) -> None:
        self.gatekeeper = gatekeeper
        self.delegated = []

    def tool_declarations(self) -> tuple:
        return (ToolDeclaration("read_file", "Read file", {"type": "object", "properties": {}}),)

    async def execute(self, action_request, decision, environment) -> ToolExecutionResult:
        self.delegated.append(action_request.tool_call.tool_name)
        return ToolExecutionResult(output_text="inner_ok", exit_code=0, duration_ms=1)


def _write_gate(cfg_dir: Path, manifest: Path, **overrides) -> None:
    vals = {
        "enabled": True,
        "manifest_path": str(manifest),
        "active_agent_id": "AGT-001",
        "strict_fk_writes": True,
        "strict_object_schema": True,
        "read_episodic_memory": True,
        "read_semantic_memory": True,
        "write_semantic_memory": True,
        "write_signal_dispatch": True,
        "write_task_queue": True,
        "write_feedback_loop": True,
        "write_audit_log": True,
    }
    vals.update(overrides)
    doc = {
        "Format": "BEJSON",
        "Format_Version": "105a",
        "Format_Creator": "Elton Boehnen",
        "Records_Type": ["CognitiveCoreGate"],
        "Fields": [
            {"name": "setting_name", "type": "string", "field_uuid": "a1050001-0000-4000-8000-000000000001"},
            {"name": "setting_value", "type": "string", "field_uuid": "a1050001-0000-4000-8000-000000000002"},
            {"name": "value_type", "type": "string", "field_uuid": "a1050001-0000-4000-8000-000000000003"},
        ],
        "Values": [
            [f"c1050001-0000-4000-8000-{i:012d}", k, ("true" if v is True else "false" if v is False else str(v)), "str"]
            for i, (k, v) in enumerate(vals.items(), 1)
        ],
    }
    (cfg_dir / "cognitive_core_gate.105a.bejson").write_text(json.dumps(doc), encoding="utf-8")


def _mk_req(name: str, args: dict, workdir: Path) -> tuple[ActionRequest, AuthorizationDecision]:
    call = ToolCallRequest(call_identifier="call_1", tool_name=name, arguments=args)
    req = ActionRequest(session_uuid="sess-1", turn_uuid="turn-1", tool_call=call, workspace_root_path=workdir, working_directory_path=workdir)
    ra = RiskAssessment(surface_enum="COGNITIVE", risk_level_enum="LOW", side_effect_class_enum="STATE_WRITE", denied=False, reason_text="ok")
    dec = AuthorizationDecision(decision_identifier="dec-1", allowed=True, assessment=ra, confirmation_status_enum="AUTO_APPROVED", sanitized_arguments_json="{}")
    return req, dec


class Phase14CognitiveWrapperTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.cog = self.tmp / "cognitive"
        shutil.copytree(_MA_ROOT / "data/cognitive", self.cog)
        self.manifest = self.cog / "105a.mfdb.bejson"
        self.cfg = self.tmp / "config"
        self.cfg.mkdir()
        _write_gate(self.cfg, self.manifest)
        self.gk = _StubGatekeeper(allow=True)
        self.inner = _StubInnerExecutor(self.gk)
        self.wrapper = CognitiveToolExecutorWrapper(self.inner, gatekeeper=self.gk, config_dir=self.cfg, base_dir=self.tmp)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_real_writes_and_recall_content_through_gatekeeper(self) -> None:
        req, dec = _mk_req("cognitive_store_fact", {"agent_id": "AGT-001", "concept_key": "WrapperCheck", "concept_value": {"verified": True}, "confidence": 0.95}, self.tmp)
        res = asyncio.run(self.wrapper.execute(req, dec, {}))
        self.assertEqual(res.exit_code, 0)
        self.assertEqual(self.gk.consumed, 1)
        body = json.loads(res.output_text)
        self.assertEqual(body["action"], "created")
        self.assertTrue(validate_mfdb_database(str(self.manifest), strict_fk=True).valid)

        req2, dec2 = _mk_req("cognitive_recall_memory", {"query": "MFDB", "agent_id": "AGT-001"}, self.tmp)
        res2 = asyncio.run(self.wrapper.execute(req2, dec2, {}))
        body2 = json.loads(res2.output_text)
        self.assertTrue(body2["ok"])
        self.assertIn("EP-1001", body2["episodes"])
        self.assertIn("WrapperCheck", body2["facts"])

    def test_gatekeeper_denial_blocks_execution(self) -> None:
        req, dec = _mk_req("cognitive_recall_memory", {"query": "x", "agent_id": "AGT-001"}, self.tmp)
        ra_hi = RiskAssessment(surface_enum="COGNITIVE", risk_level_enum="HIGH", side_effect_class_enum="STATE_WRITE", denied=True, reason_text="no")
        denied = AuthorizationDecision(decision_identifier="dec-2", allowed=False, assessment=ra_hi, confirmation_status_enum="DECLINED", sanitized_arguments_json="{}")
        with self.assertRaises(AgentError):
            asyncio.run(self.wrapper.execute(req, denied, {}))

    def test_non_cognitive_tool_delegates_to_inner(self) -> None:
        req, dec = _mk_req("read_file", {"path": "a.txt"}, self.tmp)
        res = asyncio.run(self.wrapper.execute(req, dec, {}))
        self.assertEqual(res.output_text, "inner_ok")
        self.assertEqual(self.inner.delegated, ["read_file"])

    def test_fail_closed_when_gate_disabled(self) -> None:
        _write_gate(self.cfg, self.manifest, enabled=False)
        req, dec = _mk_req("cognitive_store_fact", {"agent_id": "AGT-001", "concept_key": "NoWrite", "concept_value": {"a": 1}, "confidence": 0.9}, self.tmp)
        res = asyncio.run(self.wrapper.execute(req, dec, {}))
        self.assertNotEqual(res.exit_code, 0)
        self.assertIn("gate_disabled", res.output_text)


if __name__ == "__main__":
    unittest.main()
