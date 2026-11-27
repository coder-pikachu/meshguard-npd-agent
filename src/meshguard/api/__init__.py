"""Modular FastAPI Routers for MeshGuard 3D Generative Studio (`src/meshguard/api/`)."""

from __future__ import annotations

from fastapi import APIRouter

from meshguard.api.architecture import router as architecture_router
from meshguard.api.auth import router as auth_router
from meshguard.api.catalog import SaveCustomPartRequest, router as catalog_router
from meshguard.api.defects import router as defects_router
from meshguard.api.executions import router as executions_router
from meshguard.api.feedback import (
    FeedbackReviewStore,
    FeedbackSubmissionRequest,
    feedback_router,
)
from meshguard.api.spec_advisor import (
    AiSpecRecommendRequest,
    SpecAdvisorAiOutput,
    router as spec_advisor_router,
)
from meshguard.api.storage import redact_pii, router as storage_router

protocols_router: APIRouter | None
try:
    from meshguard.api.a2ui_templates import protocols_router
except ImportError:
    try:
        from meshguard.api.a2ui_templates import router as protocols_router
    except ImportError:
        protocols_router = None

_CORE_STUDIO_ROUTERS: tuple[APIRouter, ...] = (
    architecture_router,
    auth_router,
    executions_router,
    catalog_router,
    storage_router,
    spec_advisor_router,
    defects_router,
    feedback_router,
)

ALL_STUDIO_ROUTERS: tuple[APIRouter, ...] = (
    (*_CORE_STUDIO_ROUTERS, protocols_router)
    if protocols_router is not None
    else _CORE_STUDIO_ROUTERS
)

__all__ = [
    "ALL_STUDIO_ROUTERS",
    "AiSpecRecommendRequest",
    "FeedbackReviewStore",
    "FeedbackSubmissionRequest",
    "SaveCustomPartRequest",
    "SpecAdvisorAiOutput",
    "architecture_router",
    "auth_router",
    "catalog_router",
    "defects_router",
    "executions_router",
    "feedback_router",
    "protocols_router",
    "redact_pii",
    "spec_advisor_router",
    "storage_router",
]
