#!/usr/bin/env python3
"""
migrate_engine_taxonomy.py | Dry-run / apply migration of config/config.json component.*.implementation paths to canonical agent_core.engines.<subsystem>.* classes, plus BEJSON 104a engine catalog and baseline profile generation | 10108 | 2026-11-29 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
"""
import argparse
import importlib
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))
sys.dont_write_bytecode = True

from agent_core.primitives.lib_bejson_modern_agent_atomic_writer import write_document_atomically  # noqa: E402
from agent_core.primitives.lib_bejson_modern_agent_config import ModularConfig  # noqa: E402

# (slot_key, legacy_path, canonical_path, engine_id, subsystem, component, supported_os, description)
CANONICAL_MIGRATION_MAP = [
    ("component.storage.sanitizer.implementation",
     "agent_core.engines.lib_bejson_modern_agent_storage_components.DefaultSanitizer",
     "agent_core.engines.storage.lib_bejson_modern_agent_engine_storage_sanitizer_boundary.BejsonBoundarySanitizerEngine",
     "storage.sanitizer.boundary", "storage", "sanitizer", "linux,termux,macos",
     "BEJSON boundary value and row sanitizer engine."),
    ("component.storage.row_digest.implementation",
     "agent_core.engines.lib_bejson_modern_agent_storage_components.DefaultRowDigest",
     "agent_core.engines.storage.lib_bejson_modern_agent_engine_storage_digest_sha256.Sha256RowDigestEngine",
     "storage.digest.sha256", "storage", "row_digest", "linux,termux,macos",
     "Deterministic SHA-256 row digest engine."),
    ("component.storage.atomic_writer.implementation",
     "agent_core.engines.lib_bejson_modern_agent_storage_components.DefaultAtomicWriter",
     "agent_core.engines.storage.lib_bejson_modern_agent_engine_storage_writer_posix.PosixAtomicWriterEngine",
     "storage.writer.posix", "storage", "atomic_writer", "linux,termux,macos",
     "Crash-safe temp-file + POSIX atomic replace writer engine."),
    ("component.storage.path_lock.implementation",
     "agent_core.engines.lib_bejson_modern_agent_storage_components.DefaultPathLock",
     "agent_core.engines.storage.lib_bejson_modern_agent_engine_storage_lock_twotier.TwoTierPidPathLockEngine",
     "storage.lock.twotier", "storage", "path_lock", "linux,termux,macos",
     "Two-tier async + resilient PID file lock engine."),
    ("component.storage.schema_registry.implementation",
     "agent_core.engines.lib_bejson_modern_agent_storage_components.DefaultSchemaRegistry",
     "agent_core.engines.storage.lib_bejson_modern_agent_engine_storage_registry_104a.Bejson104aSchemaRegistryEngine",
     "storage.registry.104a", "storage", "schema_registry", "linux,termux,macos",
     "BEJSON 104a schema registry engine."),
    ("component.storage.entity_documents.implementation",
     "agent_core.engines.lib_bejson_modern_agent_storage_components.DefaultEntityDocuments",
     "agent_core.engines.storage.lib_bejson_modern_agent_engine_storage_entity_105.Bejson105EntityDocumentEngine",
     "storage.entity.105", "storage", "entity_documents", "linux,termux,macos",
     "BEJSON 105 entity document builder and verifier engine."),
    ("component.storage.shard_store.implementation",
     "agent_core.engines.lib_bejson_modern_agent_storage_components.DefaultShardStore",
     "agent_core.engines.storage.lib_bejson_modern_agent_engine_storage_shard_hashchain.HashChainedShardStoreEngine",
     "storage.shard.hashchain", "storage", "shard_store", "linux,termux,macos",
     "SHA-256 forward hash-chained multi-shard store engine."),
    ("component.process.process_inspector.implementation",
     "agent_core.engines.lib_bejson_modern_agent_process_components.DefaultProcessInspector",
     "agent_core.engines.process.lib_bejson_modern_agent_engine_process_inspector_procfs.ProcfsProcessInspectorEngine",
     "process.inspector.procfs", "process", "process_inspector", "linux,termux",
     "Linux /proc process identity and descendant inspector engine."),
    ("component.process.probe_channel.implementation",
     "agent_core.engines.lib_bejson_modern_agent_process_components.DefaultProbeChannel",
     "agent_core.engines.process.lib_bejson_modern_agent_engine_process_probe_fd3.Fd3NullByteProbeChannelEngine",
     "process.probe.fd3", "process", "probe_channel", "linux,termux,macos",
     "fd-3 null-delimited sentinel probe channel engine."),
    ("component.process.process_recorder.implementation",
     "agent_core.engines.lib_bejson_modern_agent_process_components.DefaultShardProcessRecorder",
     "agent_core.engines.process.lib_bejson_modern_agent_engine_process_recorder_shard.ShardProcessRecorderEngine",
     "process.recorder.shard", "process", "process_recorder", "linux,termux,macos",
     "BEJSON shard-backed active process metadata recorder engine."),
    ("component.process.process_supervisor.implementation",
     "agent_core.engines.lib_bejson_modern_agent_process_components.DefaultProcessSupervisor",
     "agent_core.engines.process.lib_bejson_modern_agent_engine_process_supervisor_posix.PosixGroupSupervisorEngine",
     "process.supervisor.posix", "process", "process_supervisor", "linux,termux,macos",
     "POSIX process-group (setsid/killpg) supervisor engine."),
    ("component.session.state_machine.implementation",
     "agent_core.engines.lib_bejson_modern_agent_session_components.DefaultStateMachineValidator",
     "agent_core.engines.session.lib_bejson_modern_agent_engine_session_fsm_strict.StrictTurnStateMachineEngine",
     "session.fsm.strict", "session", "state_machine", "linux,termux,macos",
     "Strict turn transition and tool-loop bound FSM engine."),
    ("component.session.audit_trail.implementation",
     "agent_core.engines.lib_bejson_modern_agent_session_components.DefaultAuditTrailManager",
     "agent_core.engines.session.lib_bejson_modern_agent_engine_session_audit_wal.WriteAheadShardAuditEngine",
     "session.audit.wal", "session", "audit_trail", "linux,termux,macos",
     "Write-ahead INTENT/COMPLETED audit trail and revert-lock engine."),
    ("component.session.session_manager.implementation",
     "agent_core.engines.lib_bejson_modern_agent_session_components.DefaultSessionManager",
     "agent_core.engines.session.lib_bejson_modern_agent_engine_session_manager_sharded.ShardedMultiSessionEngine",
     "session.manager.sharded", "session", "session_manager", "linux,termux,macos",
     "CAS-protected multi-session BEJSON shard manager engine."),
    ("component.session.reconciler.implementation",
     "agent_core.engines.lib_bejson_modern_agent_session_components.DefaultReconciler",
     "agent_core.engines.session.lib_bejson_modern_agent_engine_session_reconciler_startup.StartupIntegrityReconcilerEngine",
     "session.reconciler.startup", "session", "reconciler", "linux,termux,macos",
     "Startup lock, INTENT, shard-chain, and orphan reconciler engine."),
    ("component.provider.credential_resolver.implementation",
     "agent_core.engines.lib_bejson_modern_agent_provider_components.DefaultCredentialResolver",
     "agent_core.engines.provider.lib_bejson_modern_agent_engine_provider_cred_vault.SecureEnvVaultCredentialEngine",
     "provider.cred.vault", "provider", "credential_resolver", "linux,termux,macos",
     "secureenv_file.json vault credential resolver engine."),
    ("component.provider.provider_transport.implementation",
     "agent_core.engines.lib_bejson_modern_agent_provider_components.AICoreTransport",
     "agent_core.engines.provider.lib_bejson_modern_agent_engine_provider_aicore_rest.AiCoreGeminiRestTransportEngine",
     "provider.aicore.geminirest", "provider", "provider_transport", "linux,termux,macos",
     "AI_Core Gemini REST transport with key rotation and Context Bubble."),
    ("component.action.capability_tokens.implementation",
     "agent_core.engines.lib_bejson_modern_agent_action_components.DefaultCapabilityTokens",
     "agent_core.engines.action.lib_bejson_modern_agent_engine_action_tokens_hmac.HmacSha256CapabilityTokenEngine",
     "action.tokens.hmac", "action", "capability_tokens", "linux,termux,macos",
     "HMAC-SHA256 single-use capability token minting and verification engine."),
    ("component.action.confirmation_dispatcher.implementation",
     "agent_core.engines.lib_bejson_modern_agent_action_components.DefaultConfirmationDispatcher",
     "agent_core.engines.action.lib_bejson_modern_agent_engine_action_confirm_threshold.ThresholdCallbackDispatcherEngine",
     "action.confirm.threshold", "action", "confirmation_dispatcher", "linux,termux,macos",
     "Risk-threshold and async callback confirmation dispatcher engine."),
    ("component.action.gatekeeper.implementation",
     "agent_core.engines.lib_bejson_modern_agent_action_components.DefaultActionGatekeeper",
     "agent_core.engines.action.lib_bejson_modern_agent_engine_action_gatekeeper_shlex.ShlexConfinementGatekeeperEngine",
     "action.gatekeeper.shlex", "action", "gatekeeper", "linux,termux,macos",
     "shlex risk classifier and symlink path confinement gatekeeper engine."),
    ("component.action.containment.implementation",
     "agent_core.engines.lib_bejson_modern_agent_action_components.DefaultProcessContainment",
     "agent_core.engines.action.lib_bejson_modern_agent_engine_action_containment_envscrub.EnvScrubContainmentEngine",
     "action.containment.envscrub", "action", "containment", "linux,termux,macos",
     "Environment-scrubbing subprocess containment engine."),
    ("component.action.tool_executor.implementation",
     "agent_core.engines.lib_bejson_modern_agent_action_components.DefaultActionExecutor",
     "agent_core.engines.action.lib_bejson_modern_agent_engine_action_tools_core4.Core4ToolExecutorEngine",
     "action.tools.core4", "action", "tool_executor", "linux,termux,macos",
     "Core 4-tool workspace executor (bash, read_file, write_file, list_directory)."),
    ("component.event_loop.orchestrator.implementation",
     "agent_core.engines.lib_bejson_modern_agent_event_loop_components.DefaultOrchestrator",
     "agent_core.engines.event_loop.lib_bejson_modern_agent_engine_loop_serial.SerialMultiSessionOrchestratorEngine",
     "event_loop.orchestrator.serial", "event_loop", "orchestrator", "linux,termux,macos",
     "Serial multi-session turn lifecycle and tool-loop orchestrator engine."),
]

