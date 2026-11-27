"""Governed CAD & ECN Storage Confinement, Upload Persistence, and File Streaming Router.

Enforces strict workspace confinement inside `assets/` and `outputs/`, extension allowlists,
upload filename sanitization, 50 MB upload caps, persistent upload mirroring (GCS FUSE / volume),
and PII redaction helpers shared across Studio API routers.
"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import logging
from pathlib import Path
import re
from typing import Any

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import FileResponse

from meshguard.config.settings import MeshGuardSettings, get_settings
from meshguard.observability.logging import log_structured_event
from meshguard.security import pii_redactor as _pii_redactor_mod
from meshguard.security.pii_redactor import get_pii_redactor

MAX_STL_UPLOAD_BYTES: int = 50 * 1024 * 1024
ALLOWED_SERVE_EXTENSIONS: frozenset[str] = frozenset({".stl", ".png", ".json"})
SAFE_FILENAME_STEM_RE: re.Pattern[str] = re.compile(r"[^A-Za-z0-9._-]+")
CUSTOM_CATALOG_FILENAME: str = "custom_catalog_parts.json"
UPLOADED_MANIFEST_FILENAME: str = "uploaded_stl_manifest.json"
CUSTOM_PROFILES_FILENAME: str = "custom_operating_profiles.json"

MEDIA_TYPES_BY_EXT: dict[str, str] = {
    ".stl": "model/stl",
    ".png": "image/png",
    ".json": "application/json",
}

router = APIRouter(tags=["MeshGuard Studio"])


def redact_pii(text: str) -> str:
    """Scrub sensitive PII, VINs, contract IDs, and API keys via MeshGuard PIIRedactor."""
    direct_fn = getattr(_pii_redactor_mod, "redact_pii", None)
    if callable(direct_fn):
        return str(direct_fn(text))
    return get_pii_redactor().redact_text(text)


def _resolve_adk_session_uri(settings: MeshGuardSettings) -> str:
    """Resolve ADK session URI, falling back from aiosqlite to stdlib sqlite when greenlet is absent."""
    session_uri = settings.resolved_session_db_url
    if (
        session_uri.startswith("sqlite+aiosqlite:///")
        and importlib.util.find_spec("greenlet") is None
    ):
        return "sqlite:///" + session_uri.removeprefix("sqlite+aiosqlite:///")
    return session_uri


def _validate_and_resolve_governed_file(
    scope: str,
    filename: str,
    settings: MeshGuardSettings,
) -> tuple[Path, str]:
    """Enforce strict directory confinement and extension allowlisting for CAD/ECN file streaming."""
    if scope not in {"assets", "outputs"}:
        log_structured_event(
            event_type="studio_invalid_storage_scope",
            message=f"Rejected governed file request with invalid scope '{scope}'.",
            agent_name="studio_server",
            level=logging.WARNING,
            payload={"scope": scope, "filename": filename},
        )
        raise HTTPException(
            status_code=400,
            detail=f"Invalid governed storage scope '{scope}'. Must be 'assets' or 'outputs'.",
        )

    if (
        not filename
        or "\x00" in filename
        or "/" in filename
        or "\\" in filename
        or ".." in filename
    ):
        log_structured_event(
            event_type="studio_path_traversal_blocked",
            message="Blocked path traversal or directory separator in governed file download.",
            agent_name="studio_server",
            level=logging.WARNING,
            payload={"scope": scope, "attempted_filename": filename},
        )
        raise HTTPException(
            status_code=403,
            detail="Path confinement violation: directory separators and '..' traversal tokens are prohibited.",
        )

    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_SERVE_EXTENSIONS:
        log_structured_event(
            event_type="studio_disallowed_extension_blocked",
            message=f"Blocked governed file download for disallowed extension '{ext}'.",
            agent_name="studio_server",
            level=logging.WARNING,
            payload={"scope": scope, "filename": filename, "extension": ext},
        )
        raise HTTPException(
            status_code=403,
            detail="File extension is not permitted. Only '.stl', '.png', and '.json' artifacts are served.",
        )

    base_dir = (
        settings.resolved_assets_dir.resolve()
        if scope == "assets"
        else settings.resolved_outputs_dir.resolve()
    )
    target = (base_dir / filename).resolve()
    if not target.is_relative_to(base_dir) or target.parent != base_dir:
        log_structured_event(
            event_type="studio_confinement_escape_blocked",
            message="Blocked resolved file path escaping governed storage directory.",
            agent_name="studio_server",
            level=logging.WARNING,
            payload={"scope": scope, "filename": filename},
        )
        raise HTTPException(
            status_code=403,
            detail="Path confinement violation: resolved path escaped governed workspace directory.",
        )

    if not target.is_file():
        raise HTTPException(
            status_code=404,
            detail=f"Governed artifact '{filename}' not found in '{scope}/'.",
        )

    return target, MEDIA_TYPES_BY_EXT[ext]


def _resolve_confined_file(
    filename: str,
    scope: str = "assets",
    settings: MeshGuardSettings | None = None,
) -> Path:
    """Resolve `filename` strictly inside governed `assets/` or `outputs/` workspace roots."""
    active_settings = settings or get_settings()
    target, _ = _validate_and_resolve_governed_file(scope, filename, active_settings)
    return target


def _sanitize_stl_upload_filename(raw_filename: str | None) -> str:
    """Validate raw client upload filename and sanitize into a flat `[A-Za-z0-9._-]+.stl` basename."""
    if not raw_filename or not raw_filename.strip():
        raise HTTPException(status_code=400, detail="Upload filename must not be empty.")

    cleaned = raw_filename.strip()
    if "\x00" in cleaned or "/" in cleaned or "\\" in cleaned or ".." in cleaned:
        log_structured_event(
            event_type="studio_upload_traversal_blocked",
            message="Rejected STL upload containing path traversal or directory separator tokens.",
            agent_name="studio_server",
            level=logging.WARNING,
            payload={"attempted_filename": raw_filename},
        )
        raise HTTPException(
            status_code=403,
            detail="Path confinement violation: upload filename cannot contain '/', '\\', or '..'.",
        )

    candidate = Path(cleaned)
    if candidate.suffix.lower() != ".stl":
        log_structured_event(
            event_type="studio_upload_extension_rejected",
            message="Rejected upload with non-STL file extension.",
            agent_name="studio_server",
            level=logging.WARNING,
            payload={"attempted_filename": raw_filename, "suffix": candidate.suffix},
        )
        raise HTTPException(
            status_code=400,
            detail="Invalid CAD upload format: only '.stl' mesh files are accepted.",
        )

    stem = SAFE_FILENAME_STEM_RE.sub("_", candidate.stem).strip("._-")
    if not stem or ".." in stem:
        stem = "uploaded_cad_part"
    return f"{stem}.stl"


def _sync_persisted_uploads(settings: MeshGuardSettings) -> None:
    """Hydrate uploaded `.stl` files and custom catalog/profile JSON from `resolved_uploads_dir`."""
    assets_dir = settings.resolved_assets_dir.resolve()
    uploads_dir = settings.resolved_uploads_dir.resolve()
    outputs_dir = settings.resolved_outputs_dir.resolve()
    assets_dir.mkdir(parents=True, exist_ok=True)
    outputs_dir.mkdir(parents=True, exist_ok=True)
    if uploads_dir == assets_dir or not uploads_dir.exists():
        return

    try:
        for persisted_stl in uploads_dir.glob("*.stl"):
            if not persisted_stl.is_file():
                continue
            dest = (assets_dir / persisted_stl.name).resolve()
            if dest.is_relative_to(assets_dir) and dest.parent == assets_dir:
                if not dest.is_file() or persisted_stl.stat().st_size != dest.stat().st_size:
                    dest.write_bytes(persisted_stl.read_bytes())

        for meta_name in (
            CUSTOM_CATALOG_FILENAME,
            UPLOADED_MANIFEST_FILENAME,
            CUSTOM_PROFILES_FILENAME,
        ):
            persisted_meta = uploads_dir / meta_name
            local_meta = outputs_dir / meta_name
            if persisted_meta.is_file() and not local_meta.is_file():
                local_meta.write_text(persisted_meta.read_text(encoding="utf-8"), encoding="utf-8")

        ecn_store = uploads_dir / "ecn_releases"
        if ecn_store.is_dir():
            for persisted_ecn in ecn_store.iterdir():
                if not persisted_ecn.is_file():
                    continue
                if persisted_ecn.suffix.lower() not in {".json", ".stl"}:
                    continue
                dest = (outputs_dir / persisted_ecn.name).resolve()
                if dest.is_relative_to(outputs_dir) and dest.parent == outputs_dir:
                    if not dest.is_file() or persisted_ecn.stat().st_size != dest.stat().st_size:
                        dest.write_bytes(persisted_ecn.read_bytes())
    except Exception as exc:
        log_structured_event(
            event_type="studio_uploads_sync_warning",
            message=f"Non-fatal warning syncing persisted uploads directory: {exc}",
            agent_name="studio_server",
            level=logging.WARNING,
            payload={"uploads_dir": str(uploads_dir)},
        )


def _load_uploaded_stl_filenames(settings: MeshGuardSettings) -> set[str]:
    """Return set of filenames explicitly uploaded via `POST /api/stl/upload`."""
    manifest_path = settings.resolved_outputs_dir.resolve() / UPLOADED_MANIFEST_FILENAME
    if not manifest_path.is_file():
        return set()
    try:
        raw = json.loads(manifest_path.read_text(encoding="utf-8"))
        if isinstance(raw, list):
            return {str(x).strip() for x in raw if str(x).strip()}
    except Exception:
        return set()
    return set()


def _record_uploaded_stl_filename(filename: str, settings: MeshGuardSettings) -> None:
    """Persist `filename` in `uploaded_stl_manifest.json` (and mirror to `resolved_uploads_dir` if mounted)."""
    outputs_dir = settings.resolved_outputs_dir.resolve()
    outputs_dir.mkdir(parents=True, exist_ok=True)
    current = _load_uploaded_stl_filenames(settings)
    current.add(filename)
    serialized = json.dumps(sorted(current), indent=2)
    (outputs_dir / UPLOADED_MANIFEST_FILENAME).write_text(serialized, encoding="utf-8")

    uploads_dir = settings.resolved_uploads_dir.resolve()
    if uploads_dir != settings.resolved_assets_dir.resolve():
        try:
            uploads_dir.mkdir(parents=True, exist_ok=True)
            (uploads_dir / UPLOADED_MANIFEST_FILENAME).write_text(serialized, encoding="utf-8")
        except Exception:
            pass


def _persist_uploaded_stl(
    safe_name: str,
    raw_bytes: bytes,
    settings: MeshGuardSettings,
) -> None:
    """Write uploaded STL into governed `assets/` and mirror to persistent uploads store if configured."""
    assets_dir = settings.resolved_assets_dir.resolve()
    assets_dir.mkdir(parents=True, exist_ok=True)
    target = (assets_dir / safe_name).resolve()
    if not target.is_relative_to(assets_dir) or target.parent != assets_dir:
        raise HTTPException(
            status_code=403,
            detail="Path confinement violation: upload target escaped governed assets directory.",
        )

    target.write_bytes(raw_bytes)

    uploads_dir = settings.resolved_uploads_dir.resolve()
    if uploads_dir != assets_dir:
        try:
            uploads_dir.mkdir(parents=True, exist_ok=True)
            mirror_target = (uploads_dir / safe_name).resolve()
            if mirror_target.is_relative_to(uploads_dir) and mirror_target.parent == uploads_dir:
                mirror_target.write_bytes(raw_bytes)
        except Exception as exc:
            log_structured_event(
                event_type="studio_stl_upload_mirror_warning",
                message=f"Could not mirror uploaded STL '{safe_name}' to persistent store: {exc}",
                agent_name="studio_server",
                level=logging.WARNING,
                payload={"filename": safe_name},
            )

    _record_uploaded_stl_filename(safe_name, settings)


@router.post("/api/stl/upload")
async def upload_stl_asset(file: UploadFile = File(...)) -> dict[str, Any]:
    """Accept an engineer-uploaded `.stl` asset strictly confined to `assets/`."""
    curr = get_settings()
    safe_name = _sanitize_stl_upload_filename(file.filename)

    raw_bytes = await file.read(MAX_STL_UPLOAD_BYTES + 1)
    if len(raw_bytes) == 0:
        raise HTTPException(
            status_code=400,
            detail="Uploaded STL file is empty (0 bytes).",
        )
    if len(raw_bytes) > MAX_STL_UPLOAD_BYTES:
        raise HTTPException(
            status_code=400,
            detail="Uploaded STL file exceeds the 50 MB governed size limit.",
        )

    await asyncio.to_thread(_persist_uploaded_stl, safe_name, raw_bytes, curr)
    log_structured_event(
        event_type="studio_stl_uploaded",
        message=f"Stored engineer-uploaded STL '{safe_name}' ({len(raw_bytes)} bytes).",
        agent_name="studio_server",
        payload={
            "filename": safe_name,
            "size_bytes": len(raw_bytes),
            "stl_url": f"/api/stl/files/assets/{safe_name}",
        },
    )
    return {
        "status": "uploaded",
        "filename": safe_name,
        "size_bytes": len(raw_bytes),
        "stl_url": f"/api/stl/files/assets/{safe_name}",
        "views_url": f"/api/stl/views/assets/{safe_name}",
    }


@router.get("/api/stl/files/{scope}/{filename:path}")
async def stream_governed_file(scope: str, filename: str) -> FileResponse:
    """Stream a governed `.stl`, `.png`, or `.json` file from `assets/` or `outputs/`."""
    curr = get_settings()
    target, media_type = _validate_and_resolve_governed_file(scope, filename, curr)
    return FileResponse(
        path=str(target),
        media_type=media_type,
        filename=target.name,
    )


@router.get("/api/outputs/{filename:path}")
async def stream_output_artifact(filename: str) -> FileResponse:
    """Stream a governed output artifact (repaired STL, PNG, or ECN manifest JSON) from `outputs/`."""
    curr = get_settings()
    target, media_type = _validate_and_resolve_governed_file("outputs", filename, curr)
    return FileResponse(
        path=str(target),
        media_type=media_type,
        filename=target.name,
    )
