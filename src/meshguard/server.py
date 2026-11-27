"""Google-Native ADK FastAPI Server & 3D Generative Studio Workbench for MeshGuard NPD.

Slim ASGI entry point assembling `google.adk.cli.fast_api.get_fast_api_app(...)` with
graceful memory-flush lifespan, Content-Security-Policy (CSP) & HTTP security headers,
deterministic showcase seeding middleware, `/studio` UI routes, and modular FastAPI routers
from `meshguard.api.*`.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
import importlib.util
import inspect
import io
import logging
import os
from pathlib import Path
import subprocess
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from google.adk.cli.fast_api import get_fast_api_app
from PIL import Image, ImageDraw

from meshguard.api import (
    ALL_STUDIO_ROUTERS, FeedbackReviewStore, FeedbackSubmissionRequest,
    feedback_router, protocols_router,
)
from meshguard.api.architecture import (
    _build_studio_architecture_payload,
    _get_live_metrics_snapshot,
)
from meshguard.api.auth import (
    LOOPBACK_ORIGIN_RE,
    _ACTIVE_REAUTH_PROC,
    _AUTH_STATUS_CACHE,
    _LAST_AUTH_STATE,
    _check_gemini_auth_status,
    _enforce_local_auth_control_guard,
    _find_gcloud_binary,
    _is_loopback_origin,
    _reset_cached_adk_genai_clients,
    _sign_out_local_auth,
    _trigger_local_auth_refresh,
)
from meshguard.api.catalog import (
    SaveCustomPartRequest,
    _build_stl_catalog_payload,
    _load_materials_reference_densities,
    _load_operating_profiles,
    _resolve_operating_profile,
    _save_custom_catalog_part,
)
from meshguard.api.defects import (
    _extract_3d_defect_overlay,
    _get_or_render_4view_png,
    _resolve_default_views_url,
)
from meshguard.api.executions import (
    SHOWCASE_SESSION_ID,
    STUDIO_SESSION_USER_IDS,
    _build_showcase_seed_payload,
    _ensure_seed_showcase_execution,
    _resolve_caller_user_id,
    _summarize_adk_session,
    _validate_session_identifier,
)
from meshguard.api.spec_advisor import (
    AiSpecRecommendRequest,
    SpecAdvisorAiOutput,
    _recommend_specs_from_3d_shape,
)
from meshguard.api.storage import (
    ALLOWED_SERVE_EXTENSIONS,
    MAX_STL_UPLOAD_BYTES,
    _load_uploaded_stl_filenames,
    _record_uploaded_stl_filename,
    _resolve_adk_session_uri,
    _resolve_confined_file,
    _sanitize_stl_upload_filename,
    _sync_persisted_uploads,
    _validate_and_resolve_governed_file,
    redact_pii,
)
from meshguard.config.settings import get_settings
from meshguard.memory.async_consolidation import flush_pending_memory_tasks
from meshguard.observability.logging import log_structured_event
from meshguard.ui import get_studio_ui_dir

STUDIO_CONTENT_SECURITY_POLICY: str = (
    "default-src 'self'; "
    "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net blob:; "
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com https://www.nerdfonts.com https://cdn.jsdelivr.net; "
    "font-src 'self' https://fonts.gstatic.com https://www.nerdfonts.com https://cdn.jsdelivr.net data:; "
    "img-src 'self' data: blob:; "
    "connect-src 'self' https://cdn.jsdelivr.net https://fonts.googleapis.com https://fonts.gstatic.com https://www.nerdfonts.com data: blob:; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "frame-ancestors 'self'"
)

FAVICON_SVG: str = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32" fill="none">'
    '<rect width="32" height="32" rx="8" fill="#0F1624"/>'
    '<path d="M16 4L27 10.2V21.8L16 28L5 21.8V10.2L16 4Z" stroke="#60A5FA" stroke-width="2.2"/>'
    '<path d="M16 4V16M16 16L27 10.2M16 16L5 10.2M16 16V28" stroke="#34D399" stroke-width="1.8"/>'
    '<circle cx="16" cy="16" r="3" fill="#8AB4F8"/>'
    "</svg>"
)


def _build_favicon_ico_bytes() -> bytes:
    """Synthesize a crisp 32x32 MeshGuard `.ico` icon in memory so `/favicon.ico` never 404s."""
    img = Image.new("RGBA", (32, 32), (15, 22, 36, 255))
    draw = ImageDraw.Draw(img)
    draw.polygon(
        [(16, 4), (27, 10), (27, 22), (16, 28), (5, 22), (5, 10)],
        outline=(96, 165, 250, 255),
        width=2,
    )
    draw.line([(16, 4), (16, 28)], fill=(52, 211, 153, 255), width=2)
    draw.line([(5, 10), (16, 16), (27, 10)], fill=(52, 211, 153, 255), width=2)
    buf = io.BytesIO()
    img.save(buf, format="ICO", sizes=[(32, 32)])
    return buf.getvalue()


FAVICON_ICO_BYTES: bytes = _build_favicon_ico_bytes()


@asynccontextmanager
async def _meshguard_lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Flush in-flight background memory consolidation tasks cleanly on graceful shutdown."""
    try:
        yield
    finally:
        try:
            flushed = await flush_pending_memory_tasks()
            log_structured_event(
                event_type="studio_server_shutdown_flushed",
                message=(
                    f"Graceful shutdown flushed {len(flushed)} pending "
                    "background memory consolidation task(s)."
                ),
                agent_name="studio_server",
                payload={"flushed_memory_tasks": len(flushed)},
            )
        except Exception as exc:
            log_structured_event(
                event_type="studio_server_shutdown_flush_warning",
                message=f"Non-fatal warning while flushing pending memory tasks on shutdown: {exc}",
                agent_name="studio_server",
                level=logging.WARNING,
                payload={"error_type": type(exc).__name__},
            )


