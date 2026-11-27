"""Persistent session state, lossless compaction, relational knowledge fabric, and async consolidation exports."""

from meshguard.memory.async_consolidation import (
    after_agent_consolidation_callback,
    compute_consolidation_state_hash,
    flush_pending_memory_tasks,
    get_pending_memory_task_count,
)
from meshguard.memory.compaction import (
    ENGINEERING_COMPACTION_PROMPT_TEMPLATE,
    EngineeringEventSummarizer,
)
from meshguard.memory.knowledge_fabric import (
    DEFAULT_LESSON_TTL_DAYS,
    VALID_SOURCE_TYPES,
    PartRevisionKnowledgeFabric,
    clear_knowledge_fabric_cache,
    get_knowledge_fabric,
    recall_part_dfm_history,
)
from meshguard.memory.session_store import (
    create_session_service,
    mask_db_url_credentials,
    normalize_async_db_url,
)

__all__ = [
    "DEFAULT_LESSON_TTL_DAYS",
    "ENGINEERING_COMPACTION_PROMPT_TEMPLATE",
    "EngineeringEventSummarizer",
    "PartRevisionKnowledgeFabric",
    "VALID_SOURCE_TYPES",
    "after_agent_consolidation_callback",
    "clear_knowledge_fabric_cache",
    "compute_consolidation_state_hash",
    "create_session_service",
    "flush_pending_memory_tasks",
    "get_knowledge_fabric",
    "get_pending_memory_task_count",
    "mask_db_url_credentials",
    "normalize_async_db_url",
    "recall_part_dfm_history",
]
