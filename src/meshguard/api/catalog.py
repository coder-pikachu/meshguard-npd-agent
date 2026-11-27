"""3D CAD Asset Catalog, Operating Condition Profiles, and Custom Part Persistence Router.

Loads built-in reference CAD assets, dynamically discovers workspace uploads, merges
PII-scrubbed custom catalog overrides, resolves operating condition profiles & material
reference densities, and serves `/api/stl/catalog` and `/api/stl/catalog/custom`.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from typing import Any

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field

from meshguard.api.defects import _resolve_default_views_url
from meshguard.api.storage import (
    CUSTOM_CATALOG_FILENAME,
    CUSTOM_PROFILES_FILENAME,
    _load_uploaded_stl_filenames,
    _resolve_confined_file,
    _sync_persisted_uploads,
    redact_pii,
)
from meshguard.config.settings import MeshGuardSettings, get_settings
from meshguard.observability.logging import log_structured_event

router = APIRouter(tags=["MeshGuard Studio"])


class SaveCustomPartRequest(BaseModel):
    """Strict Pydantic v2 payload for persisting custom 3D component specs to the Studio catalog."""

    model_config = ConfigDict(extra="forbid")

    filename: str = Field(..., min_length=5, max_length=180)
    part_id: str = Field(..., min_length=2, max_length=48)
    name: str = Field(..., min_length=2, max_length=120)
    domain: str = Field(default="Custom 3D Component", min_length=2, max_length=120)
    subsystem_role: str = Field(default="auto", max_length=64)
    recommended_load_n: float = Field(..., ge=0.5, le=50000.0)
    recommended_temp_c: float = Field(..., ge=-60.0, le=500.0)
    recommended_mass_budget_g: float = Field(..., ge=0.1, le=25000.0)
    license: str = Field(default="Custom / Enterprise", max_length=64)


def _load_saved_custom_parts(settings: MeshGuardSettings) -> dict[str, dict[str, Any]]:
    """Load persisted custom catalog part definitions keyed by STL `filename`."""
    _sync_persisted_uploads(settings)
    store_path = settings.resolved_outputs_dir.resolve() / CUSTOM_CATALOG_FILENAME
    if not store_path.is_file():
        return {}
    try:
        raw = json.loads(store_path.read_text(encoding="utf-8"))
    except Exception as exc:
        log_structured_event(
            event_type="studio_custom_catalog_read_error",
            message=f"Could not parse custom catalog JSON store: {exc}",
            agent_name="studio_server",
            level=logging.WARNING,
            payload={"path": str(store_path)},
        )
        return {}

    mapped: dict[str, dict[str, Any]] = {}
    if isinstance(raw, dict):
        for key, val in raw.items():
            if isinstance(val, dict):
                fname = str(val.get("filename") or key).strip()
                if fname:
                    mapped[fname] = dict(val)
    elif isinstance(raw, list):
        for entry in raw:
            if isinstance(entry, dict):
                fname = str(entry.get("filename", "")).strip()
                if fname:
                    mapped[fname] = dict(entry)
    return mapped


def _load_custom_operating_profiles(settings: MeshGuardSettings) -> list[dict[str, Any]]:
    """Load AI-generated / persisted operating condition profiles from `custom_operating_profiles.json`."""
    _sync_persisted_uploads(settings)
    store_path = settings.resolved_outputs_dir.resolve() / CUSTOM_PROFILES_FILENAME
    if not store_path.is_file():
        return []
    try:
        raw = json.loads(store_path.read_text(encoding="utf-8"))
        if isinstance(raw, list):
            return [dict(p) for p in raw if isinstance(p, dict) and p.get("id")]
        if isinstance(raw, dict):
            return [dict(v) for v in raw.values() if isinstance(v, dict) and v.get("id")]
    except Exception:
        return []
    return []


def _save_custom_operating_profile(
    profile_record: dict[str, Any],
    settings: MeshGuardSettings,
) -> dict[str, Any]:
    """Persist an AI-generated operating condition profile (PII-scrubbed) for reuse in the dropdown."""
    outputs_dir = settings.resolved_outputs_dir.resolve()
    outputs_dir.mkdir(parents=True, exist_ok=True)

    clean_record = dict(profile_record)
    clean_record["label"] = redact_pii(str(clean_record.get("label", "AI-Identified Profile")).strip())
    clean_record["short_label"] = redact_pii(
        str(clean_record.get("short_label") or clean_record["label"]).strip()
    )
    clean_record["temp_rationale"] = redact_pii(str(clean_record.get("temp_rationale", "")).strip())
    if clean_record.get("load_rationale"):
        clean_record["load_rationale"] = redact_pii(str(clean_record["load_rationale"]).strip())
    if clean_record.get("mass_rationale"):
        clean_record["mass_rationale"] = redact_pii(str(clean_record["mass_rationale"]).strip())
    if clean_record.get("shape_summary"):
        clean_record["shape_summary"] = redact_pii(str(clean_record["shape_summary"]).strip())
    if clean_record.get("inferred_domain"):
        clean_record["inferred_domain"] = redact_pii(str(clean_record["inferred_domain"]).strip())
    clean_record["is_ai_generated"] = True

    existing = _load_custom_operating_profiles(settings)
    by_id: dict[str, dict[str, Any]] = {str(p["id"]): p for p in existing}
    by_id[str(clean_record["id"])] = clean_record

    ordered = [clean_record] + [p for pid, p in by_id.items() if pid != str(clean_record["id"])]
    serialized = json.dumps(ordered, indent=2)
    (outputs_dir / CUSTOM_PROFILES_FILENAME).write_text(serialized, encoding="utf-8")

    uploads_dir = settings.resolved_uploads_dir.resolve()
    if uploads_dir != settings.resolved_assets_dir.resolve():
        try:
            uploads_dir.mkdir(parents=True, exist_ok=True)
            (uploads_dir / CUSTOM_PROFILES_FILENAME).write_text(serialized, encoding="utf-8")
        except Exception:
            pass

    return clean_record


def _load_operating_profiles(
    settings: MeshGuardSettings,
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]], dict[str, str], str]:
    """Load domain-agnostic operating condition profiles from `data/operating_profiles.json` + saved AI profiles."""
    profiles_file = settings.repo_root / "data" / "operating_profiles.json"
    if profiles_file.is_file():
        raw = json.loads(profiles_file.read_text(encoding="utf-8"))
        base_profiles = [
            dict(p) for p in raw.get("profiles", []) if isinstance(p, dict) and p.get("id")
        ]
        aliases = {
            str(k): str(v)
            for k, v in (raw.get("legacy_aliases") or {}).items()
            if str(k).strip() and str(v).strip()
        }
        default_id = str(
            raw.get("default_profile") or (base_profiles[0]["id"] if base_profiles else "auto")
        )
    else:
        base_profiles = [
            {
                "id": "auto",
                "label": "Auto — Derive from 3D Dimensions & AI Vision",
                "short_label": "Auto (3D Geometry)",
                "temp_c": 85.0,
                "temp_rationale": "Standard continuous operating thermal envelope",
                "stress_target_mpa": 65.0,
                "density_ref_material": "6061-T6",
                "part_prefix": "CAD",
            }
        ]
        aliases = {}
        default_id = "auto"

    custom_ai_profiles = _load_custom_operating_profiles(settings)
    seen: set[str] = set()
    profiles: list[dict[str, Any]] = []
    for p in base_profiles + custom_ai_profiles:
        pid = str(p["id"])
        if pid not in seen:
            seen.add(pid)
            profiles.append(p)

    by_id = {str(p["id"]): p for p in profiles}
    if default_id not in by_id and profiles:
        default_id = str(profiles[0]["id"])
    return profiles, by_id, aliases, default_id


def _resolve_operating_profile(
    requested_profile: str,
    settings: MeshGuardSettings,
) -> tuple[str, dict[str, Any]]:
    """Resolve an operating profile ID (including saved AI profiles & legacy aliases)."""
    _, by_id, aliases, default_id = _load_operating_profiles(settings)
    cleaned = str(requested_profile or "").strip()
    if cleaned in by_id:
        return cleaned, by_id[cleaned]
    if cleaned in aliases and aliases[cleaned] in by_id:
        resolved_id = aliases[cleaned]
        return resolved_id, by_id[resolved_id]
    return default_id, by_id[default_id]


def _load_materials_reference_densities(settings: MeshGuardSettings) -> dict[str, Any]:
    """Load material densities (`g/cm3`) dynamically from `materials_knowledge_fabric.json`."""
    mat_path = settings.resolved_materials_db_path
    by_id: dict[str, float] = {}
    materials_list: list[dict[str, Any]] = []
    if mat_path.is_file():
        raw = json.loads(mat_path.read_text(encoding="utf-8"))
        for entry in raw.get("materials", []):
            if (
                isinstance(entry, dict)
                and entry.get("material_id")
                and entry.get("density_g_cm3")
            ):
                mid = str(entry["material_id"])
                dens = float(entry["density_g_cm3"])
                by_id[mid] = dens
                materials_list.append(
                    {
                        "material_id": mid,
                        "name": str(entry.get("name", mid)),
                        "category": str(entry.get("category", "")),
                        "density_g_cm3": dens,
                    }
                )
    return {
        "by_id": by_id,
        "materials": materials_list,
    }


def _load_catalog_items(settings: MeshGuardSettings) -> list[dict[str, Any]]:
    """Load built-in (`data/real_world_stl_catalog.json`), uploaded, and custom saved `.stl` entries."""
    _sync_persisted_uploads(settings)
    assets_dir = settings.resolved_assets_dir.resolve()
    outputs_dir = settings.resolved_outputs_dir.resolve()
    assets_dir.mkdir(parents=True, exist_ok=True)

    catalog_file = settings.repo_root / "data" / "real_world_stl_catalog.json"
    raw_catalog_items: list[dict[str, Any]] = []
    if catalog_file.is_file():
        loaded = json.loads(catalog_file.read_text(encoding="utf-8"))
        raw_catalog_items = list(loaded.get("assets", []))

    saved_custom_map = _load_saved_custom_parts(settings)
    explicitly_uploaded = _load_uploaded_stl_filenames(settings)

    builtin_defs: list[dict[str, Any]] = []
    seen_filenames: set[str] = set()

    for entry in raw_catalog_items:
        fname = str(entry.get("filename", "")).strip()
        if not fname or fname in seen_filenames:
            continue
        seen_filenames.add(fname)
        builtin_defs.append(dict(entry))

    disk_stls = sorted(
        (p for p in assets_dir.glob("*.stl") if p.is_file()),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    uploaded_defs: list[dict[str, Any]] = []
    for disk_stl in disk_stls:
        if disk_stl.name in seen_filenames:
            continue
        seen_filenames.add(disk_stl.name)
        stem_upper = re.sub(r"[^A-Z0-9]+", "-", disk_stl.stem.upper()).strip("-") or "CUSTOM"
        human_title = re.sub(r"[_-]+", " ", disk_stl.stem).strip().title() or "Uploaded 3D Component"
        uploaded_defs.append(
            {
                "asset_id": f"CAD-{stem_upper[:20]}",
                "filename": disk_stl.name,
                "name": f"{human_title} ({disk_stl.name})",
                "category": "Uploaded STL Models (Workspace)",
                "operating_profile": "auto",
                "domain": "Uploaded 3D CAD Component",
                "source_repo": "studio-upload",
                "license": "Custom Workspace",
                "recommended_load_n": None,
                "recommended_temp_c": None,
                "recommended_mass_budget_g": None,
                "is_custom_upload": True,
            }
        )

    # Place uploaded STL models ahead of reference library parts
    combined_defs: list[dict[str, Any]] = uploaded_defs + builtin_defs

    enriched_items: list[dict[str, Any]] = []
    for item in combined_defs:
        fname = str(item["filename"])
        merged_item = dict(item)
        if fname in explicitly_uploaded:
            merged_item["is_custom_upload"] = True

        saved_override = saved_custom_map.get(fname)
        if saved_override is not None:
            saved_part_id = str(
                saved_override.get("asset_id")
                or saved_override.get("part_id")
                or merged_item.get("asset_id", "")
            ).strip()
            merged_item["asset_id"] = saved_part_id or merged_item.get("asset_id", "CAD-PART")
            merged_item["name"] = str(saved_override.get("name") or merged_item["name"])
            merged_item["domain"] = str(saved_override.get("domain") or merged_item["domain"])
            merged_item["category"] = str(
                saved_override.get("category")
                or merged_item.get("category")
                or "Saved Custom Components"
            )
            profile_id, _ = _resolve_operating_profile(
                str(
                    saved_override.get("operating_profile")
                    or saved_override.get("subsystem_role")
                    or ""
                ),
                settings,
            )
            merged_item["operating_profile"] = profile_id
            merged_item["subsystem_role"] = profile_id
            merged_item["license"] = str(
                saved_override.get("license") or merged_item.get("license", "Custom / Enterprise")
            )
            merged_item["recommended_load_n"] = float(saved_override["recommended_load_n"])
            merged_item["recommended_temp_c"] = float(saved_override["recommended_temp_c"])
            merged_item["recommended_mass_budget_g"] = float(
                saved_override["recommended_mass_budget_g"]
            )
            merged_item["is_saved_custom"] = True
        else:
            raw_prof = str(
                merged_item.get("operating_profile") or merged_item.get("subsystem_role") or "auto"
            )
            profile_id, _ = _resolve_operating_profile(raw_prof, settings)
            merged_item["operating_profile"] = profile_id
            merged_item["subsystem_role"] = profile_id
            merged_item.setdefault(
                "category", str(merged_item.get("domain") or "Reference CAD Components")
            )
            merged_item.setdefault("is_saved_custom", False)

        stl_path = (assets_dir / fname).resolve()
        exists = stl_path.is_relative_to(assets_dir) and stl_path.is_file()
        size_bytes = int(stl_path.stat().st_size) if exists else 0
        views_url = _resolve_default_views_url(fname, assets_dir, outputs_dir)

        enriched_items.append(
            {
                **merged_item,
                "exists": exists,
                "size_bytes": size_bytes,
                "stl_url": f"/api/stl/files/assets/{fname}",
                "defects_url": f"/api/stl/defects/assets/{fname}",
                "default_views_url": views_url,
            }
        )

    return enriched_items


def _build_stl_catalog_payload(settings: MeshGuardSettings) -> dict[str, Any]:
    """Assemble the data-driven STL catalog, custom uploads, and operating condition profiles."""
    catalog_file = settings.repo_root / "data" / "real_world_stl_catalog.json"
    catalog_version = "2.0.0"
    license_policy = (
        "Apache-2.0 Synthetic + MIT Open-Source Production Mechanical & Automotive CAD Assets"
    )

    if catalog_file.is_file():
        loaded = json.loads(catalog_file.read_text(encoding="utf-8"))
        catalog_version = str(loaded.get("catalog_version", catalog_version))
        license_policy = str(loaded.get("license_policy", license_policy))

    enriched_items = _load_catalog_items(settings)
    profiles, _, _, default_profile = _load_operating_profiles(settings)
    return {
        "catalog_version": catalog_version,
        "license_policy": license_policy,
        "count": len(enriched_items),
        "default_operating_profile": default_profile,
        "operating_profiles": profiles,
        "assets": enriched_items,
    }


def _save_custom_catalog_part(
    req: SaveCustomPartRequest,
    settings: MeshGuardSettings,
) -> dict[str, Any]:
    """Validate, PII-scrub, and persist a custom part definition in `custom_catalog_parts.json`."""
    cleaned_filename = req.filename.strip()
    if (
        not cleaned_filename
        or "\x00" in cleaned_filename
        or "/" in cleaned_filename
        or "\\" in cleaned_filename
        or ".." in cleaned_filename
    ):
        _resolve_confined_file(cleaned_filename, "assets", settings)

    if not cleaned_filename.lower().endswith(".stl"):
        log_structured_event(
            event_type="studio_custom_part_extension_rejected",
            message="Rejected custom catalog save for non-STL filename.",
            agent_name="studio_server",
            level=logging.WARNING,
            payload={"filename": cleaned_filename},
        )
        raise HTTPException(
            status_code=400,
            detail="Custom catalog parts must reference a '.stl' mesh file inside 'assets/'.",
        )

    target = _resolve_confined_file(cleaned_filename, "assets", settings)

    scrubbed_part_id = redact_pii(req.part_id.strip())
    scrubbed_name = redact_pii(req.name.strip())
    scrubbed_domain = redact_pii(req.domain.strip())
    scrubbed_license = redact_pii(req.license.strip())
    validated_role, _ = _resolve_operating_profile(req.subsystem_role.strip(), settings)

    outputs_dir = settings.resolved_outputs_dir.resolve()
    outputs_dir.mkdir(parents=True, exist_ok=True)
    store_path = outputs_dir / CUSTOM_CATALOG_FILENAME

    saved_map = _load_saved_custom_parts(settings)
    persisted_record: dict[str, Any] = {
        "asset_id": scrubbed_part_id,
        "part_id": scrubbed_part_id,
        "name": scrubbed_name,
        "filename": target.name,
        "domain": scrubbed_domain,
        "subsystem_role": validated_role,
        "license": scrubbed_license,
        "recommended_load_n": float(req.recommended_load_n),
        "recommended_temp_c": float(req.recommended_temp_c),
        "recommended_mass_budget_g": float(req.recommended_mass_budget_g),
        "is_custom_upload": True,
        "is_saved_custom": True,
    }
    saved_map[target.name] = persisted_record
    serialized_custom = json.dumps(saved_map, indent=2, sort_keys=True)
    store_path.write_text(serialized_custom, encoding="utf-8")
    uploads_dir = settings.resolved_uploads_dir.resolve()
    if uploads_dir != settings.resolved_assets_dir.resolve():
        try:
            uploads_dir.mkdir(parents=True, exist_ok=True)
            (uploads_dir / CUSTOM_CATALOG_FILENAME).write_text(
                serialized_custom, encoding="utf-8"
            )
        except Exception:
            pass

    size_bytes = int(target.stat().st_size)
    assets_dir = settings.resolved_assets_dir.resolve()
    views_url = _resolve_default_views_url(target.name, assets_dir, outputs_dir)

    asset_payload: dict[str, Any] = {
        "asset_id": scrubbed_part_id,
        "name": scrubbed_name,
        "filename": target.name,
        "domain": scrubbed_domain,
        "subsystem_role": validated_role,
        "license": scrubbed_license,
        "recommended_load_n": float(req.recommended_load_n),
        "recommended_temp_c": float(req.recommended_temp_c),
        "recommended_mass_budget_g": float(req.recommended_mass_budget_g),
        "is_custom_upload": True,
        "is_saved_custom": True,
        "exists": True,
        "size_bytes": size_bytes,
        "stl_url": f"/api/stl/files/assets/{target.name}",
        "defects_url": f"/api/stl/defects/assets/{target.name}",
        "default_views_url": views_url,
    }

    log_structured_event(
        event_type="studio_custom_part_saved",
        message=f"Saved custom NPD catalog part '{scrubbed_part_id}' ({target.name}).",
        agent_name="studio_server",
        payload={
            "filename": target.name,
            "asset_id": scrubbed_part_id,
            "name": scrubbed_name,
            "domain": scrubbed_domain,
            "subsystem_role": validated_role,
            "recommended_load_n": float(req.recommended_load_n),
            "recommended_temp_c": float(req.recommended_temp_c),
            "recommended_mass_budget_g": float(req.recommended_mass_budget_g),
            "store_path": str(store_path),
        },
    )
    return {
        "status": "saved",
        "asset": asset_payload,
    }


@router.get("/api/stl/catalog")
async def list_stl_catalog(response: Response) -> dict[str, Any]:
    """Return built-in, uploaded, and saved custom STL assets with operating profiles."""
    curr = get_settings()
    response.headers["Cache-Control"] = "no-store, max-age=0"
    return await asyncio.to_thread(_build_stl_catalog_payload, curr)


@router.post("/api/stl/catalog/custom")
async def save_custom_catalog_part(req: SaveCustomPartRequest) -> dict[str, Any]:
    """Persist custom edited specs for a confined `.stl` asset into the Studio catalog."""
    curr = get_settings()
    return await asyncio.to_thread(_save_custom_catalog_part, req, curr)
