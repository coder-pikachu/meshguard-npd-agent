"""ADK Execution History, Signed ECN Ledger, IAP/OIDC Identity Resolver & Deterministic Showcase Seeding.

Provides:
- `_resolve_caller_user_id` reading Google Cloud IAP / OIDC identity headers
  (`X-Goog-Authenticated-User-Email`, `X-Forwarded-User`) pseudonymized via `PIIRedactor`
  with clean local fallback (`"user"`), scoping session lookups per authenticated tenant.
- Real deterministic showcase seeding (`_build_showcase_seed_payload`) executing the actual
  4 MeshGuard physics & CAD tools (`inspect_stl_geometry`, `repair_and_scale_stl`,
  `evaluate_material_and_safety_factor`, `export_approved_ecn_revision`) on `bracket_rev_a.stl`
  with zero hardcoded fake safety factors or SHA-256 digests.
- `/api/studio/executions`, `/api/studio/signoffs`, and `/api/studio/executions/{session_id:path}`.
"""

from __future__ import annotations

import asyncio
from datetime import datetime
import json
import logging
from pathlib import Path
import re
import shutil
from typing import Any

from fastapi import APIRouter, FastAPI, HTTPException, Request, Response
from google.adk.events import Event
from google.genai import types
import httpx

from meshguard.api.storage import (
    _resolve_adk_session_uri,
    _sync_persisted_uploads,
    redact_pii,
)
from meshguard.config.settings import MeshGuardSettings, get_settings
from meshguard.observability.logging import log_structured_event
from meshguard.security.pii_redactor import get_pii_redactor
from meshguard.tools.evaluate_material_safety import evaluate_material_and_safety_factor
from meshguard.tools.export_approved_ecn import export_approved_ecn_revision
from meshguard.tools.inspect_stl_geometry import inspect_stl_geometry
from meshguard.tools.repair_and_scale_stl import repair_and_scale_stl

SESSION_ID_ALLOWLIST_RE: re.Pattern[str] = re.compile(r"^[A-Za-z0-9._-]{1,128}$")
SHOWCASE_SESSION_ID: str = "demo-ev-brkt-402-showcase"
STUDIO_SESSION_USER_IDS: tuple[str, str] = ("user", "dre_studio_engineer")
PART_ID_PROMPT_RE: re.Pattern[str] = re.compile(r"""part_id\s*=\s*['"]?([A-Za-z0-9_-]+)""")
STL_FILENAME_RE: re.Pattern[str] = re.compile(r"""([A-Za-z0-9._/-]+\.stl)""", re.IGNORECASE)
_LEGACY_FAKE_TEST_SHA256: str = (
    "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08"
)

STAGE_LABELS: dict[str, str] = {
    "ecn_released": "Step 4 · ECN Released",
    "awaiting_hitl": "Step 4 · Awaiting HITL Sign-Off",
    "physics_evaluated": "Step 3 · 5-Material Physics",
    "healed": "Step 3 · 1:1 mm Healed",
    "preflight": "Step 2 · Pre-Flight Audited",
    "chat": "Step 1 · Engineering Chat",
}

router = APIRouter(tags=["MeshGuard Studio"])


def _validate_session_identifier(raw_id: str, field_name: str = "session_id") -> str:
    """Validate ADK session or user identifier against a strict character allowlist."""
    if not raw_id:
        raise HTTPException(status_code=400, detail=f"'{field_name}' must not be empty.")
    if ".." in raw_id or not SESSION_ID_ALLOWLIST_RE.fullmatch(raw_id):
        log_structured_event(
            event_type="studio_invalid_session_id_blocked",
            message=f"Rejected '{field_name}' failing strict session identifier allowlist.",
            agent_name="studio_server",
            level=logging.WARNING,
            payload={"field": field_name, "attempted_value": redact_pii(raw_id)},
        )
        raise HTTPException(
            status_code=403,
            detail=(
                f"Invalid '{field_name}': only 1-128 characters matching [A-Za-z0-9._-] "
                "without '..' are permitted."
            ),
        )
    return raw_id


def _extract_authenticated_identity_header(request: Request) -> str | None:
    """Extract Cloud Run IAP / OIDC authenticated user identity header if present."""
    raw_iap = (request.headers.get("x-goog-authenticated-user-email") or "").strip()
    raw_fwd = (request.headers.get("x-forwarded-user") or "").strip()
    raw_identity = raw_iap or raw_fwd
    if not raw_identity:
        return None
    if ":" in raw_identity:
        _, raw_identity = raw_identity.split(":", 1)
    cleaned = raw_identity.strip()
    return cleaned or None


def _resolve_caller_scope(
    request: Request,
    requested_user_id: str | None = None,
) -> tuple[str, bool]:
    """Resolve `(user_id, is_authenticated_header)` enforcing tenant isolation under IAP/OIDC."""
    auth_identity = _extract_authenticated_identity_header(request)
    if auth_identity:
        pseudonym = get_pii_redactor().pseudonymize_user_id(auth_identity)
        return _validate_session_identifier(pseudonym, "user_id"), True

    if requested_user_id is not None and requested_user_id.strip():
        return _validate_session_identifier(requested_user_id.strip(), "user_id"), False
    return "user", False


def _resolve_caller_user_id(
    request: Request,
    requested_user_id: str | None = None,
) -> str:
    """Resolve caller `user_id` from IAP/OIDC identity headers with clean local `'user'` fallback."""
    resolved_user_id, _ = _resolve_caller_scope(request, requested_user_id=requested_user_id)
    return resolved_user_id


