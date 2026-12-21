# Domains: [global, python, data_bejson, libraries_105]
"""
lib_bejson_modern_agent_engine_storage_shard_hashchain.py | Canonical Tier 1 SHA-256 hash-chained shard store engine | 10108 | 2026-11-29 | Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton | e56e2ad2-b2ed-454f-ba2a-3517ea8bd850
"""
from agent_core.primitives.lib_bejson_modern_agent_shard_writer import ShardWriter
from agent_core.spi.lib_bejson_modern_agent_interfaces import EngineLifecycleMixin, ShardStoreInterface

VERSION = 10108


class HashChainedShardStoreEngine(EngineLifecycleMixin, ShardWriter, ShardStoreInterface):
    """ShardWriter with every collaborator injected through SPI interfaces."""
