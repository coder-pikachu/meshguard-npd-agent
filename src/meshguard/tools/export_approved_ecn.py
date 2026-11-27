"""ADK Tool 4: Governed Engineering Change Notice (ECN) Release & Cryptographic Packaging.

Enforces final pre-release invariants (watertight 1:1 mm STL, safety factor >= 2.0,
catalog-verified material ID, and active Cloud DLP / regex PII redaction on human
sign-off notes) before writing the released STL and SHA-256 signed ECN JSON manifest.
"""

from __future__ import annotations

import asyncio
import functools
import hashlib
import json
import logging
import re
import shutil
from datetime import UTC, datetime
from typing import Annotated, Any

from google.adk.tools.tool_context import ToolContext
from pydantic import Field, ValidationError

from meshguard.config.settings import get_settings
from meshguard.observability.logging import log_structured_event
from meshguard.observability.tracing import get_tracer
from meshguard.schemas.domain import (
    ExportApprovedEcnInput,
    ExportApprovedEcnOutput,
    MaterialIdLiteral,
    PathConfinementError,
)
from meshguard.schemas.errors import GuidedErrorResponse
from meshguard.schemas.state_keys import (
    LATEST_ECN_RELEASE,
    LATEST_PHYSICS_EVALUATION,
)
from meshguard.security.pii_redactor import get_pii_redactor
from meshguard.tools.inspect_stl_geometry import (
    analyze_mesh_topology,
    build_path_traversal_error,
    detect_unit_scale_anomaly,
    load_raw_welded_stl,
    resolve_governed_stl_path,
    sanitize_tool_result_for_llm,
)


def _load_valid_material_ids() -> set[str]:
    settings = get_settings()
    with settings.resolved_materials_db_path.open("r", encoding="utf-8") as handle:
        data = json.load(handle)
    return {str(item["material_id"]).upper() for item in data.get("materials", [])}


def _safe_float(value: Any, fallback: float) -> float:
    """Safely coerce numeric telemetry from session state with deterministic fallback."""
    try:
        return float(value)
    except (ValueError, TypeError):
        return fallback


def _next_revision_tag(current_revision: str) -> str:
    """Compute the next PLM revision tag matching `^Rev_[A-Z0-9]+$`."""
    suffix = current_revision.removeprefix("Rev_")
    if not suffix:
        return "Rev_C"
    digit_match = re.match(r"^([A-Z]*)(\d+)$", suffix)
    if digit_match:
        prefix, num_str = digit_match.groups()
        return f"Rev_{prefix}{int(num_str) + 1}"
    if suffix.isalpha() and suffix.isupper():
        chars = list(suffix)
        idx = len(chars) - 1
        while idx >= 0:
            if chars[idx] < "Z":
                chars[idx] = chr(ord(chars[idx]) + 1)
                return f"Rev_{''.join(chars)}"
            chars[idx] = "A"
            idx -= 1
        return f"Rev_A{''.join(chars)}"
    return f"Rev_{suffix}2"