def _extract_session_service_from_app(adk_app: FastAPI) -> Any | None:
    """Locate ADK `session_service` from `adk_app` route closures as a fallback seeding path."""
    for route in adk_app.router.routes:
        endpoint = getattr(route, "endpoint", None)
        closure = getattr(endpoint, "__closure__", None)
        if not closure:
            continue
        for cell in closure:
            try:
                target = cell.cell_contents
            except ValueError:
                continue
            session_svc = getattr(target, "session_service", None)
            if session_svc is not None:
                return session_svc
    return None


def _to_json_primitives(data: dict[str, Any]) -> dict[str, Any]:
    """Normalize tuples/NumPy scalars into plain JSON-serializable Python dicts and lists."""
    return json.loads(json.dumps(data, default=str))


def _build_showcase_seed_payload(
    settings: MeshGuardSettings | None = None,
) -> tuple[dict[str, Any], list[Event]]:
    """Construct deterministic 4-event `EV-BRKT-402` showcase session via real CAD & physics tools."""
    invocation_id = "inv-demo-ev-brkt-402-showcase"
    cfg = settings or get_settings()
    part_id = "EV-BRKT-402"
    target_revision = "Rev_B"
    showcase_load_n = 450.0
    showcase_temp_c = 110.0
    showcase_mass_g = 160.0
    showcase_repaired_name = "ev_brkt_402_showcase_repaired_mm.stl"
    repaired_stl_rel = f"outputs/{showcase_repaired_name}"

    cfg.resolved_outputs_dir.mkdir(parents=True, exist_ok=True)
    raw_in_assets = cfg.resolved_assets_dir / "bracket_rev_a.stl"
    repo_fallback_src = cfg.repo_root / "assets" / "bracket_rev_a.stl"
    temp_staged_src: Path | None = None

    if raw_in_assets.is_file():
        source_stl_arg = "assets/bracket_rev_a.stl"
    elif repo_fallback_src.is_file():
        temp_staged_src = cfg.resolved_outputs_dir / "_showcase_source_bracket_rev_a.stl"
        shutil.copy2(repo_fallback_src, temp_staged_src)
        source_stl_arg = f"outputs/{temp_staged_src.name}"
    else:
        raise FileNotFoundError(
            f"Showcase CAD fixture 'bracket_rev_a.stl' not found in '{cfg.resolved_assets_dir}' "
            f"or '{cfg.repo_root / 'assets'}'."
        )

    try:
        # 1. Real deterministic Tool 1: Pre-flight geometry & 1:1 mm unit-scale audit
        preflight_raw = inspect_stl_geometry(
            stl_path=source_stl_arg,
            part_id=part_id,
            expected_min_dimension_mm=15.0,
            render_orthographic_views=False,
        )
        preflight_response = _to_json_primitives(preflight_raw)
        if isinstance(preflight_response.get("partial_metrics"), dict):
            preflight_response["partial_metrics"]["requested_stl_path"] = "assets/bracket_rev_a.stl"

        # 2. Real deterministic Tool 2: Hole filling, winding unification & 25.4x mm scaling
        repair_raw = repair_and_scale_stl(
            source_stl_path=source_stl_arg,
            output_stl_filename=showcase_repaired_name,
            scale_factor=25.4,
            fix_normals_and_winding=True,
            fill_missing_face_holes=True,
            flange_reinforcement_factor=1.0,
        )
        repair_response = _to_json_primitives(repair_raw)
        if repair_response.get("status") != "repaired_and_normalized":
            raise RuntimeError(
                f"Showcase repair_and_scale_stl failed deterministically: {repair_response}"
            )
        repair_response["source_stl_path"] = "assets/bracket_rev_a.stl"
        repair_response["repaired_stl_path"] = repaired_stl_rel
        if repair_response.get("orthographic_png_path"):
            repair_response["orthographic_png_path"] = (
                f"outputs/{Path(str(repair_response['orthographic_png_path'])).name}"
            )

        # 3. Real deterministic Tool 3: 5-material thermo-mechanical cantilever physics triage
        physics_raw = evaluate_material_and_safety_factor(
            stl_path=repaired_stl_rel,
            applied_load_n=showcase_load_n,
            operating_temp_c=showcase_temp_c,
            max_mass_budget_g=showcase_mass_g,
            minimum_safety_factor=2.0,
        )
        physics_response = _to_json_primitives(physics_raw)
        if physics_response.get("status") != "physics_evaluated":
            raise RuntimeError(
                f"Showcase evaluate_material_and_safety_factor failed deterministically: {physics_response}"
            )

        raw_candidates = list(physics_response.get("candidates") or [])
        enriched_candidates = [
            {
                **cand,
                "qualified": bool(cand.get("overall_qualified")),
            }
            for cand in raw_candidates
            if isinstance(cand, dict)
        ]
        peak_stress_mpa = (
            float(enriched_candidates[0]["peak_bending_stress_mpa"])
            if enriched_candidates and enriched_candidates[0].get("peak_bending_stress_mpa") is not None
            else 0.0
        )
        physics_response["part_id"] = part_id
        physics_response["stl_path"] = repaired_stl_rel
        physics_response["peak_bending_stress_mpa"] = peak_stress_mpa
        physics_response["candidates"] = enriched_candidates
        physics_response["candidate_evaluations"] = [dict(c) for c in enriched_candidates]

        recommended_mat_id = str(physics_response.get("recommended_material_id") or "")
        winning_candidate = next(
            (
                c
                for c in enriched_candidates
                if c.get("material_id") == recommended_mat_id and c.get("overall_qualified")
            ),
            None,
        )
        if winning_candidate is None:
            raise RuntimeError(
                f"Showcase physics triage yielded no qualified material candidate: {physics_response}"
            )

        verified_sf = float(winning_candidate["computed_safety_factor"])
        verified_mass_g = float(winning_candidate["computed_mass_g"])

        # 4. Real deterministic Tool 4: SHA-256 signed ECN Rev_B export
        ecn_raw = export_approved_ecn_revision(
            part_id=part_id,
            validated_stl_path=repaired_stl_rel,
            target_revision=target_revision,
            selected_material_id=recommended_mat_id,  # type: ignore[arg-type]
            verified_safety_factor=verified_sf,
            verified_mass_g=verified_mass_g,
            engineer_signoff_note=(
                "Approved deterministic showcase Rev_B release after 25.4x 1:1 mm normalization, "
                "manifold hole healing, and 5-material cantilever physics qualification."
            ),
        )
        ecn_response = _to_json_primitives(ecn_raw)
        if ecn_response.get("status") != "ecn_released":
            raise RuntimeError(
                f"Showcase export_approved_ecn_revision failed deterministically: {ecn_response}"
            )
        ecn_response["exported_stl_path"] = (
            f"outputs/{Path(str(ecn_response['exported_stl_path'])).name}"
        )
        ecn_response["exported_ecn_json_path"] = (
            f"outputs/{Path(str(ecn_response['exported_ecn_json_path'])).name}"
        )
        ecn_response["rev_b_stl_sha256"] = str(ecn_response["sha256_stl_digest"])
    finally:
        if temp_staged_src is not None and temp_staged_src.is_file():
            try:
                temp_staged_src.unlink()
            except OSError:
                pass

    raw_ext = (
        preflight_response.get("partial_metrics", {})
        .get("bounding_box", {})
        .get("extents_xyz", [0.0, 0.0, 0.0])
    )
    after_ext = repair_response.get("after_extents_mm") or [0.0, 0.0, 0.0]
    repaired_vol = float(repair_response.get("repaired_volume_mm3") or 0.0)
    sha_prefix = str(ecn_response.get("sha256_stl_digest") or "")[:18]
    pa66_cand = next(
        (c for c in enriched_candidates if c.get("material_id") == "PA66-GF30"),
        None,
    )
    pa66_clause = (
        f", whereas **PA66-GF30** (`SF = {float(pa66_cand['computed_safety_factor']):.3f}`) "
        "fails the `2.0` structural gate."
        if pa66_cand is not None
        else "."
    )

    seed_state: dict[str, Any] = {
        "part_id": part_id,
        "latest_geometry_report": preflight_response,
        "latest_repair_report": repair_response,
        "latest_physics_evaluation": physics_response,
        "latest_ecn_release": ecn_response,
    }

    seed_events: list[Event] = [
        Event(
            invocation_id=invocation_id,
            author="user",
            content=types.Content(
                role="user",
                parts=[
                    types.Part.from_text(
                        text=(
                            "Run 1:1 mm pre-flight geometry inspection, heal defects, evaluate all 5 "
                            f"automotive materials at {showcase_load_n:g} N / {showcase_temp_c:g} C / "
                            f"<={showcase_mass_g:g} g, and release {target_revision} ECN on "
                            f"'assets/bracket_rev_a.stl' (part_id='{part_id}')."
                        )
                    )
                ],
            ),
        ),
        Event(
            invocation_id=invocation_id,
            author="geometry_vision_inspector",
            content=types.Content(
                role="model",
                parts=[
                    types.Part(
                        function_call=types.FunctionCall(
                            id="call_inspect_ev_brkt_402",
                            name="inspect_stl_geometry",
                            args={
                                "stl_path": "assets/bracket_rev_a.stl",
                                "part_id": part_id,
                            },
                        )
                    ),
                    types.Part(
                        function_response=types.FunctionResponse(
                            id="call_inspect_ev_brkt_402",
                            name="inspect_stl_geometry",
                            response=preflight_response,
                        )
                    ),
                    types.Part(
                        function_call=types.FunctionCall(
                            id="call_repair_ev_brkt_402",
                            name="repair_and_scale_stl",
                            args={
                                "source_stl_path": "assets/bracket_rev_a.stl",
                                "output_stl_filename": showcase_repaired_name,
                                "scale_factor": 25.4,
                            },
                        )
                    ),
                    types.Part(
                        function_response=types.FunctionResponse(
                            id="call_repair_ev_brkt_402",
                            name="repair_and_scale_stl",
                            response=repair_response,
                        )
                    ),
                    types.Part.from_text(
                        text=(
                            f"Pre-flight flagged `{preflight_response.get('error_code', 'UNIT_SCALE_INCH_ANOMALY')}` "
                            f"(`{raw_ext[0]:.2f} × {raw_ext[1]:.2f} × {raw_ext[2]:.2f}` raw in) "
                            "and open manifold boundary edges. Normalized by `25.4×` and healed topology "
                            f"to a watertight `{after_ext[0]:.2f} × {after_ext[1]:.2f} × {after_ext[2]:.2f} mm` "
                            f"(`{repaired_vol:,.1f} mm³`) 1:1 mm solid."
                        )
                    ),
                ],
            ),
        ),
        Event(
            invocation_id=invocation_id,
            author="materials_physics_strategist",
            content=types.Content(
                role="model",
                parts=[
                    types.Part(
                        function_call=types.FunctionCall(
                            id="call_physics_ev_brkt_402",
                            name="evaluate_material_and_safety_factor",
                            args={
                                "stl_path": repaired_stl_rel,
                                "applied_load_n": showcase_load_n,
                                "operating_temp_c": showcase_temp_c,
                                "max_mass_budget_g": showcase_mass_g,
                            },
                        )
                    ),
                    types.Part(
                        function_response=types.FunctionResponse(
                            id="call_physics_ev_brkt_402",
                            name="evaluate_material_and_safety_factor",
                            response=physics_response,
                        )
                    ),
                    types.Part.from_text(
                        text=(
                            f"Under `{showcase_load_n:g} N` cantilever load at `{showcase_temp_c:g} °C` "
                            f"(peak bending stress `{peak_stress_mpa:.2f} MPa`), "
                            f"**{recommended_mat_id}** is optimal with `SF = {verified_sf:.3f}` and "
                            f"`{verified_mass_g:.2f} g` mass (within the `{showcase_mass_g:g} g` ceiling)"
                            f"{pa66_clause}"
                        )
                    ),
                ],
            ),
        ),
        Event(
            invocation_id=invocation_id,
            author="governed_revision_publisher",
            content=types.Content(
                role="model",
                parts=[
                    types.Part(
                        function_call=types.FunctionCall(
                            id="call_ecn_ev_brkt_402",
                            name="export_approved_ecn_revision",
                            args={
                                "part_id": part_id,
                                "validated_stl_path": repaired_stl_rel,
                                "target_revision": target_revision,
                                "selected_material_id": recommended_mat_id,
                                "verified_safety_factor": verified_sf,
                                "verified_mass_g": verified_mass_g,
                            },
                        )
                    ),
                    types.Part(
                        function_response=types.FunctionResponse(
                            id="call_ecn_ev_brkt_402",
                            name="export_approved_ecn_revision",
                            response=ecn_response,
                        )
                    ),
                    types.Part.from_text(
                        text=(
                            f"Released governed Engineering Change Notice **{ecn_response['ecn_id']}** for "
                            f"`{part_id}` in **{recommended_mat_id}** (`SF = {verified_sf:.3f}`, "
                            f"`{verified_mass_g:.2f} g`, SHA-256 `{sha_prefix}…`)."
                        )
                    ),
                ],
            ),
        ),
    ]
    return seed_state, seed_events