EXTRA_CATALOG_ENGINES = [
    ("provider.stdlib.geminirest", "provider", "provider_transport",
     "agent_core.engines.provider.lib_bejson_modern_agent_engine_provider_stdlib_rest.StdlibGeminiRestTransportEngine",
     "fallback", "linux,termux,macos", "Zero-AI_Core stdlib urllib Gemini REST fallback transport engine."),
    ("process.recorder.null", "process", "process_recorder",
     "agent_core.engines.process.lib_bejson_modern_agent_engine_process_recorder_null.NullProcessRecorderEngine",
     "fallback", "linux,termux,macos", "No-op process recorder engine for disabled or ephemeral runs."),
]


def _verify_importable(class_path: str) -> None:
    module_name, _, class_name = class_path.rpartition(".")
    mod = importlib.import_module(module_name)
    cls = getattr(mod, class_name)
    if not isinstance(cls, type):
        raise TypeError(f"{class_path} is not a class")


def build_engine_catalog() -> dict:
    values = []
    for _, _, canon, eid, sub, comp, os_list, desc in CANONICAL_MIGRATION_MAP:
        values.append([eid, sub, comp, canon, "engine", os_list, "active_baseline", desc])
    for eid, sub, comp, canon, role, os_list, desc in EXTRA_CATALOG_ENGINES:
        values.append([eid, sub, comp, canon, role, os_list, "standby_fallback", desc])
    return {
        "Format": "BEJSON",
        "Format_Version": "104a",
        "Format_Creator": "Elton Boehnen",
        "Records_Type": ["Engine_Catalog_Entry"],
        "Fields": [
            {"name": "engine_id", "type": "string"},
            {"name": "subsystem", "type": "string"},
            {"name": "component", "type": "string"},
            {"name": "class_path", "type": "string"},
            {"name": "role", "type": "string"},
            {"name": "supported_os", "type": "string"},
            {"name": "status", "type": "string"},
            {"name": "description", "type": "string"},
        ],
        "Values": values,
    }