def export_approved_ecn_revision(
    part_id: Annotated[
        str,
        Field(
            min_length=2,
            max_length=64,
            pattern=r"^[A-Za-z0-9_\-]+$",
            description="Canonical automotive part ID (e.g., 'EV-BRKT-402').",
        ),
    ],
    validated_stl_path: Annotated[
        str,
        Field(
            min_length=5,
            max_length=512,
            description="Path to the watertight, 1:1 mm validated STL file.",
        ),
    ],
    selected_material_id: Annotated[
        MaterialIdLiteral,
        Field(
            description=(
                "Approved material identifier from `materials_knowledge_fabric.json` "
                "(valid catalog IDs: '6061-T6', 'PA66-GF30', 'DP600', 'ADC12', 'ABS-PC')."
            ),
        ),
    ],
    verified_safety_factor: Annotated[
        float,
        Field(
            ge=1.1,
            le=10_000.0,
            description=(
                "Deterministic safety factor computed by `evaluate_material_and_safety_factor` "
                "(>= 2.0 required for automotive ECN release)."
            ),
        ),
    ],
    verified_mass_g: Annotated[
        float,
        Field(
            gt=0.05,
            le=100_000.0,
            description=(
                "Deterministic component mass in grams computed from mesh volume and "
                "material density."
            ),
        ),
    ],
    engineer_signoff_note: Annotated[
        str,
        Field(
            min_length=5,
            max_length=1000,
            description=(
                "Human reviewer approval rationale or DFM release note "
                "(PII-scrubbed prior to storage)."
            ),
        ),
    ],
    target_revision: Annotated[
        str,
        Field(
            pattern=r"^Rev_[A-Z0-9]+$",
            description="Target engineering revision tag (e.g., 'Rev_B').",
        ),
    ] = "Rev_B",
    overwrite: Annotated[
        bool,
        Field(
            description=(
                "Allow overwriting an existing released ECN revision with different "
                "geometry/material (default False)."
            ),
        ),
    ] = False,
    tool_context: ToolContext | None = None,
) -> dict[str, Any]:
    """Package and export an approved automotive Engineering Change Notice (ECN) revision.

    Verifies that `validated_stl_path` exists inside governed directories, is manifold
    watertight in 1:1 millimeter coordinates, and satisfies `verified_safety_factor >= 2.0`.
    When authoritative physics telemetry is present in session state, cross-checks that
    `selected_material_id` is qualified and that `verified_safety_factor` (±0.05) and
    `verified_mass_g` (±1.0 g) match the tool-computed physics output. Protects previously
    released ECN revisions from accidental overwrites with different geometry or material
    unless `overwrite=True` is explicitly provided. Scrubs `engineer_signoff_note` through
    `PIIRedactor` before writing the released STL copy (`outputs/{part_id}_{target_revision}.stl`)
    and SHA-256 signed ECN JSON record (`outputs/ECN-{part_id}-{target_revision}.json`).

    Args:
        part_id: Canonical automotive NPD part identifier (e.g., `'EV-BRKT-402'`).
        validated_stl_path: Governed path to the watertight 1:1 millimeter STL candidate.
        selected_material_id: Qualified catalog material ID (`'6061-T6'`, `'PA66-GF30'`,
            `'DP600'`, `'ADC12'`, or `'ABS-PC'`). Required; no default value.
        verified_safety_factor: Deterministic safety factor (`>= 2.0` required for release).
            Required; must match session physics state within ±0.05.
        verified_mass_g: Deterministic component mass in grams (`> 0.05`). Required; must
            match session physics state within ±1.0 g.
        engineer_signoff_note: Human engineer sign-off note (automatically PII-redacted
            before persistence). Required.
        target_revision: Target revision tag matching `'Rev_<TAG>'` (default `'Rev_B'`).
        overwrite: Allow overwriting an existing released ECN revision with different
            geometry/material (default `False`).

    Returns:
        On release (`status="ecn_released"`), a dict containing keys: `status`, `ecn_id`,
        `part_id`, `target_revision`, `selected_material_id`, `verified_safety_factor`,
        `verified_mass_g`, `exported_stl_path`, `exported_ecn_json_path`, `sha256_stl_digest`.
        If any validation, confinement, geometry, immutability, or authoritative physics gate fails
        (`status="recoverable_error"` or `"policy_blocked"`), a `GuidedErrorResponse` dict
        containing keys: `status`, `error_code`, `secondary_error_codes`, `diagnosis`,
        `recommended_next_tool`, `suggested_parameters`, `partial_metrics`.

    Example:
        `export_approved_ecn_revision(part_id="EV-BRKT-402", validated_stl_path="outputs/bracket_repaired_mm.stl", selected_material_id="6061-T6", verified_safety_factor=2.265, verified_mass_g=102.21, engineer_signoff_note="Approved Rev_B release.", target_revision="Rev_B")`
    """
    with get_tracer("meshguard.tools").start_as_current_span(
        "tool.export_approved_ecn_revision"
    ) as span:
        span.set_attribute("tool.name", "export_approved_ecn_revision")

        try:
            resolved_stl = resolve_governed_stl_path(validated_stl_path)
        except PathConfinementError as exc:
            span.set_attribute("error.code", "PATH_TRAVERSAL_BLOCKED")
            log_structured_event(
                "tool_policy_blocked",
                f"Blocked STL path outside governed directories in ECN exporter: {exc}",
                agent_name="ecn_release_controller",
                level=logging.WARNING,
                payload={"attempted_path": str(validated_stl_path), "part_id": str(part_id)},
            )
            return build_path_traversal_error(
                attempted_path=str(validated_stl_path),
                recommended_next_tool="export_approved_ecn_revision",
                suggested_parameters={
                    "part_id": part_id if isinstance(part_id, str) and part_id else "EV-BRKT-402",
                    "validated_stl_path": "outputs/bracket_repaired_mm.stl",
                    "target_revision": target_revision if isinstance(target_revision, str) else "Rev_B",
                    "selected_material_id": selected_material_id,
                },
            )
        except (ValueError, TypeError) as exc:
            span.set_attribute("error.code", "INVALID_TOOL_INPUT")
            return GuidedErrorResponse(
                status="recoverable_error",
                error_code="INVALID_TOOL_INPUT",
                diagnosis=f"Invalid validated_stl_path '{validated_stl_path}': {exc}",
                recommended_next_tool="inspect_stl_geometry",
                suggested_parameters={"stl_path": "outputs/bracket_repaired_mm.stl"},
            ).model_dump()

        redactor = get_pii_redactor()
        scrubbed_note: Any = (
            redactor.redact_text(engineer_signoff_note)
            if isinstance(engineer_signoff_note, str)
            else engineer_signoff_note
        )

        try:
            validated = ExportApprovedEcnInput(
                part_id=part_id,
                validated_stl_path=validated_stl_path,
                target_revision=target_revision,
                selected_material_id=selected_material_id,
                verified_safety_factor=verified_safety_factor,
                verified_mass_g=verified_mass_g,
                engineer_signoff_note=scrubbed_note,
                overwrite=overwrite,
            )
        except (ValidationError, PathConfinementError, ValueError, TypeError) as exc:
            span.set_attribute("error.code", "INVALID_TOOL_INPUT")
            return GuidedErrorResponse(
                status="recoverable_error",
                error_code="INVALID_TOOL_INPUT",
                diagnosis=f"Schema validation failed for export_approved_ecn_revision: {exc}",
                recommended_next_tool="export_approved_ecn_revision",
                suggested_parameters={
                    "part_id": "EV-BRKT-402",
                    "validated_stl_path": "outputs/bracket_repaired_mm.stl",
                    "target_revision": "Rev_B",
                    "selected_material_id": "6061-T6",
                    "verified_safety_factor": 2.265,
                    "verified_mass_g": 102.21,
                    "engineer_signoff_note": "Approved for NPD prototype release.",
                },
            ).model_dump()

        span.set_attribute("ecn.part_id", validated.part_id)
        span.set_attribute("ecn.target_revision", validated.target_revision)
        span.set_attribute("ecn.selected_material_id", validated.selected_material_id)
        span.set_attribute("ecn.verified_safety_factor", validated.verified_safety_factor)
        span.set_attribute("ecn.verified_mass_g", validated.verified_mass_g)

        if validated.verified_safety_factor < 2.0:
            span.set_attribute("error.code", "ECN_SAFETY_FACTOR_BELOW_THRESHOLD")
            log_structured_event(
                "ecn_blocked_low_safety_factor",
                (
                    f"Blocked ECN release for {validated.part_id}: "
                    f"safety factor {validated.verified_safety_factor} < 2.0."
                ),
                agent_name="ecn_release_controller",
                level=logging.WARNING,
                payload={
                    "part_id": validated.part_id,
                    "verified_safety_factor": validated.verified_safety_factor,
                    "selected_material_id": validated.selected_material_id,
                },
            )
            return GuidedErrorResponse(
                status="recoverable_error",
                error_code="ECN_SAFETY_FACTOR_BELOW_THRESHOLD",
                diagnosis=(
                    f"Cannot release ECN for '{validated.part_id}' because verified_safety_factor="
                    f"{validated.verified_safety_factor:.3f} falls below the mandatory automotive "
                    "minimum safety factor threshold of 2.00."
                ),
                recommended_next_tool="repair_and_scale_stl",
                suggested_parameters={
                    "source_stl_path": validated.validated_stl_path,
                    "output_stl_filename": f"{validated.part_id.lower()}_reinforced_mm.stl",
                    "scale_factor": 1.0,
                    "fix_normals_and_winding": True,
                    "fill_missing_face_holes": True,
                    "flange_reinforcement_factor": 1.45,
                },
                partial_metrics={"verified_safety_factor": validated.verified_safety_factor},
            ).model_dump()

        if not resolved_stl.is_file():
            span.set_attribute("error.code", "FILE_NOT_FOUND")
            return GuidedErrorResponse(
                status="recoverable_error",
                error_code="FILE_NOT_FOUND",
                diagnosis=(
                    f"Validated STL '{validated.validated_stl_path}' not found at '{resolved_stl}'."
                ),
                recommended_next_tool="repair_and_scale_stl",
                suggested_parameters={
                    "source_stl_path": "assets/bracket_rev_a.stl",
                    "output_stl_filename": "bracket_repaired_mm.stl",
                    "scale_factor": 25.4,
                },
            ).model_dump()

        valid_materials = _load_valid_material_ids()
        requested_material_upper = validated.selected_material_id.strip().upper()
        if requested_material_upper not in valid_materials:
            span.set_attribute("error.code", "UNKNOWN_MATERIAL_ID")
            return GuidedErrorResponse(
                status="recoverable_error",
                error_code="UNKNOWN_MATERIAL_ID",
                diagnosis=(
                    f"Material '{validated.selected_material_id}' is not registered in "
                    f"materials_knowledge_fabric.json (valid: {sorted(valid_materials)})."
                ),
                recommended_next_tool="evaluate_material_and_safety_factor",
                suggested_parameters={
                    "stl_path": validated.validated_stl_path,
                    "applied_load_n": 450.0,
                    "operating_temp_c": 110.0,
                    "max_mass_budget_g": 160.0,
                },
            ).model_dump()

        try:
            mesh = load_raw_welded_stl(resolved_stl)
        except Exception as exc:
            span.set_attribute("error.code", "CORRUPT_STL_FILE")
            return GuidedErrorResponse(
                status="recoverable_error",
                error_code="CORRUPT_STL_FILE",
                diagnosis=f"Failed to parse STL mesh '{validated.validated_stl_path}': {exc}",
                recommended_next_tool="escalate_to_human_engineer",
                suggested_parameters={},
            ).model_dump()

        if len(mesh.vertices) == 0 or len(mesh.faces) == 0:
            span.set_attribute("error.code", "EMPTY_STL_MESH")
            return GuidedErrorResponse(
                status="recoverable_error",
                error_code="EMPTY_STL_MESH",
                diagnosis=(
                    f"STL file '{validated.validated_stl_path}' contains 0 vertices or 0 triangle faces."
                ),
                recommended_next_tool="escalate_to_human_engineer",
                suggested_parameters={},
            ).model_dump()

        topo = analyze_mesh_topology(mesh)
        extents_xyz = topo["extents_xyz"]
        scale_check = detect_unit_scale_anomaly(extents_xyz, expected_min_dimension_mm=15.0)
        unit_scale_anomaly = bool(scale_check["unit_scale_anomaly_detected"])
        recommended_scale = float(scale_check["recommended_scale_factor"])

        if unit_scale_anomaly or not topo["is_watertight"] or not topo["is_winding_consistent"]:
            defect_list: list[str] = []
            if unit_scale_anomaly:
                defect_list.append(str(scale_check["error_code"]))
            if not topo["is_watertight"]:
                defect_list.append("NON_WATERTIGHT_MESH")
            if not topo["is_winding_consistent"]:
                defect_list.append("INCONSISTENT_WINDING_NORMALS")

            span.set_attribute("error.code", "UNVALIDATED_ECN_GEOMETRY")
            return GuidedErrorResponse(
                status="recoverable_error",
                error_code="UNVALIDATED_ECN_GEOMETRY",
                secondary_error_codes=defect_list,
                diagnosis=(
                    f"Cannot export ECN '{validated.part_id}-{validated.target_revision}' because "
                    f"'{validated.validated_stl_path}' failed final manifold/1:1 mm verification "
                    f"({defect_list}). Run `repair_and_scale_stl` first."
                ),
                recommended_next_tool="repair_and_scale_stl",
                suggested_parameters={
                    "source_stl_path": validated.validated_stl_path,
                    "output_stl_filename": f"{validated.part_id.lower()}_repaired_mm.stl",
                    "scale_factor": recommended_scale,
                    "fix_normals_and_winding": True,
                    "fill_missing_face_holes": True,
                    "flange_reinforcement_factor": 1.0,
                },
                partial_metrics={
                    "extents_xyz": extents_xyz,
                    "is_watertight": topo["is_watertight"],
                    "is_winding_consistent": topo["is_winding_consistent"],
                },
            ).model_dump()

        # Authoritative Session Physics State Cross-Check (Confused-Deputy Prevention)
        if tool_context is not None:
            physics_state = tool_context.state.get(LATEST_PHYSICS_EVALUATION)
            if isinstance(physics_state, dict) and isinstance(
                physics_state.get("candidates"), list
            ):
                candidates_list = physics_state["candidates"]
                matched_cand: dict[str, Any] | None = None
                for item in candidates_list:
                    if (
                        isinstance(item, dict)
                        and str(item.get("material_id", "")).strip().upper()
                        == requested_material_upper
                    ):
                        matched_cand = item
                        break

                is_qualified = (
                    matched_cand is not None
                    and matched_cand.get("overall_qualified") is True
                    and matched_cand.get("passes_thermal_limit", True) is True
                    and matched_cand.get("passes_safety_factor", True) is True
                    and matched_cand.get("passes_mass_budget", True) is True
                    and matched_cand.get("passes_wall_thickness_dfm", True) is True
                )

                if not is_qualified:
                    span.set_attribute("error.code", "ECN_MATERIAL_NOT_QUALIFIED")
                    evaluated_ids = [
                        str(c.get("material_id"))
                        for c in candidates_list
                        if isinstance(c, dict) and c.get("material_id")
                    ]
                    qualified_alt_ids = [
                        str(c.get("material_id"))
                        for c in candidates_list
                        if isinstance(c, dict) and c.get("overall_qualified") is True
                    ]
                    if matched_cand is None:
                        disq_detail = (
                            f"material '{requested_material_upper}' was not evaluated in the "
                            f"authoritative session physics state (evaluated: {evaluated_ids})"
                        )
                    else:
                        failed_gates = [
                            gate
                            for gate in (
                                "overall_qualified",
                                "passes_thermal_limit",
                                "passes_safety_factor",
                                "passes_mass_budget",
                                "passes_wall_thickness_dfm",
                            )
                            if matched_cand.get(gate) is False
                        ]
                        reasons_list = matched_cand.get("disqualification_reasons") or []
                        reasons_str = "; ".join(str(r) for r in reasons_list)
                        disq_detail = (
                            f"material '{requested_material_upper}' failed qualification gate(s) "
                            f"{failed_gates or ['overall_qualified']}"
                            + (f": {reasons_str}" if reasons_str else "")
                        )
                    log_structured_event(
                        "ecn_material_not_qualified_blocked",
                        f"Blocked ECN release for {validated.part_id}: {disq_detail}.",
                        agent_name="ecn_release_controller",
                        level=logging.WARNING,
                        payload={
                            "part_id": validated.part_id,
                            "selected_material_id": requested_material_upper,
                            "evaluated_material_ids": evaluated_ids,
                            "qualified_material_ids": qualified_alt_ids,
                        },
                    )
                    return GuidedErrorResponse(
                        status="recoverable_error",
                        error_code="ECN_MATERIAL_NOT_QUALIFIED",
                        diagnosis=(
                            f"Cannot release ECN for '{validated.part_id}' because {disq_detail}. "
                            "Re-evaluate with `evaluate_material_and_safety_factor` or select a "
                            f"qualified material ({qualified_alt_ids or ['6061-T6']})."
                        ),
                        recommended_next_tool="evaluate_material_and_safety_factor",
                        suggested_parameters={
                            "stl_path": validated.validated_stl_path,
                            "applied_load_n": _safe_float(
                                physics_state.get("applied_load_n"), 450.0
                            ),
                            "operating_temp_c": _safe_float(
                                physics_state.get("operating_temp_c"), 110.0
                            ),
                            "max_mass_budget_g": _safe_float(
                                physics_state.get("max_mass_budget_g"), 160.0
                            ),
                            "minimum_safety_factor": _safe_float(
                                physics_state.get("minimum_safety_factor"), 2.0
                            ),
                        },
                        partial_metrics={
                            "selected_material_id": requested_material_upper,
                            "evaluated_material_ids": evaluated_ids,
                            "qualified_material_ids": qualified_alt_ids,
                        },
                    ).model_dump()

                assert matched_cand is not None
                try:
                    state_sf = float(matched_cand["computed_safety_factor"])
                    state_mass = float(matched_cand["computed_mass_g"])
                except (KeyError, ValueError, TypeError):
                    state_sf = None  # type: ignore[assignment]
                    state_mass = None  # type: ignore[assignment]

                if state_sf is not None and state_mass is not None:
                    sf_delta = abs(validated.verified_safety_factor - state_sf)
                    mass_delta = abs(validated.verified_mass_g - state_mass)
                    if sf_delta > 0.05 or mass_delta > 1.0:
                        span.set_attribute("error.code", "ECN_PHYSICS_STATE_MISMATCH")
                        log_structured_event(
                            "ecn_physics_state_mismatch_blocked",
                            (
                                f"Blocked ECN release for {validated.part_id} "
                                f"({requested_material_upper}): submitted "
                                f"SF={validated.verified_safety_factor:.3f} vs verified "
                                f"{state_sf:.3f}, mass={validated.verified_mass_g:.2f} g vs "
                                f"verified {state_mass:.2f} g."
                            ),
                            agent_name="ecn_release_controller",
                            level=logging.WARNING,
                            payload={
                                "part_id": validated.part_id,
                                "selected_material_id": requested_material_upper,
                                "submitted_safety_factor": validated.verified_safety_factor,
                                "verified_safety_factor": round(state_sf, 3),
                                "safety_factor_delta": round(sf_delta, 4),
                                "submitted_mass_g": validated.verified_mass_g,
                                "verified_mass_g": round(state_mass, 2),
                                "mass_delta_g": round(mass_delta, 4),
                            },
                        )
                        return GuidedErrorResponse(
                            status="recoverable_error",
                            error_code="ECN_PHYSICS_STATE_MISMATCH",
                            diagnosis=(
                                f"Authoritative physics state guard blocked ECN release for "
                                f"'{validated.part_id}' ({requested_material_upper}): submitted "
                                f"SF={validated.verified_safety_factor:.3f} and "
                                f"mass={validated.verified_mass_g:.2f} g diverge from tool-verified "
                                f"session state (SF={state_sf:.3f}, mass={state_mass:.2f} g; "
                                "allowed tolerances: ±0.05 SF, ±1.0 g). Re-invoke "
                                "`export_approved_ecn_revision` with exact verified values."
                            ),
                            recommended_next_tool="export_approved_ecn_revision",
                            suggested_parameters={
                                "part_id": validated.part_id,
                                "validated_stl_path": validated.validated_stl_path,
                                "target_revision": validated.target_revision,
                                "selected_material_id": requested_material_upper,
                                "verified_safety_factor": round(state_sf, 3),
                                "verified_mass_g": round(state_mass, 2),
                                "engineer_signoff_note": validated.engineer_signoff_note,
                            },
                            partial_metrics={
                                "submitted_safety_factor": validated.verified_safety_factor,
                                "verified_safety_factor": round(state_sf, 3),
                                "submitted_mass_g": validated.verified_mass_g,
                                "verified_mass_g": round(state_mass, 2),
                            },
                        ).model_dump()

        settings = get_settings()
        outputs_dir = settings.resolved_outputs_dir
        outputs_dir.mkdir(parents=True, exist_ok=True)

        exported_stl = (outputs_dir / f"{validated.part_id}_{validated.target_revision}.stl").resolve()
        if not exported_stl.is_relative_to(outputs_dir):
            return build_path_traversal_error(
                attempted_path=str(exported_stl),
                recommended_next_tool="export_approved_ecn_revision",
                suggested_parameters={"part_id": "EV-BRKT-402", "target_revision": "Rev_B"},
            )

        ecn_id = f"ECN-{validated.part_id}-{validated.target_revision}"
        exported_ecn_json = (outputs_dir / f"{ecn_id}.json").resolve()
        if not exported_ecn_json.is_relative_to(outputs_dir):
            return build_path_traversal_error(
                attempted_path=str(exported_ecn_json),
                recommended_next_tool="export_approved_ecn_revision",
                suggested_parameters={"part_id": "EV-BRKT-402", "target_revision": "Rev_B"},
            )

        candidate_sha256 = hashlib.sha256(resolved_stl.read_bytes()).hexdigest()

        # ECN Idempotency / Immutability Guard (executed BEFORE copying STL or mutating JSON)
        if exported_ecn_json.is_file() and not validated.overwrite:
            existing_manifest: dict[str, Any] | None = None
            try:
                parsed = json.loads(exported_ecn_json.read_text(encoding="utf-8"))
                if isinstance(parsed, dict):
                    existing_manifest = parsed
            except (OSError, json.JSONDecodeError):
                existing_manifest = None

            existing_digest = (
                str(existing_manifest.get("sha256_stl_digest") or "")
                if existing_manifest is not None
                else ""
            )
            existing_material = (
                str(existing_manifest.get("selected_material_id") or "").strip().upper()
                if existing_manifest is not None
                else ""
            )

            if (
                existing_manifest is not None
                and existing_digest == candidate_sha256
                and existing_material == requested_material_upper
            ):
                log_structured_event(
                    "ecn_idempotent_replay_allowed",
                    f"Allowing idempotent replay of unchanged ECN '{ecn_id}'.",
                    agent_name="ecn_release_controller",
                    payload={
                        "ecn_id": ecn_id,
                        "selected_material_id": requested_material_upper,
                        "sha256_stl_digest": candidate_sha256,
                    },
                )
            else:
                next_rev_tag = _next_revision_tag(validated.target_revision)
                for _ in range(26):
                    candidate_json = outputs_dir / f"ECN-{validated.part_id}-{next_rev_tag}.json"
                    if not candidate_json.is_file():
                        break
                    next_rev_tag = _next_revision_tag(next_rev_tag)

                span.set_attribute("error.code", "ECN_REVISION_ALREADY_RELEASED")
                log_structured_event(
                    "ecn_revision_conflict_blocked",
                    (
                        f"Blocked overwrite of released ECN '{ecn_id}' "
                        f"(existing material={existing_material or 'UNKNOWN'}, "
                        f"candidate material={requested_material_upper})."
                    ),
                    agent_name="ecn_release_controller",
                    level=logging.WARNING,
                    payload={
                        "ecn_id": ecn_id,
                        "existing_material_id": existing_material,
                        "existing_sha256_stl_digest": existing_digest,
                        "candidate_material_id": requested_material_upper,
                        "candidate_sha256_stl_digest": candidate_sha256,
                        "suggested_next_revision": next_rev_tag,
                    },
                )
                return GuidedErrorResponse(
                    status="recoverable_error",
                    error_code="ECN_REVISION_ALREADY_RELEASED",
                    diagnosis=(
                        f"ECN '{ecn_id}' is already released on disk with material "
                        f"'{existing_material or 'UNKNOWN'}' and STL SHA-256 "
                        f"'{existing_digest[:12] or 'UNKNOWN'}...', which differs from candidate "
                        f"material '{requested_material_upper}' and STL SHA-256 "
                        f"'{candidate_sha256[:12]}...'. Release under the next revision tag "
                        f"'{next_rev_tag}' or explicitly set `overwrite=True` with engineering "
                        "change board approval."
                    ),
                    recommended_next_tool="export_approved_ecn_revision",
                    suggested_parameters={
                        "part_id": validated.part_id,
                        "validated_stl_path": validated.validated_stl_path,
                        "target_revision": next_rev_tag,
                        "selected_material_id": requested_material_upper,
                        "verified_safety_factor": round(validated.verified_safety_factor, 3),
                        "verified_mass_g": round(validated.verified_mass_g, 2),
                        "engineer_signoff_note": validated.engineer_signoff_note,
                    },
                    partial_metrics={
                        "existing_ecn_id": ecn_id,
                        "existing_material_id": existing_material,
                        "existing_sha256_stl_digest": existing_digest,
                        "candidate_material_id": requested_material_upper,
                        "candidate_sha256_stl_digest": candidate_sha256,
                        "suggested_next_revision": next_rev_tag,
                    },
                ).model_dump()

        if resolved_stl != exported_stl:
            shutil.copy2(resolved_stl, exported_stl)

        sha256_digest = hashlib.sha256(exported_stl.read_bytes()).hexdigest()

        ecn_manifest: dict[str, Any] = {
            "ecn_id": ecn_id,
            "status": "ecn_released",
            "released_at_utc": datetime.now(UTC).isoformat(),
            "part_id": validated.part_id,
            "target_revision": validated.target_revision,
            "selected_material_id": requested_material_upper,
            "verified_safety_factor": round(validated.verified_safety_factor, 3),
            "verified_mass_g": round(validated.verified_mass_g, 2),
            "engineer_signoff_note": validated.engineer_signoff_note,
            "source_validated_stl_path": str(resolved_stl),
            "exported_stl_path": str(exported_stl),
            "sha256_stl_digest": sha256_digest,
            "geometry_verification": {
                "unit_system": "millimeters",
                "is_watertight": True,
                "is_winding_consistent": True,
                "extents_mm": extents_xyz,
                "volume_mm3": topo["volume"],
                "surface_area_mm2": topo["surface_area"],
            },
        }
        exported_ecn_json.write_text(
            json.dumps(ecn_manifest, indent=2) + "\n",
            encoding="utf-8",
        )

        # Mirror signed ECN manifest & Rev_B STL into persistent workspace store (e.g. Cloud Run GCS FUSE)
        uploads_dir = settings.resolved_uploads_dir.resolve()
        if uploads_dir != settings.resolved_assets_dir.resolve():
            try:
                ecn_store = uploads_dir / "ecn_releases"
                ecn_store.mkdir(parents=True, exist_ok=True)
                shutil.copy2(exported_ecn_json, ecn_store / exported_ecn_json.name)
                shutil.copy2(exported_stl, ecn_store / exported_stl.name)
            except Exception as exc:
                log_structured_event(
                    "ecn_persistent_mirror_warning",
                    f"Could not mirror ECN '{ecn_id}' to persistent store: {exc}",
                    agent_name="ecn_release_controller",
                    level=logging.WARNING,
                    payload={"ecn_id": ecn_id},
                )

        output_model = ExportApprovedEcnOutput(
            status="ecn_released",
            ecn_id=ecn_id,
            part_id=validated.part_id,
            target_revision=validated.target_revision,
            selected_material_id=requested_material_upper,
            verified_safety_factor=round(validated.verified_safety_factor, 3),
            verified_mass_g=round(validated.verified_mass_g, 2),
            exported_stl_path=str(exported_stl),
            exported_ecn_json_path=str(exported_ecn_json),
            sha256_stl_digest=sha256_digest,
        )
        result = output_model.model_dump()

        if tool_context is not None:
            tool_context.state[LATEST_ECN_RELEASE] = {
                **result,
                "engineer_signoff_note": validated.engineer_signoff_note,
            }

        span.set_attribute("ecn.ecn_id", ecn_id)
        span.set_attribute("ecn.sha256_stl_digest", sha256_digest)
        log_structured_event(
            "ecn_revision_released",
            f"Exported signed ECN manifest {ecn_id} with SHA-256 digest.",
            agent_name="ecn_release_controller",
            payload={
                "ecn_id": ecn_id,
                "part_id": validated.part_id,
                "target_revision": validated.target_revision,
                "selected_material_id": requested_material_upper,
                "verified_safety_factor": round(validated.verified_safety_factor, 3),
                "exported_ecn_json_path": str(exported_ecn_json),
                "sha256_stl_digest": sha256_digest,
            },
        )
        return result