def _is_valid_deterministic_showcase(session_state: Any, events: Any) -> bool:
    """Return True only when the showcase session has >=4 events and genuine deterministic physics state."""
    if not isinstance(events, list) or len(events) < 4:
        return False
    if not isinstance(session_state, dict):
        return False
    repair_state = session_state.get("latest_repair_report")
    ecn_state = session_state.get("latest_ecn_release")
    if not isinstance(repair_state, dict) or not isinstance(ecn_state, dict):
        return False
    if repair_state.get("status") != "repaired_and_normalized":
        return False
    sha_val = str(ecn_state.get("sha256_stl_digest") or "")
    if not sha_val or sha_val == _LEGACY_FAKE_TEST_SHA256:
        return False
    return True


async def _fetch_adk_sessions_for_users(
    client: httpx.AsyncClient,
    user_ids: tuple[str, ...] = STUDIO_SESSION_USER_IDS,
) -> list[tuple[str, dict[str, Any]]]:
    """Fetch full ADK session objects (including `events` and `state`) across target user IDs."""
    hydrated: list[tuple[str, dict[str, Any]]] = []
    for uid in user_ids:
        list_resp = await client.get(f"/apps/meshguard/users/{uid}/sessions")
        if list_resp.status_code != 200:
            continue
        raw_list = list_resp.json()
        if not isinstance(raw_list, list):
            continue
        for item in raw_list:
            if not isinstance(item, dict):
                continue
            sid = str(item.get("id") or "").strip()
            if not sid:
                continue
            # SQLite/Database session services omit `events` in `list_sessions`; hydrate via `get_session`.
            if item.get("events"):
                hydrated.append((uid, item))
                continue
            detail_resp = await client.get(f"/apps/meshguard/users/{uid}/sessions/{sid}")
            if detail_resp.status_code == 200 and isinstance(detail_resp.json(), dict):
                hydrated.append((uid, detail_resp.json()))
            else:
                hydrated.append((uid, item))
    return hydrated