def build_baseline_profile() -> dict:
    rows = [[slot, canon, f"Baseline v1 canonical engine for {sub}.{comp}."]
            for slot, _, canon, _, sub, comp, _, _ in CANONICAL_MIGRATION_MAP]
    return {
        "Format": "BEJSON",
        "Format_Version": "104a",
        "Format_Creator": "Elton Boehnen",
        "Records_Type": ["Runtime_Profile_Overlay"],
        "Fields": [
            {"name": "setting_name", "type": "string"},
            {"name": "setting_value", "type": "string"},
            {"name": "description", "type": "string"},
        ],
        "Values": rows,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Migrate Modern Agent config.json to canonical multi-engine taxonomy")
    parser.add_argument("--dry-run", action="store_true", help="Inspect and validate migration without writing files")
    parser.add_argument("--apply", action="store_true", help="Backup config.json and apply canonical taxonomy migration")
    args = parser.parse_args(argv)

    config_path = PROJECT_ROOT / "config" / "config.json"
    doc = json.loads(config_path.read_text(encoding="utf-8"))
    by_slot = {row[0]: row for row in CANONICAL_MIGRATION_MAP}

    pending = []
    for row in doc.get("Values", []):
        slot = row[0]
        if slot in by_slot:
            _, legacy, canon, *_ = by_slot[slot]
            _verify_importable(canon)
            if row[1] != canon:
                pending.append((slot, row[1], canon))

    for _, _, _, canon, *_ in EXTRA_CATALOG_ENGINES:
        _verify_importable(canon)

    print(f"Verified {len(CANONICAL_MIGRATION_MAP)} active slots + {len(EXTRA_CATALOG_ENGINES)} standby engines.")
    print(f"Pending config.json slot updates: {len(pending)}")
    for slot, old_val, new_val in pending:
        print(f"  {slot}: {old_val.rpartition('.')[2]} -> {new_val.rpartition('.')[2]}")

    if args.dry_run or not args.apply:
        return 0

    backups_dir = PROJECT_ROOT / "backups"
    backups_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup_path = backups_dir / f"config.json.{stamp}.bak"
    shutil.copy2(config_path, backup_path)

    for row in doc.get("Values", []):
        slot = row[0]
        if slot in by_slot:
            row[1] = by_slot[slot][2]

    write_document_atomically(config_path, doc)
    write_document_atomically(PROJECT_ROOT / "config" / "engine_catalog.104a.bejson", build_engine_catalog())
    profiles_dir = PROJECT_ROOT / "config" / "profiles"
    profiles_dir.mkdir(parents=True, exist_ok=True)
    write_document_atomically(profiles_dir / "baseline_v1.104a.bejson", build_baseline_profile())

    # Validate reloaded ModularConfig
    ModularConfig.from_file(config_path)
    print(f"Applied taxonomy migration (backup: {backup_path.name}).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
