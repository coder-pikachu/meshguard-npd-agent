"""Canonical ADK Entrypoint (`root_agent`, `app`, and `create_meshguard_runner`).

History Compaction, Context Caching, Resumability, Persistent Session State, Memory & Artifacts:
- Configures ADK `EventsCompactionConfig(compaction_interval=3, overlap_size=1, token_threshold=12000, event_retention_size=2, summarizer=EngineeringEventSummarizer(llm=get_compaction_model()))`
  to bound long multi-iteration CAD repair and material re-evaluation histories without truncating
  5-material physics evaluations or critical boundary conditions.
- Enables `ContextCacheConfig(cache_intervals=10, ttl_seconds=1800, min_tokens=1024)` and
  `ResumabilityConfig(is_resumable=True)` on `App` for prefix reuse and HITL pause/resume.
- Registers `SecurityGuardrailPlugin` and `AuditObservabilityPlugin` globally across all agents
  and tools inside the ADK `App`.
- Provides `create_meshguard_runner()` binding `App` directly to the PII-redacting persistent
  SQLite / Cloud SQL session service (`create_session_service()`), regional Vertex AI Memory Bank
  or `InMemoryMemoryService` (`create_memory_service()`), and GCS or `InMemoryArtifactService`
  (`create_artifact_service()`).
"""

from __future__ import annotations

import logging

from google.adk.agents.context_cache_config import ContextCacheConfig
from google.adk.apps import App
from google.adk.apps.app import EventsCompactionConfig, ResumabilityConfig
from google.adk.artifacts import (
    BaseArtifactService,
    GcsArtifactService,
    InMemoryArtifactService,
)
from google.adk.memory import (
    BaseMemoryService,
    InMemoryMemoryService,
    VertexAiMemoryBankService,
)
from google.adk.runners import Runner

from meshguard.agents.coordinator import (
    build_meshguard_coordinator,
    meshguard_coordinator,
)
from meshguard.config.model_router import get_compaction_model
from meshguard.config.settings import get_settings
from meshguard.memory.compaction import EngineeringEventSummarizer
from meshguard.memory.session_store import create_session_service
from meshguard.observability.logging import log_structured_event
from meshguard.plugins.audit_observability_plugin import AuditObservabilityPlugin
from meshguard.plugins.security_guardrail_plugin import SecurityGuardrailPlugin


def create_events_compaction_config() -> EventsCompactionConfig:
    """Create lossless sliding-window & token-threshold `EventsCompactionConfig`."""
    return EventsCompactionConfig(
        compaction_interval=3,
        overlap_size=1,
        token_threshold=12000,
        event_retention_size=2,
        summarizer=EngineeringEventSummarizer(llm=get_compaction_model()),
    )


def create_context_cache_config() -> ContextCacheConfig:
    """Create ADK `ContextCacheConfig` for cross-turn prompt prefix caching."""
    return ContextCacheConfig(
        cache_intervals=10,
        ttl_seconds=1800,
        min_tokens=1024,
    )


def create_resumability_config() -> ResumabilityConfig:
    """Create ADK `ResumabilityConfig` enabling HITL pause and invocation resumption."""
    return ResumabilityConfig(is_resumable=True)


def create_memory_service() -> BaseMemoryService:
    """Create regional Vertex AI Memory Bank service when configured, else `InMemoryMemoryService`."""
    settings = get_settings()
    memory_bank_id = settings.memory_bank_id.strip()
    if memory_bank_id:
        region = (settings.memory_bank_location or "").strip()
        if not region or region.lower() == "global":
            region = "us-central1"
        try:
            service: BaseMemoryService = VertexAiMemoryBankService(
                project=settings.google_cloud_project or None,
                location=region,
                agent_engine_id=memory_bank_id,
            )
            log_structured_event(
                event_type="memory_service_initialized",
                message=f"Initialized VertexAiMemoryBankService in regional endpoint '{region}'.",
                agent_name="memory_subsystem",
                payload={
                    "backend": "vertex_ai_memory_bank",
                    "location": region,
                    "memory_bank_id": memory_bank_id,
                },
            )
            return service
        except Exception as exc:
            log_structured_event(
                event_type="memory_service_init_fallback",
                message=f"Falling back to InMemoryMemoryService after Vertex init error: {exc}",
                agent_name="memory_subsystem",
                level=logging.WARNING,
                payload={"location": region, "memory_bank_id": memory_bank_id},
            )

    fallback = InMemoryMemoryService()
    log_structured_event(
        event_type="memory_service_initialized",
        message="Initialized InMemoryMemoryService for local runtime.",
        agent_name="memory_subsystem",
        payload={"backend": "in_memory"},
    )
    return fallback


def create_artifact_service() -> BaseArtifactService:
    """Create `GcsArtifactService` when `MESHGUARD_ARTIFACTS_BUCKET` is set, else `InMemoryArtifactService`."""
    settings = get_settings()
    bucket_name = settings.artifacts_bucket.strip()
    if bucket_name:
        try:
            service: BaseArtifactService = GcsArtifactService(bucket_name=bucket_name)
            log_structured_event(
                event_type="artifact_service_initialized",
                message=f"Initialized GcsArtifactService for bucket '{bucket_name}'.",
                agent_name="memory_subsystem",
                payload={"backend": "gcs", "bucket_name": bucket_name},
            )
            return service
        except Exception as exc:
            log_structured_event(
                event_type="artifact_service_init_fallback",
                message=f"Falling back to InMemoryArtifactService after GCS init error: {exc}",
                agent_name="memory_subsystem",
                level=logging.WARNING,
                payload={"bucket_name": bucket_name},
            )

    fallback = InMemoryArtifactService()
    log_structured_event(
        event_type="artifact_service_initialized",
        message="Initialized InMemoryArtifactService for local runtime.",
        agent_name="memory_subsystem",
        payload={"backend": "in_memory"},
    )
    return fallback


def create_meshguard_app() -> App:
    """Assemble a fresh MeshGuard ADK `App` with guardrails, audit tracing, compaction, caching, and resumability."""
    coordinator = build_meshguard_coordinator()
    return App(
        name="meshguard",
        root_agent=coordinator,
        plugins=[
            SecurityGuardrailPlugin(),
            AuditObservabilityPlugin(),
        ],
        events_compaction_config=create_events_compaction_config(),
        context_cache_config=create_context_cache_config(),
        resumability_config=create_resumability_config(),
    )


def create_meshguard_runner(db_url: str | None = None) -> Runner:
    """Create a production ADK `Runner` wired to session, memory, and artifact services."""
    return Runner(
        app=create_meshguard_app(),
        session_service=create_session_service(db_url=db_url),
        memory_service=create_memory_service(),
        artifact_service=create_artifact_service(),
    )


root_agent = meshguard_coordinator
app = App(
    name="meshguard",
    root_agent=root_agent,
    plugins=[
        SecurityGuardrailPlugin(),
        AuditObservabilityPlugin(),
    ],
    events_compaction_config=create_events_compaction_config(),
    context_cache_config=create_context_cache_config(),
    resumability_config=create_resumability_config(),
)

__all__ = [
    "app",
    "create_artifact_service",
    "create_context_cache_config",
    "create_events_compaction_config",
    "create_memory_service",
    "create_meshguard_app",
    "create_meshguard_runner",
    "create_resumability_config",
    "root_agent",
]