async def _ensure_seed_showcase_execution(
    adk_app: FastAPI,
    settings: MeshGuardSettings,
) -> bool:
    """Ensure the deterministic 4-agent `demo-ev-brkt-402-showcase` session exists with genuine physics."""
    if getattr(adk_app.state, "showcase_seed_checked", False):
        return False

    seed_lock: asyncio.Lock | None = getattr(adk_app.state, "showcase_seed_lock", None)
    if seed_lock is None:
        seed_lock = asyncio.Lock()
        adk_app.state.showcase_seed_lock = seed_lock

    async with seed_lock:
        if getattr(adk_app.state, "showcase_seed_checked", False):
            return False

        seeded_ok = False
        session_svc = _extract_session_service_from_app(adk_app)
        if session_svc is not None:
            existing_showcase = await session_svc.get_session(
                app_name="meshguard",
                user_id="user",
                session_id=SHOWCASE_SESSION_ID,
            )
            if existing_showcase is not None and _is_valid_deterministic_showcase(
                getattr(existing_showcase, "state", None),
                getattr(existing_showcase, "events", None),
            ):
                adk_app.state.showcase_seed_checked = True
                return False

            if existing_showcase is not None:
                await session_svc.delete_session(
                    app_name="meshguard",
                    user_id="user",
                    session_id=SHOWCASE_SESSION_ID,
                )

            seed_state, seed_events = await asyncio.to_thread(
                _build_showcase_seed_payload, settings
            )
            session_obj = await session_svc.create_session(
                app_name="meshguard",
                user_id="user",
                session_id=SHOWCASE_SESSION_ID,
                state=seed_state,
            )
            for ev in seed_events:
                await session_svc.append_event(session=session_obj, event=ev)
            adk_app.state.showcase_seed_checked = True
            seeded_ok = True
        else:
            transport = httpx.ASGITransport(app=adk_app)
            async with httpx.AsyncClient(
                transport=transport,
                base_url="http://meshguard.internal",
                headers={"X-MeshGuard-Internal-Seed": "1"},
            ) as client:
                check_resp = await client.get(
                    f"/apps/meshguard/users/user/sessions/{SHOWCASE_SESSION_ID}"
                )
                if check_resp.status_code == 200:
                    existing_json = check_resp.json()
                    if _is_valid_deterministic_showcase(
                        existing_json.get("state"), existing_json.get("events")
                    ):
                        adk_app.state.showcase_seed_checked = True
                        return False
                    await client.delete(
                        f"/apps/meshguard/users/user/sessions/{SHOWCASE_SESSION_ID}"
                    )

                seed_state, seed_events = await asyncio.to_thread(
                    _build_showcase_seed_payload, settings
                )
                post_resp = await client.post(
                    f"/apps/meshguard/users/user/sessions/{SHOWCASE_SESSION_ID}",
                    json={"state": seed_state},
                )
                if post_resp.status_code == 200:
                    adk_app.state.showcase_seed_checked = True
                    seeded_ok = len(seed_events) >= 4

        if seeded_ok:
            log_structured_event(
                event_type="studio_showcase_session_seeded",
                message=f"Seeded deterministic ADK showcase trace '{SHOWCASE_SESSION_ID}' for Studio & /dev-ui/.",
                agent_name="studio_server",
                payload={
                    "session_id": SHOWCASE_SESSION_ID,
                    "user_id": "user",
                    "event_count": 4,
                    "session_backend": _resolve_adk_session_uri(settings).split(":", 1)[0],
                },
            )
        return seeded_ok


