# Domains: [global, python, data_bejson, libraries_105]
"""
lib_bejson_modern_agent_audit_trail.py | Write-ahead intent, outcome logging, and derived revert-lock engine | 10102 | 2026-11-10 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
Single concern: durable audit persistence and derived revert-lock computation.
"""
from datetime import datetime, timezone
from typing import List, Set

from agent_core.lib_bejson_modern_agent_errors import (
    E_AGENT_REVERT_LOCK_VIOLATION, AgentError,
)
from agent_core.primitives.lib_bejson_modern_agent_core_bootstrap import core_get_field_map
from agent_core.spi.lib_bejson_modern_agent_interfaces import (
    AUDIT_PHASE_INTENT, AUDIT_PHASE_UNKNOWN,
    AuditCompletionRequest, AuditIntentRequest, AuditTrailInterface, SchemaRegistryInterface,
    ShardStoreInterface, SIDE_EFFECT_MUTATING, SIDE_EFFECT_UNKNOWN,
)

VERSION = 10102
AUDIT_SHARD_ENTITY = "audit_shard"
AUDIT_SHARD_KIND = "AUDIT"


class AuditTrailManager(AuditTrailInterface):
    def __init__(self, shard_store: ShardStoreInterface, registry: SchemaRegistryInterface, **_ignored_options):
        self.shard_store = shard_store
        self.registry = registry
        self._column_names = [field["name"] for field in registry.fields(AUDIT_SHARD_ENTITY)][:-1]
        self._prefix = registry.entity_prefix(AUDIT_SHARD_ENTITY) + "_"

    async def record_intent(self, session_uuid: str, intent_request: AuditIntentRequest) -> str:
        """Write-ahead: persist INTENT row durably before any subprocess or action is executed."""
        value_by_suffix = {
            "turn_uuid": intent_request.turn_uuid,
            "intent_uuid": "",
            "phase_enum": AUDIT_PHASE_INTENT,
            "tool_name": intent_request.tool_name,
            "surface_enum": intent_request.surface_enum,
            "sanitized_arguments_json": intent_request.sanitized_arguments_json,
            "risk_level_enum": intent_request.risk_level_enum,
            "confirmation_status_enum": intent_request.confirmation_status_enum,
            "side_effect_class_enum": intent_request.side_effect_class_enum,
            "exit_code": 0,
            "duration_ms": 0,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        row_values = [value_by_suffix[col[len(self._prefix):]] for col in self._column_names]
        intent_uuid = await self.shard_store.append(session_uuid, AUDIT_SHARD_KIND, row_values)
        return intent_uuid

    async def record_completion(self, session_uuid: str, completion_request: AuditCompletionRequest,
                                turn_uuid: str = "", tool_name: str = "", surface_enum: str = "",
                                sanitized_arguments_json: str = "{}", risk_level_enum: str = "LOW",
                                confirmation_status_enum: str = "NOT_REQUIRED",
                                side_effect_class_enum: str = "NONE") -> str:
        """Persist COMPLETED row referencing the intent_uuid."""
        value_by_suffix = {
            "turn_uuid": turn_uuid,
            "intent_uuid": completion_request.intent_uuid,
            "phase_enum": completion_request.phase_enum,
            "tool_name": tool_name,
            "surface_enum": surface_enum,
            "sanitized_arguments_json": sanitized_arguments_json,
            "risk_level_enum": risk_level_enum,
            "confirmation_status_enum": confirmation_status_enum,
            "side_effect_class_enum": side_effect_class_enum,
            "exit_code": completion_request.exit_code,
            "duration_ms": completion_request.duration_ms,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        row_values = [value_by_suffix[col[len(self._prefix):]] for col in self._column_names]
        completion_uuid = await self.shard_store.append(session_uuid, AUDIT_SHARD_KIND, row_values)
        return completion_uuid

    def get_revert_locked_turn_uuids(self, session_uuid: str) -> Set[str]:
        """A turn is revert-locked iff its AUDIT chain contains an INTENT row with mutating/unknown side-effects."""
        shards = self.shard_store.load_shards(session_uuid, AUDIT_SHARD_KIND)
        locked_turns: Set[str] = set()
        for shard in shards:
            field_map = core_get_field_map(shard)
            turn_col = field_map[self.registry.column(AUDIT_SHARD_ENTITY, "turn_uuid")]
            phase_col = field_map[self.registry.column(AUDIT_SHARD_ENTITY, "phase_enum")]
            effect_col = field_map[self.registry.column(AUDIT_SHARD_ENTITY, "side_effect_class_enum")]
            for row in shard.get("Values", []):
                phase = row[phase_col]
                effect = row[effect_col]
                turn_uuid = row[turn_col]
                if phase in (AUDIT_PHASE_INTENT, AUDIT_PHASE_UNKNOWN) and effect in (SIDE_EFFECT_MUTATING, SIDE_EFFECT_UNKNOWN):
                    if turn_uuid:
                        locked_turns.add(turn_uuid)
        return locked_turns

    def is_revert_locked(self, session_uuid: str, from_turn_uuid: str,
                         turn_ancestry_uuids: List[str]) -> bool:
        """
        Check if any turn between from_turn_uuid and the head turn is revert-locked.
        turn_ancestry_uuids contains the turns on the path from head backward to from_turn_uuid.
        """
        locked_uuids = self.get_revert_locked_turn_uuids(session_uuid)
        for turn_uuid in turn_ancestry_uuids:
            if turn_uuid == from_turn_uuid:
                continue
            if turn_uuid in locked_uuids:
                return True
        return False