def create_studio_app() -> FastAPI:
    """Create the unified Google ADK + MeshGuard 3D Generative Studio FastAPI application."""
    settings = get_settings()
    settings.resolved_assets_dir.mkdir(parents=True, exist_ok=True)
    settings.resolved_outputs_dir.mkdir(parents=True, exist_ok=True)

    agents_dir = str(settings.repo_root / "src")
    session_uri = _resolve_adk_session_uri(settings)
    has_a2a = importlib.util.find_spec("a2a") is not None

    adk_kwargs: dict[str, Any] = {
        "agents_dir": agents_dir,
        "session_service_uri": session_uri,
        "web": True,
        "a2a": has_a2a,
        "auto_create_session": True,
    }
    adk_sig_params = inspect.signature(get_fast_api_app).parameters
    if "lifespan" in adk_sig_params:
        adk_kwargs["lifespan"] = _meshguard_lifespan

    artifacts_bucket = str(
        getattr(settings, "artifacts_bucket", "")
        or os.environ.get("MESHGUARD_ARTIFACTS_BUCKET", "")
    ).strip()
    if artifacts_bucket and "artifact_service_uri" in adk_sig_params:
        adk_kwargs["artifact_service_uri"] = (
            artifacts_bucket
            if artifacts_bucket.startswith("gs://")
            else f"gs://{artifacts_bucket}"
        )

    memory_bank_id = str(getattr(settings, "memory_bank_id", "") or "").strip()
    if memory_bank_id and "memory_service_uri" in adk_sig_params:
        adk_kwargs["memory_service_uri"] = (
            memory_bank_id
            if memory_bank_id.startswith("agentengine://")
            else f"agentengine://{memory_bank_id}"
        )

    if "logo_text" in adk_sig_params and "logo_image_url" in adk_sig_params:
        adk_kwargs["logo_text"] = "MeshGuard NPD"
        adk_kwargs["logo_image_url"] = "/studio/static/media/meshguard_logo.png"

    adk_app = get_fast_api_app(**adk_kwargs)
    adk_app.state.showcase_seed_checked = False
    adk_app.state.showcase_seed_lock = asyncio.Lock()

    @adk_app.middleware("http")
    async def security_headers_middleware(request: Request, call_next: Any) -> Response:
        response: Response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Content-Security-Policy", STUDIO_CONTENT_SECURITY_POLICY)
        return response

    @adk_app.middleware("http")
    async def ensure_showcase_seeded_middleware(request: Request, call_next: Any) -> Response:
        if (
            not getattr(adk_app.state, "showcase_seed_checked", False)
            and request.headers.get("x-meshguard-internal-seed") != "1"
            and (
                request.url.path.startswith("/apps/meshguard/users/")
                or request.url.path.startswith("/dev-ui")
                or request.url.path.startswith("/api/studio/executions")
            )
        ):
            await _ensure_seed_showcase_execution(adk_app, get_settings())
        return await call_next(request)

    # Remove ADK's default `GET / -> /dev-ui/` redirect so `/` opens MeshGuard 3D Studio
    # while `/dev-ui/` continues serving the official Google ADK Developer Trace & Graph UI.
    adk_app.router.routes[:] = [
        route for route in adk_app.router.routes if getattr(route, "path", None) != "/"
    ]

    ui_dir = get_studio_ui_dir()
    adk_app.mount(
        "/studio/static",
        StaticFiles(directory=str(ui_dir)),
        name="meshguard_studio_static",
    )

    @adk_app.get("/", include_in_schema=False)
    async def root_redirect() -> RedirectResponse:
        return RedirectResponse(url="/studio", status_code=307)

    @adk_app.get("/favicon.ico", include_in_schema=False)
    async def serve_favicon_ico() -> Response:
        favicon_file = ui_dir / "media" / "favicon.ico"
        favicon_bytes = favicon_file.read_bytes() if favicon_file.is_file() else FAVICON_ICO_BYTES
        return Response(
            content=favicon_bytes,
            media_type="image/x-icon",
            headers={"Cache-Control": "public, max-age=86400"},
        )

    @adk_app.get("/favicon.svg", include_in_schema=False)
    async def serve_favicon_svg() -> Response:
        return Response(
            content=FAVICON_SVG,
            media_type="image/svg+xml",
            headers={"Cache-Control": "public, max-age=86400"},
        )

    @adk_app.get("/studio", response_class=HTMLResponse, tags=["MeshGuard Studio"])
    @adk_app.get("/studio/", response_class=HTMLResponse, include_in_schema=False)
    async def serve_studio_workbench() -> HTMLResponse:
        html_path = ui_dir / "studio.html"
        if not html_path.is_file():
            raise HTTPException(status_code=500, detail="Studio HTML bundle is missing.")
        return HTMLResponse(content=html_path.read_text(encoding="utf-8"))

    for router in ALL_STUDIO_ROUTERS:
        adk_app.include_router(router)

    log_structured_event(
        event_type="studio_server_initialized",
        message="Initialized MeshGuard 3D Generative Studio + Google ADK FastAPI server.",
        agent_name="studio_server",
        payload={
            "agents_dir": agents_dir,
            "a2a_enabled": has_a2a,
            "location": settings.google_cloud_location,
            "modular_routers": len(ALL_STUDIO_ROUTERS),
            "protocols_router_mounted": protocols_router is not None,
        },
    )
    return adk_app