def _summarize_adk_session(
    session_data: dict[str, Any],
    fallback_user_id: str = "user",
) -> dict[str, Any]:
    """Extract Studio execution metadata, reached workflow stage, and KPIs from an ADK session."""
    session_id = str(session_data.get("id") or "").strip()
    user_id = str(
        session_data.get("userId") or session_data.get("user_id") or fallback_user_id
    ).strip()
    updated_at = float(
        session_data.get("lastUpdateTime") or session_data.get("last_update_time") or 0.0
    )
    events = session_data.get("events") if isinstance(session_data.get("events"), list) else []
    state = session_data.get("state") if isinstance(session_data.get("state"), dict) else {}

    tools_invoked: list[str] = []
    agents_involved: list[str] = []
    extracted_part_id: str | None = None
    asset_stl_name: str | None = None
    any_stl_name: str | None = None

    has_preflight = bool(state.get("latest_geometry_report"))
    has_healed = bool(state.get("latest_repair_report"))
    has_physics = bool(state.get("latest_physics_evaluation"))
    has_awaiting_hitl = False
    has_ecn_released = (
        isinstance(state.get("latest_ecn_release"), dict)
        and state["latest_ecn_release"].get("status") == "ecn_released"
    )

    recommended_material_id: str | None = None
    verified_safety_factor: float | None = None
    ecn_id: str | None = None

    def _record_stl_candidate(raw_val: Any) -> None:
        nonlocal asset_stl_name, any_stl_name
        if not isinstance(raw_val, str) or not raw_val.strip():
            return
        cleaned_val = raw_val.strip().strip("'\"")
        if not cleaned_val.lower().endswith(".stl"):
            return
        bname = Path(cleaned_val).name
        if not bname:
            return
        if any_stl_name is None:
            any_stl_name = bname
        if asset_stl_name is None and (
            cleaned_val.startswith("assets/")
            or (
                not cleaned_val.startswith("outputs/")
                and not bname.endswith("_repaired_mm.stl")
                and not bname.endswith("_Rev_B.stl")
            )
        ):
            asset_stl_name = bname

    for ev in events:
        if not isinstance(ev, dict):
            continue
        author = str(ev.get("author") or "").strip()
        if author and author != "user" and author not in agents_involved:
            agents_involved.append(author)

        content = ev.get("content") if isinstance(ev.get("content"), dict) else {}
        parts = content.get("parts") if isinstance(content.get("parts"), list) else []
        for part in parts:
            if not isinstance(part, dict):
                continue

            fc = part.get("functionCall") or part.get("function_call")
            if isinstance(fc, dict):
                fc_name = str(fc.get("name") or "").strip()
                fc_args = fc.get("args") if isinstance(fc.get("args"), dict) else {}
                if fc_name and fc_name != "transfer_to_agent" and fc_name not in tools_invoked:
                    tools_invoked.append(fc_name)

                if fc_name == "inspect_stl_geometry":
                    has_preflight = True
                elif fc_name == "repair_and_scale_stl":
                    has_healed = True
                elif fc_name in {"evaluate_material_and_safety_factor", "evaluate_material_safety"}:
                    has_physics = True
                elif fc_name in {"adk_request_confirmation", "export_approved_ecn_revision"}:
                    has_awaiting_hitl = True

                nested_fc = (
                    fc_args.get("originalFunctionCall")
                    if isinstance(fc_args.get("originalFunctionCall"), dict)
                    else {}
                )
                nested_args = (
                    nested_fc.get("args") if isinstance(nested_fc.get("args"), dict) else {}
                )
                for candidate_args in (fc_args, nested_args):
                    if not extracted_part_id and isinstance(candidate_args.get("part_id"), str):
                        pid_val = candidate_args["part_id"].strip()
                        if pid_val:
                            extracted_part_id = pid_val
                    for path_key in ("stl_path", "source_stl_path", "filename", "input_stl_path"):
                        _record_stl_candidate(candidate_args.get(path_key))

            fr = part.get("functionResponse") or part.get("function_response")
            if isinstance(fr, dict):
                fr_name = str(fr.get("name") or "").strip()
                fr_resp = fr.get("response") if isinstance(fr.get("response"), dict) else {}
                if fr_name and fr_name != "transfer_to_agent" and fr_name not in tools_invoked:
                    tools_invoked.append(fr_name)

                if not extracted_part_id and isinstance(fr_resp.get("part_id"), str):
                    pid_val = fr_resp["part_id"].strip()
                    if pid_val:
                        extracted_part_id = pid_val

                if fr_name == "inspect_stl_geometry":
                    has_preflight = True
                elif fr_name == "repair_and_scale_stl":
                    if (
                        fr_resp.get("status") in {"repaired", "repaired_and_normalized"}
                        or fr_resp.get("repaired_stl_path")
                    ):
                        has_healed = True
                elif fr_name in {"evaluate_material_and_safety_factor", "evaluate_material_safety"}:
                    has_physics = True
                    rec_mat = fr_resp.get("recommended_material_id")
                    if isinstance(rec_mat, str) and rec_mat.strip():
                        recommended_material_id = rec_mat.strip()
                    evals = fr_resp.get("candidates") or fr_resp.get("candidate_evaluations")
                    if not isinstance(evals, list):
                        pm = fr_resp.get("partial_metrics")
                        evals = (
                            (pm.get("candidates") or pm.get("candidate_evaluations"))
                            if isinstance(pm, dict)
                            else None
                        )
                    if isinstance(evals, list):
                        if not recommended_material_id:
                            first_q = next(
                                (
                                    c
                                    for c in evals
                                    if isinstance(c, dict)
                                    and (c.get("overall_qualified") or c.get("qualified"))
                                    and c.get("material_id")
                                ),
                                None,
                            )
                            if first_q:
                                recommended_material_id = str(first_q["material_id"])
                        target_eval = next(
                            (
                                c
                                for c in evals
                                if isinstance(c, dict)
                                and c.get("material_id") == recommended_material_id
                                and c.get("computed_safety_factor") is not None
                            ),
                            None,
                        )
                        if target_eval is not None:
                            verified_safety_factor = float(target_eval["computed_safety_factor"])
                elif fr_name == "export_approved_ecn_revision":
                    if fr_resp.get("status") == "ecn_released" or fr_resp.get("ecn_id"):
                        has_ecn_released = True
                    if isinstance(fr_resp.get("ecn_id"), str) and fr_resp["ecn_id"].strip():
                        ecn_id = fr_resp["ecn_id"].strip()
                    if (
                        isinstance(fr_resp.get("selected_material_id"), str)
                        and fr_resp["selected_material_id"].strip()
                    ):
                        recommended_material_id = fr_resp["selected_material_id"].strip()
                    if fr_resp.get("verified_safety_factor") is not None:
                        verified_safety_factor = float(fr_resp["verified_safety_factor"])

            text_val = part.get("text")
            if isinstance(text_val, str) and text_val:
                if not extracted_part_id:
                    pid_match = PART_ID_PROMPT_RE.search(text_val)
                    if pid_match:
                        extracted_part_id = pid_match.group(1)
                for stl_match in STL_FILENAME_RE.findall(text_val):
                    _record_stl_candidate(stl_match)

    # Hydrate any missing metadata from persisted ADK session `state`
    if not extracted_part_id:
        for state_obj in (
            state,
            state.get("latest_ecn_release"),
            state.get("latest_physics_evaluation"),
            state.get("latest_geometry_report"),
        ):
            if isinstance(state_obj, dict) and isinstance(state_obj.get("part_id"), str):
                cand_pid = state_obj["part_id"].strip()
                if cand_pid:
                    extracted_part_id = cand_pid
                    break

    state_phys = state.get("latest_physics_evaluation")
    if isinstance(state_phys, dict):
        if not recommended_material_id and isinstance(state_phys.get("recommended_material_id"), str):
            recommended_material_id = state_phys["recommended_material_id"].strip() or None
        phys_list = state_phys.get("candidates") or state_phys.get("candidate_evaluations")
        if verified_safety_factor is None and isinstance(phys_list, list):
            matched_cand = next(
                (
                    c
                    for c in phys_list
                    if isinstance(c, dict)
                    and c.get("material_id") == recommended_material_id
                    and c.get("computed_safety_factor") is not None
                ),
                None,
            )
            if matched_cand is not None:
                verified_safety_factor = float(matched_cand["computed_safety_factor"])

    state_ecn = state.get("latest_ecn_release")
    if isinstance(state_ecn, dict):
        if not ecn_id and isinstance(state_ecn.get("ecn_id"), str):
            ecn_id = state_ecn["ecn_id"].strip() or None
        if not recommended_material_id and isinstance(state_ecn.get("selected_material_id"), str):
            recommended_material_id = state_ecn["selected_material_id"].strip() or None
        if verified_safety_factor is None and state_ecn.get("verified_safety_factor") is not None:
            verified_safety_factor = float(state_ecn["verified_safety_factor"])

    if has_ecn_released:
        stage_reached = "ecn_released"
    elif has_awaiting_hitl:
        stage_reached = "awaiting_hitl"
    elif has_physics:
        stage_reached = "physics_evaluated"
    elif has_healed:
        stage_reached = "healed"
    elif has_preflight:
        stage_reached = "preflight"
    else:
        stage_reached = "chat"

    is_showcase = session_id == SHOWCASE_SESSION_ID
    return {
        "session_id": session_id,
        "user_id": user_id,
        "is_demo_showcase": is_showcase,
        "updated_at": updated_at,
        "part_id": extracted_part_id or ("EV-BRKT-402" if is_showcase else "CAD-PART"),
        "stl_filename": asset_stl_name or any_stl_name or ("bracket_rev_a.stl" if is_showcase else ""),
        "stage_reached": stage_reached,
        "stage_label": STAGE_LABELS[stage_reached],
        "event_count": len(events),
        "tools_invoked": tools_invoked,
        "agents_involved": agents_involved,
        "recommended_material_id": recommended_material_id,
        "verified_safety_factor": verified_safety_factor,
        "ecn_id": ecn_id,
        "dev_ui_url": f"/dev-ui/?app=meshguard&userId={user_id}&session={session_id}",
    }