@functools.wraps(export_approved_ecn_revision)
async def export_approved_ecn_revision_adk(
    part_id: Annotated[
        str,
        Field(
            min_length=2,
            max_length=64,
            pattern=r"^[A-Za-z0-9_\-]+$",
            description="Canonical automotive part ID (e.g., 'EV-BRKT-402').",
        ),
    ],
    validated_stl_path: Annotated[
        str,
        Field(
            min_length=5,
            max_length=512,
            description="Path to the watertight, 1:1 mm validated STL file.",
        ),
    ],
    selected_material_id: Annotated[
        MaterialIdLiteral,
        Field(
            description=(
                "Approved material identifier from `materials_knowledge_fabric.json` "
                "(valid catalog IDs: '6061-T6', 'PA66-GF30', 'DP600', 'ADC12', 'ABS-PC')."
            ),
        ),
    ],
    verified_safety_factor: Annotated[
        float,
        Field(
            ge=1.1,
            le=10_000.0,
            description=(
                "Deterministic safety factor computed by `evaluate_material_and_safety_factor` "
                "(>= 2.0 required for automotive ECN release)."
            ),
        ),
    ],
    verified_mass_g: Annotated[
        float,
        Field(
            gt=0.05,
            le=100_000.0,
            description=(
                "Deterministic component mass in grams computed from mesh volume and "
                "material density."
            ),
        ),
    ],
    engineer_signoff_note: Annotated[
        str,
        Field(
            min_length=5,
            max_length=1000,
            description=(
                "Human reviewer approval rationale or DFM release note "
                "(PII-scrubbed prior to storage)."
            ),
        ),
    ],
    target_revision: Annotated[
        str,
        Field(
            pattern=r"^Rev_[A-Z0-9]+$",
            description="Target engineering revision tag (e.g., 'Rev_B').",
        ),
    ] = "Rev_B",
    overwrite: Annotated[
        bool,
        Field(
            description=(
                "Allow overwriting an existing released ECN revision with different "
                "geometry/material (default False)."
            ),
        ),
    ] = False,
    tool_context: ToolContext | None = None,
) -> dict[str, Any]:
    result = await asyncio.to_thread(
        export_approved_ecn_revision,
        part_id=part_id,
        validated_stl_path=validated_stl_path,
        selected_material_id=selected_material_id,
        verified_safety_factor=verified_safety_factor,
        verified_mass_g=verified_mass_g,
        engineer_signoff_note=engineer_signoff_note,
        target_revision=target_revision,
        overwrite=overwrite,
        tool_context=tool_context,
    )
    return sanitize_tool_result_for_llm(result)