app: FastAPI = create_studio_app()

__all__ = [
    "ALLOWED_SERVE_EXTENSIONS",
    "AiSpecRecommendRequest",
    "FeedbackReviewStore", "FeedbackSubmissionRequest",
    "LOOPBACK_ORIGIN_RE",
    "MAX_STL_UPLOAD_BYTES",
    "Path",
    "SHOWCASE_SESSION_ID",
    "STUDIO_CONTENT_SECURITY_POLICY",
    "STUDIO_SESSION_USER_IDS",
    "SaveCustomPartRequest",
    "SpecAdvisorAiOutput",
    "_ACTIVE_REAUTH_PROC",
    "_AUTH_STATUS_CACHE",
    "_LAST_AUTH_STATE",
    "_build_showcase_seed_payload",
    "_build_stl_catalog_payload",
    "_build_studio_architecture_payload",
    "_check_gemini_auth_status",
    "_enforce_local_auth_control_guard",
    "_ensure_seed_showcase_execution",
    "_extract_3d_defect_overlay",
    "_find_gcloud_binary",
    "_get_live_metrics_snapshot",
    "_get_or_render_4view_png",
    "_is_loopback_origin",
    "_load_materials_reference_densities",
    "_load_operating_profiles",
    "_load_uploaded_stl_filenames",
    "_recommend_specs_from_3d_shape",
    "_record_uploaded_stl_filename",
    "_reset_cached_adk_genai_clients",
    "_resolve_adk_session_uri",
    "_resolve_caller_user_id",
    "_resolve_confined_file",
    "_resolve_default_views_url",
    "_resolve_operating_profile",
    "_sanitize_stl_upload_filename",
    "_save_custom_catalog_part",
    "_sign_out_local_auth",
    "_summarize_adk_session",
    "_sync_persisted_uploads",
    "_trigger_local_auth_refresh",
    "_validate_and_resolve_governed_file",
    "_validate_session_identifier",
    "app",
    "create_studio_app",
    "feedback_router", "protocols_router",
    "redact_pii",
    "subprocess",
]