def _load_signed_ecn_records(
    curr: MeshGuardSettings,
    executions: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Aggregate cryptographically signed ECN manifests from `outputs/` and link matching ADK sessions."""
    _sync_persisted_uploads(curr)
    outputs_dir = curr.resolved_outputs_dir.resolve()
    outputs_dir.mkdir(parents=True, exist_ok=True)

    sess_by_ecn: dict[str, dict[str, Any]] = {}
    sess_by_part: dict[str, dict[str, Any]] = {}
    for ex in executions:
        if ex.get("stage_reached") != "ecn_released" and not ex.get("ecn_id"):
            continue
        ex_ecn = str(ex.get("ecn_id") or "").strip()
        ex_part = str(ex.get("part_id") or "").strip()
        if ex_ecn and ex_ecn not in sess_by_ecn:
            sess_by_ecn[ex_ecn] = ex
        if ex_part and ex_part not in sess_by_part:
            sess_by_part[ex_part] = ex

    records: list[dict[str, Any]] = []
    seen_ecn_ids: set[str] = set()

    for ecn_file in sorted(
        outputs_dir.glob("ECN-*.json"), key=lambda p: p.stat().st_mtime, reverse=True
    ):
        if not ecn_file.is_file():
            continue
        try:
            raw = json.loads(ecn_file.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                continue
        except Exception:
            continue

        ecn_id = str(raw.get("ecn_id") or ecn_file.stem).strip()
        part_id = str(raw.get("part_id") or "CAD-PART").strip()
        target_rev = str(raw.get("target_revision") or "Rev_B").strip()
        released_iso = str(raw.get("released_at_utc") or "").strip()
        released_ts = ecn_file.stat().st_mtime
        if released_iso:
            try:
                released_ts = datetime.fromisoformat(released_iso.replace("Z", "+00:00")).timestamp()
            except Exception:
                pass

        stl_raw = str(raw.get("exported_stl_path") or f"{part_id}_{target_rev}.stl")
        stl_name = Path(stl_raw).name
        stl_exists = (outputs_dir / stl_name).is_file()

        geo_ver = (
            raw.get("geometry_verification")
            if isinstance(raw.get("geometry_verification"), dict)
            else {}
        )
        linked = sess_by_ecn.get(ecn_id) or sess_by_part.get(part_id)

        seen_ecn_ids.add(ecn_id)
        records.append(
            {
                "ecn_id": ecn_id,
                "status": str(raw.get("status") or "ecn_released"),
                "part_id": part_id,
                "target_revision": target_rev,
                "selected_material_id": str(raw.get("selected_material_id") or ""),
                "verified_safety_factor": (
                    float(raw["verified_safety_factor"])
                    if raw.get("verified_safety_factor") is not None
                    else None
                ),
                "verified_mass_g": (
                    float(raw["verified_mass_g"])
                    if raw.get("verified_mass_g") is not None
                    else None
                ),
                "sha256_stl_digest": str(raw.get("sha256_stl_digest") or ""),
                "engineer_signoff_note": redact_pii(str(raw.get("engineer_signoff_note") or "")),
                "released_at_utc": released_iso,
                "released_timestamp": released_ts,
                "extents_mm": geo_ver.get("extents_mm") or [],
                "volume_mm3": geo_ver.get("volume_mm3"),
                "is_watertight": bool(geo_ver.get("is_watertight", True)),
                "ecn_json_filename": ecn_file.name,
                "ecn_json_url": f"/api/outputs/{ecn_file.name}",
                "rev_b_stl_filename": stl_name if stl_exists else None,
                "rev_b_stl_url": f"/api/outputs/{stl_name}" if stl_exists else None,
                "session_id": linked.get("session_id") if linked else None,
                "user_id": linked.get("user_id") if linked else None,
                "dev_ui_url": linked.get("dev_ui_url") if linked else None,
                "is_demo_showcase": bool(linked.get("is_demo_showcase")) if linked else False,
            }
        )

    for ex in executions:
        if ex.get("stage_reached") != "ecn_released":
            continue
        ex_ecn = str(ex.get("ecn_id") or f"ECN-{ex.get('part_id', 'PART')}-Rev_B").strip()
        if ex_ecn in seen_ecn_ids:
            continue
        seen_ecn_ids.add(ex_ecn)
        records.append(
            {
                "ecn_id": ex_ecn,
                "status": "ecn_released",
                "part_id": str(ex.get("part_id") or "CAD-PART"),
                "target_revision": "Rev_B",
                "selected_material_id": str(ex.get("recommended_material_id") or ""),
                "verified_safety_factor": ex.get("verified_safety_factor"),
                "verified_mass_g": None,
                "sha256_stl_digest": "",
                "engineer_signoff_note": "Recorded in ADK session trace.",
                "released_at_utc": "",
                "released_timestamp": float(ex.get("updated_at") or 0.0),
                "extents_mm": [],
                "volume_mm3": None,
                "is_watertight": True,
                "ecn_json_filename": None,
                "ecn_json_url": None,
                "rev_b_stl_filename": None,
                "rev_b_stl_url": None,
                "session_id": ex.get("session_id"),
                "user_id": ex.get("user_id"),
                "dev_ui_url": ex.get("dev_ui_url"),
                "is_demo_showcase": bool(ex.get("is_demo_showcase")),
            }
        )

    records.sort(key=lambda r: float(r.get("released_timestamp") or 0.0), reverse=True)
    return records


@router.get("/api/studio/executions")
@router.get("/api/studio/executions/", include_in_schema=False)
async def list_studio_executions(request: Request, response: Response) -> dict[str, Any]:
    """List persisted ADK execution histories and signed ECN manifests scoped to caller identity."""
    curr = get_settings()
    adk_app: FastAPI = request.app
    response.headers["Cache-Control"] = "no-store, max-age=0"
    await _ensure_seed_showcase_execution(adk_app, curr)

    caller_uid, is_authenticated = _resolve_caller_scope(request)
    target_users: tuple[str, ...] = (caller_uid,) if is_authenticated else STUDIO_SESSION_USER_IDS

    transport = httpx.ASGITransport(app=adk_app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://meshguard.internal"
    ) as client:
        hydrated_sessions = await _fetch_adk_sessions_for_users(client, target_users)

    items: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str]] = set()
    for uid, sess in hydrated_sessions:
        summary = _summarize_adk_session(sess, fallback_user_id=uid)
        dedup_key = (summary["user_id"], summary["session_id"])
        if summary["event_count"] > 0 and summary["session_id"] and dedup_key not in seen_keys:
            seen_keys.add(dedup_key)
            items.append(summary)

    items.sort(key=lambda entry: float(entry["updated_at"]), reverse=True)
    signoffs = await asyncio.to_thread(_load_signed_ecn_records, curr, items)
    return {
        "app_name": "meshguard",
        "count": len(items),
        "signoff_count": len(signoffs),
        "latest_executed_session_id": items[0]["session_id"] if items else None,
        "executions": items,
        "signoffs": signoffs,
    }


@router.get("/api/studio/signoffs")
async def list_studio_signoffs(request: Request, response: Response) -> dict[str, Any]:
    """Return cryptographically signed ECN release manifests linked to ADK execution traces."""
    curr = get_settings()
    adk_app: FastAPI = request.app
    response.headers["Cache-Control"] = "no-store, max-age=0"
    await _ensure_seed_showcase_execution(adk_app, curr)

    caller_uid, is_authenticated = _resolve_caller_scope(request)
    target_users: tuple[str, ...] = (caller_uid,) if is_authenticated else STUDIO_SESSION_USER_IDS

    transport = httpx.ASGITransport(app=adk_app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://meshguard.internal"
    ) as client:
        hydrated_sessions = await _fetch_adk_sessions_for_users(client, target_users)

    items: list[dict[str, Any]] = []
    for uid, sess in hydrated_sessions:
        summary = _summarize_adk_session(sess, fallback_user_id=uid)
        if summary["event_count"] > 0 and summary["session_id"]:
            items.append(summary)

    signoffs = await asyncio.to_thread(_load_signed_ecn_records, curr, items)
    return {
        "app_name": "meshguard",
        "count": len(signoffs),
        "signoffs": signoffs,
    }


@router.get("/api/studio/executions/{session_id:path}")
async def get_studio_execution_detail(
    session_id: str,
    request: Request,
    user_id: str | None = None,
) -> dict[str, Any]:
    """Fetch full ADK session trace and Studio KPI summary for `session_id`."""
    adk_app: FastAPI = request.app
    clean_session_id = _validate_session_identifier(session_id, "session_id")
    caller_uid, is_authenticated = _resolve_caller_scope(request, requested_user_id=user_id)

    if clean_session_id == SHOWCASE_SESSION_ID:
        await _ensure_seed_showcase_execution(adk_app, get_settings())

    candidate_users: list[str] = []
    if is_authenticated:
        raw_candidates: tuple[str, ...] = (
            (caller_uid, "user") if clean_session_id == SHOWCASE_SESSION_ID else (caller_uid,)
        )
    else:
        raw_candidates = (caller_uid, "dre_studio_engineer", "user")

    for candidate in raw_candidates:
        if candidate and candidate not in candidate_users:
            candidate_users.append(candidate)

    transport = httpx.ASGITransport(app=adk_app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://meshguard.internal"
    ) as client:
        for uid in candidate_users:
            resp = await client.get(f"/apps/meshguard/users/{uid}/sessions/{clean_session_id}")
            if resp.status_code == 200:
                session_json = resp.json()
                summary = _summarize_adk_session(session_json, fallback_user_id=uid)
                return {
                    "summary": summary,
                    "session": session_json,
                }

    raise HTTPException(
        status_code=404,
        detail=f"Executed ADK session '{clean_session_id}' was not found.",
    )
