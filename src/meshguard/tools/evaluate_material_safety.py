"""ADK Tool 3: Deterministic Automotive Cantilever Physics, Thermal Derating & DFM Triage.

Evaluates 1:1 millimeter watertight STL brackets against `materials_knowledge_fabric.json`
using closed-form cantilever flange bending stress, cyclic fatigue amplification, fillet
stress concentration, thermal yield derating, mass budgets, and DFM wall-thickness limits.
"""

from __future__ import annotations

import asyncio
import functools
import json
import logging
import math
from pathlib import Path
from typing import Annotated, Any

from google.adk.tools.tool_context import ToolContext
from pydantic import Field, ValidationError

from meshguard.config.settings import get_settings
from meshguard.observability.logging import log_structured_event
from meshguard.observability.tracing import get_tracer
from meshguard.schemas.domain import (
    CandidateMaterialEvaluation,
    EvaluateMaterialInput,
    EvaluateMaterialOutput,
    PathConfinementError,
)
from meshguard.schemas.errors import GuidedErrorResponse
from meshguard.schemas.state_keys import (
    LATEST_PHYSICS_EVALUATION,
    LATEST_REPAIR_REPORT,
    LATEST_REPAIRED_GEOMETRY,
)
from meshguard.tools.inspect_stl_geometry import (
    analyze_mesh_topology,
    build_path_traversal_error,
    detect_unit_scale_anomaly,
    load_raw_welded_stl,
    resolve_governed_stl_path,
    sanitize_tool_result_for_llm,
)


def _load_materials_fabric() -> dict[str, Any]:
    """Load the governed automotive materials catalog JSON."""
    settings = get_settings()
    db_path = settings.resolved_materials_db_path
    with db_path.open("r", encoding="utf-8") as handle:
        data: dict[str, Any] = json.load(handle)
    return data


def evaluate_material_and_safety_factor(
    stl_path: Annotated[
        str,
        Field(
            min_length=5,
            max_length=512,
            description="Path to the watertight 1:1 millimeter STL mesh to evaluate.",
        ),
    ],
    applied_load_n: Annotated[
        float,
        Field(
            gt=0.0,
            le=500_000.0,
            description="Applied cyclic mounting force in Newtons (N), e.g., 450.0.",
        ),
    ],
    operating_temp_c: Annotated[
        float,
        Field(
            ge=-60.0,
            le=500.0,
            description=(
                "Maximum continuous under-hood operating temperature in Celsius (°C), e.g., 110.0."
            ),
        ),
    ],
    max_mass_budget_g: Annotated[
        float,
        Field(
            gt=0.05,
            le=100_000.0,
            description="Maximum allowable component mass budget in grams (g), e.g., 160.0.",
        ),
    ],
    flange_thickness_mm: Annotated[
        float | None,
        Field(
            gt=0.5,
            le=1000.0,
            description=(
                "Override critical flange thickness in mm; if omitted, inferred deterministically "
                "from mesh geometry."
            ),
        ),
    ] = None,
    candidate_material_ids: Annotated[
        list[str] | None,
        Field(
            description=(
                "Optional subset of material IDs from `materials_knowledge_fabric.json` "
                "(valid catalog IDs: '6061-T6', 'PA66-GF30', 'DP600', 'ADC12', 'ABS-PC'; "
                "evaluates all catalog materials when omitted)."
            ),
        ),
    ] = None,
    minimum_safety_factor: Annotated[
        float,
        Field(
            ge=1.1,
            le=10.0,
            description="Required minimum automotive dynamic yield safety factor (default 2.0).",
        ),
    ] = 2.0,
    tool_context: ToolContext | None = None,
) -> dict[str, Any]:
    """Evaluate structural bending stress, thermal derating, mass budget, and DFM safety factors.

    Enforces a strict gatekeeper check ensuring the STL is watertight and normalized to 1:1
    millimeters before computing section modulus `Z = (b * t^2) / 6`, peak cyclic fillet
    bending stress `sigma_peak = K_t * (F * L_eff * K_cyclic) / Z`, thermal yield knockdown
    above 25 C, component mass in grams, and process wall-thickness limits.

    Args:
        stl_path: Governed path to the watertight 1:1 millimeter STL mesh inside `outputs/`
            or `assets/`.
        applied_load_n: Applied cyclic mounting force in Newtons (`N`), e.g., `450.0`.
        operating_temp_c: Maximum continuous under-hood operating temperature in Celsius (`C`),
            e.g., `110.0`.
        max_mass_budget_g: Maximum allowable component mass in grams (`g`), e.g., `160.0`.
        flange_thickness_mm: Optional override for critical flange thickness in millimeters;
            if omitted, inferred deterministically from the STL geometry / session state.
        candidate_material_ids: Optional list of specific material IDs (valid catalog IDs:
            `'6061-T6'`, `'PA66-GF30'`, `'DP600'`, `'ADC12'`, `'ABS-PC'`); evaluates the entire
            catalog when omitted.
        minimum_safety_factor: Minimum required dynamic yield safety factor (default `2.0`).

    Returns:
        On success (`status="physics_evaluated"`), a dict containing keys: `status`, `stl_path`,
        `mesh_volume_mm3`, `flange_thickness_mm`, `flange_width_mm`, `effective_moment_arm_mm`,
        `applied_load_n`, `operating_temp_c`, `max_mass_budget_g`, `minimum_safety_factor`,
        `recommended_material_id`, `qualified_material_ids`, `candidates` (ranked list of
        per-material evaluation dicts).
        When preconditions, input schemas, or explicit material gates fail
        (`status="recoverable_error"` or `"policy_blocked"`), a `GuidedErrorResponse` dict
        containing keys: `status`, `error_code`, `secondary_error_codes`, `diagnosis`,
        `recommended_next_tool`, `suggested_parameters`, `partial_metrics`.

    Example:
        `evaluate_material_and_safety_factor(stl_path="outputs/bracket_repaired_mm.stl", applied_load_n=450.0, operating_temp_c=110.0, max_mass_budget_g=160.0)`
    """
    with get_tracer("meshguard.tools").start_as_current_span(
        "tool.evaluate_material_and_safety_factor"
    ) as span:
        span.set_attribute("tool.name", "evaluate_material_and_safety_factor")

        try:
            resolved_stl = resolve_governed_stl_path(stl_path)
        except PathConfinementError as exc:
            span.set_attribute("error.code", "PATH_TRAVERSAL_BLOCKED")
            log_structured_event(
                "tool_policy_blocked",
                f"Blocked STL path outside governed directories in physics evaluator: {exc}",
                agent_name="materials_physics_specialist",
                level=logging.WARNING,
                payload={"attempted_path": str(stl_path)},
            )
            return build_path_traversal_error(
                attempted_path=str(stl_path),
                recommended_next_tool="evaluate_material_and_safety_factor",
                suggested_parameters={
                    "stl_path": "outputs/bracket_repaired_mm.stl",
                    "applied_load_n": applied_load_n,
                    "operating_temp_c": operating_temp_c,
                    "max_mass_budget_g": max_mass_budget_g,
                },
            )
        except (ValueError, TypeError) as exc:
            span.set_attribute("error.code", "INVALID_TOOL_INPUT")
            return GuidedErrorResponse(
                status="recoverable_error",
                error_code="INVALID_TOOL_INPUT",
                diagnosis=f"Invalid STL path '{stl_path}': {exc}",
                recommended_next_tool="inspect_stl_geometry",
                suggested_parameters={"stl_path": "assets/bracket_rev_a.stl"},
            ).model_dump()

        try:
            validated = EvaluateMaterialInput(
                stl_path=stl_path,
                applied_load_n=applied_load_n,
                operating_temp_c=operating_temp_c,
                max_mass_budget_g=max_mass_budget_g,
                flange_thickness_mm=flange_thickness_mm,
                candidate_material_ids=candidate_material_ids,
                minimum_safety_factor=minimum_safety_factor,
            )
        except (ValidationError, PathConfinementError, ValueError, TypeError) as exc:
            span.set_attribute("error.code", "INVALID_TOOL_INPUT")
            return GuidedErrorResponse(
                status="recoverable_error",
                error_code="INVALID_TOOL_INPUT",
                diagnosis=f"Schema validation failed for evaluate_material_and_safety_factor: {exc}",
                recommended_next_tool="evaluate_material_and_safety_factor",
                suggested_parameters={
                    "stl_path": "outputs/bracket_repaired_mm.stl",
                    "applied_load_n": 450.0,
                    "operating_temp_c": 110.0,
                    "max_mass_budget_g": 160.0,
                    "minimum_safety_factor": 2.0,
                },
            ).model_dump()

        span.set_attribute("physics.applied_load_n", validated.applied_load_n)
        span.set_attribute("physics.operating_temp_c", validated.operating_temp_c)
        span.set_attribute("physics.max_mass_budget_g", validated.max_mass_budget_g)

        if not resolved_stl.is_file():
            span.set_attribute("error.code", "FILE_NOT_FOUND")
            return GuidedErrorResponse(
                status="recoverable_error",
                error_code="FILE_NOT_FOUND",
                diagnosis=f"Target STL '{validated.stl_path}' not found at '{resolved_stl}'.",
                recommended_next_tool="inspect_stl_geometry",
                suggested_parameters={"stl_path": "assets/bracket_rev_a.stl"},
            ).model_dump()

        try:
            mesh = load_raw_welded_stl(resolved_stl)
        except Exception as exc:
            span.set_attribute("error.code", "CORRUPT_STL_FILE")
            return GuidedErrorResponse(
                status="recoverable_error",
                error_code="CORRUPT_STL_FILE",
                diagnosis=f"Failed to parse STL mesh '{validated.stl_path}': {exc}",
                recommended_next_tool="escalate_to_human_engineer",
                suggested_parameters={},
            ).model_dump()

        if len(mesh.vertices) == 0 or len(mesh.faces) == 0:
            span.set_attribute("error.code", "EMPTY_STL_MESH")
            return GuidedErrorResponse(
                status="recoverable_error",
                error_code="EMPTY_STL_MESH",
                diagnosis=f"STL file '{validated.stl_path}' contains 0 vertices or 0 triangle faces.",
                recommended_next_tool="escalate_to_human_engineer",
                suggested_parameters={},
            ).model_dump()

        topo = analyze_mesh_topology(mesh)
        extents_xyz = topo["extents_xyz"]
        scale_check = detect_unit_scale_anomaly(extents_xyz, expected_min_dimension_mm=15.0)
        unit_scale_anomaly = bool(scale_check["unit_scale_anomaly_detected"])
        recommended_scale = float(scale_check["recommended_scale_factor"])
        is_watertight = bool(topo["is_watertight"])
        is_winding_consistent = bool(topo["is_winding_consistent"])

        if unit_scale_anomaly or not is_watertight or not is_winding_consistent:
            secondary_codes: list[str] = []
            reasons: list[str] = []
            if unit_scale_anomaly:
                secondary_codes.append(str(scale_check["error_code"]))
                unit_noun = "meter" if recommended_scale >= 500.0 else "inch"
                reasons.append(
                    f"bounding box max dimension is {max(extents_xyz):.3f} (< 15.0 mm {unit_noun}-scale threshold; needs {recommended_scale}x scaling)"
                )
            if not is_watertight:
                secondary_codes.append("NON_WATERTIGHT_MESH")
                reasons.append(
                    f"mesh is non-watertight ({topo['open_boundary_edge_count']} open boundary edges)"
                )
            if not is_winding_consistent:
                secondary_codes.append("INCONSISTENT_WINDING_NORMALS")
                reasons.append("facet normals have inconsistent winding")

            span.set_attribute("error.code", "UNREPAIRED_GEOMETRY_PRECONDITION")
            log_structured_event(
                "physics_gatekeeper_blocked_unrepaired_stl",
                f"Blocked stress evaluation on unrepaired STL {resolved_stl.name}.",
                agent_name="materials_physics_specialist",
                level=logging.WARNING,
                payload={
                    "stl_path": str(resolved_stl),
                    "secondary_error_codes": secondary_codes,
                    "extents_raw": extents_xyz,
                },
            )
            return GuidedErrorResponse(
                status="recoverable_error",
                error_code="UNREPAIRED_GEOMETRY_PRECONDITION",
                secondary_error_codes=secondary_codes,
                diagnosis=(
                    f"Cannot compute trustworthy structural stresses or mass on '{validated.stl_path}' "
                    f"because {'; '.join(reasons)}. Run `repair_and_scale_stl` first to obtain a "
                    "manifold 1:1 millimeter mesh."
                ),
                recommended_next_tool="repair_and_scale_stl",
                suggested_parameters={
                    "source_stl_path": validated.stl_path,
                    "output_stl_filename": "bracket_repaired_mm.stl",
                    "scale_factor": recommended_scale,
                    "fix_normals_and_winding": True,
                    "fill_missing_face_holes": True,
                    "flange_reinforcement_factor": 1.0,
                },
                partial_metrics={
                    "stl_path": str(resolved_stl),
                    "inferred_unit_system": str(scale_check["inferred_unit_system"]),
                    "is_watertight": is_watertight,
                    "is_winding_consistent": is_winding_consistent,
                    "open_boundary_edge_count": topo["open_boundary_edge_count"],
                    "non_manifold_edge_count": topo["non_manifold_edge_count"],
                    "extents_xyz": extents_xyz,
                    "volume_mm3": topo["volume"],
                },
            ).model_dump()

        fabric = _load_materials_fabric()
        design_rules = fabric.get("default_design_rules", {})
        k_cyclic = float(design_rules.get("cyclic_fatigue_amplification", 1.25))
        k_t = float(design_rules.get("fillet_stress_concentration_kt", 1.15))
        catalog_materials: list[dict[str, Any]] = list(fabric.get("materials", []))
        catalog_by_id = {str(m["material_id"]).upper(): m for m in catalog_materials}

        if validated.candidate_material_ids is not None and len(validated.candidate_material_ids) > 0:
            selected_specs: list[dict[str, Any]] = []
            missing_ids: list[str] = []
            for req_id in validated.candidate_material_ids:
                key = req_id.strip().upper()
                if key in catalog_by_id:
                    selected_specs.append(catalog_by_id[key])
                else:
                    missing_ids.append(req_id)
            if missing_ids:
                return GuidedErrorResponse(
                    status="recoverable_error",
                    error_code="UNKNOWN_MATERIAL_ID",
                    diagnosis=(
                        f"Unknown material ID(s) {missing_ids}. Valid governed catalog IDs are: "
                        f"{[m['material_id'] for m in catalog_materials]}."
                    ),
                    recommended_next_tool="evaluate_material_and_safety_factor",
                    suggested_parameters={
                        "stl_path": validated.stl_path,
                        "applied_load_n": validated.applied_load_n,
                        "operating_temp_c": validated.operating_temp_c,
                        "max_mass_budget_g": validated.max_mass_budget_g,
                        "candidate_material_ids": [m["material_id"] for m in catalog_materials],
                    },
                ).model_dump()
        else:
            selected_specs = catalog_materials

        mesh_volume_mm3 = float(topo["volume"])
        inferred_t = float(topo["estimated_flange_thickness"])
        inferred_b = float(topo["estimated_flange_width"])
        l_eff = 20.0

        if tool_context is not None:
            repaired_state = tool_context.state.get(LATEST_REPAIR_REPORT) or tool_context.state.get(
                LATEST_REPAIRED_GEOMETRY
            )
            if isinstance(repaired_state, dict):
                state_stl = (
                    repaired_state.get("repaired_stl_path")
                    or repaired_state.get("reinforced_stl_path")
                    or ""
                )
                if state_stl:
                    try:
                        resolved_state_stl = resolve_governed_stl_path(str(state_stl))
                    except Exception:
                        resolved_state_stl = Path(str(state_stl)).resolve()
                    if resolved_state_stl == resolved_stl:
                        inferred_t = float(
                            repaired_state.get("effective_flange_thickness_mm", inferred_t)
                        )
                        inferred_b = float(
                            repaired_state.get("effective_flange_width_mm", inferred_b)
                        )
                        l_eff = float(repaired_state.get("effective_moment_arm_mm", 20.0))

        if validated.flange_thickness_mm is not None:
            t_mm = float(validated.flange_thickness_mm)
            l_eff = 20.0
        else:
            t_mm = inferred_t

        b_mm = inferred_b
        section_modulus_mm3 = (b_mm * (t_mm**2)) / 6.0
        raw_peak_stress_mpa = k_t * (
            (validated.applied_load_n * l_eff * k_cyclic) / max(section_modulus_mm3, 1e-9)
        )
        peak_stress_mpa = round(raw_peak_stress_mpa, 2)

        evaluations: list[CandidateMaterialEvaluation] = []
        for mat in selected_specs:
            mat_id = str(mat["material_id"])
            mat_name = str(mat["name"])
            dfm_process = str(mat["dfm_process"])
            density = float(mat["density_g_cm3"])
            yield_mpa = float(mat["yield_strength_mpa"])
            max_temp_c = float(mat["max_service_temp_c"])
            derate_rate = float(mat["thermal_derating_per_10c_above_25c"])
            min_wall = float(mat["min_wall_thickness_mm"])
            max_wall = float(mat["max_wall_thickness_mm"])
            cost_idx = float(mat["relative_cost_index"])

            if validated.operating_temp_c > 25.0:
                derating_factor = max(
                    0.25,
                    1.0 - derate_rate * ((validated.operating_temp_c - 25.0) / 10.0),
                )
            else:
                derating_factor = 1.0

            raw_derated_yield = yield_mpa * derating_factor
            derated_yield_mpa = round(raw_derated_yield, 2)
            safety_factor = round(raw_derated_yield / max(raw_peak_stress_mpa, 1e-9), 3)
            mass_g = round((mesh_volume_mm3 / 1000.0) * density, 2)

            passes_sf = safety_factor >= validated.minimum_safety_factor
            passes_temp = validated.operating_temp_c <= max_temp_c
            passes_mass = mass_g <= validated.max_mass_budget_g
            wall_eps_mm = 0.01
            passes_wall = (min_wall - wall_eps_mm) <= t_mm <= (max_wall + wall_eps_mm)
            qualified = passes_sf and passes_temp and passes_mass and passes_wall

            reasons_disq: list[str] = []
            if not passes_temp:
                reasons_disq.append(
                    f"Operating temperature {validated.operating_temp_c:.1f} C exceeds "
                    f"{mat_id} thermal ceiling {max_temp_c:.1f} C."
                )
            if not passes_sf:
                reasons_disq.append(
                    f"Safety factor {safety_factor:.3f} (derated yield {derated_yield_mpa:.2f} MPa / "
                    f"peak stress {peak_stress_mpa:.2f} MPa) is below minimum {validated.minimum_safety_factor:.2f}."
                )
            if not passes_mass:
                reasons_disq.append(
                    f"Component mass {mass_g:.2f} g exceeds lightweighting budget {validated.max_mass_budget_g:.1f} g."
                )
            if not passes_wall:
                reasons_disq.append(
                    f"Flange thickness {t_mm:.3f} mm violates {mat_id} DFM window [{min_wall:.1f}, {max_wall:.1f}] mm."
                )

            evaluations.append(
                CandidateMaterialEvaluation(
                    material_id=mat_id,
                    material_name=mat_name,
                    dfm_process=dfm_process,
                    computed_mass_g=mass_g,
                    peak_bending_stress_mpa=peak_stress_mpa,
                    derated_yield_strength_mpa=derated_yield_mpa,
                    computed_safety_factor=safety_factor,
                    max_service_temp_c=max_temp_c,
                    passes_safety_factor=passes_sf,
                    passes_thermal_limit=passes_temp,
                    passes_mass_budget=passes_mass,
                    passes_wall_thickness_dfm=passes_wall,
                    overall_qualified=qualified,
                    disqualification_reasons=reasons_disq,
                    relative_cost_index=cost_idx,
                )
            )

        qualified_candidates = sorted(
            [c for c in evaluations if c.overall_qualified],
            key=lambda c: (c.relative_cost_index, c.computed_mass_g),
        )
        disqualified_candidates = sorted(
            [c for c in evaluations if not c.overall_qualified],
            key=lambda c: (-c.computed_safety_factor, c.computed_mass_g),
        )
        ordered_candidates = qualified_candidates + disqualified_candidates

        explicit_subset_requested = (
            validated.candidate_material_ids is not None and len(validated.candidate_material_ids) > 0
        )

        if explicit_subset_requested and len(qualified_candidates) == 0:
            serialized_candidates = [c.model_dump() for c in ordered_candidates]
            partial_eval_summary = {
                "stl_path": str(resolved_stl),
                "mesh_volume_mm3": round(mesh_volume_mm3, 4),
                "flange_thickness_mm": round(t_mm, 4),
                "flange_width_mm": round(b_mm, 4),
                "effective_moment_arm_mm": round(l_eff, 4),
                "applied_load_n": validated.applied_load_n,
                "operating_temp_c": validated.operating_temp_c,
                "max_mass_budget_g": validated.max_mass_budget_g,
                "minimum_safety_factor": validated.minimum_safety_factor,
                "recommended_material_id": None,
                "qualified_material_ids": [],
                "peak_bending_stress_mpa": peak_stress_mpa,
                "candidates": serialized_candidates,
            }
            concise_physics_partial_metrics = {
                "stl_path": str(resolved_stl),
                "volume_mm3": round(mesh_volume_mm3, 4),
                "flange_thickness_mm": round(t_mm, 4),
                "peak_bending_stress_mpa": peak_stress_mpa,
                "candidates": serialized_candidates,
            }
            if tool_context is not None:
                tool_context.state[LATEST_PHYSICS_EVALUATION] = partial_eval_summary

            if all(not c.passes_thermal_limit for c in evaluations):
                failed_desc = "; ".join(
                    f"{c.material_id} max_service_temp_c={c.max_service_temp_c:.1f} C < {validated.operating_temp_c:.1f} C"
                    for c in evaluations
                )
                span.set_attribute("error.code", "THERMAL_CEILING_EXCEEDED")
                log_structured_event(
                    "material_thermal_ceiling_exceeded",
                    f"Requested material subset failed under-hood thermal limit: {failed_desc}",
                    agent_name="materials_physics_specialist",
                    level=logging.WARNING,
                    payload=partial_eval_summary,
                )
                return GuidedErrorResponse(
                    status="recoverable_error",
                    error_code="THERMAL_CEILING_EXCEEDED",
                    diagnosis=(
                        f"All explicitly requested material(s) violated the {validated.operating_temp_c:.1f} C "
                        f"continuous under-hood thermal limit ({failed_desc}). Re-evaluate with higher-temperature "
                        "powertrain materials such as '6061-T6' (150 C) or 'PA66-GF30' (130 C)."
                    ),
                    recommended_next_tool="evaluate_material_and_safety_factor",
                    suggested_parameters={
                        "stl_path": validated.stl_path,
                        "applied_load_n": validated.applied_load_n,
                        "operating_temp_c": validated.operating_temp_c,
                        "max_mass_budget_g": validated.max_mass_budget_g,
                        "candidate_material_ids": ["6061-T6", "PA66-GF30"],
                        "minimum_safety_factor": validated.minimum_safety_factor,
                    },
                    partial_metrics=concise_physics_partial_metrics,
                ).model_dump()

            if all(
                (not c.passes_safety_factor) and c.passes_thermal_limit and c.passes_mass_budget
                for c in evaluations
            ):
                best_sf = max(c.computed_safety_factor for c in evaluations)
                raw_factor = math.sqrt(validated.minimum_safety_factor / max(best_sf, 0.1)) * 1.07
                recommended_factor = round(min(2.5, max(1.45, raw_factor)), 2)
                reinforced_name = f"{resolved_stl.stem}_reinforced.stl"
                span.set_attribute("error.code", "INSUFFICIENT_SAFETY_FACTOR")
                log_structured_event(
                    "material_safety_factor_insufficient",
                    f"Requested material subset failed safety factor ({best_sf:.3f} < {validated.minimum_safety_factor:.2f}).",
                    agent_name="materials_physics_specialist",
                    level=logging.WARNING,
                    payload={
                        **partial_eval_summary,
                        "recommended_flange_reinforcement_factor": recommended_factor,
                    },
                )
                return GuidedErrorResponse(
                    status="recoverable_error",
                    error_code="INSUFFICIENT_SAFETY_FACTOR",
                    diagnosis=(
                        f"Requested material(s) {[c.material_id for c in evaluations]} achieved safety factor "
                        f"{best_sf:.3f} < {validated.minimum_safety_factor:.2f} at flange thickness "
                        f"t={t_mm:.3f} mm (peak bending stress {peak_stress_mpa:.2f} MPa). Reinforce the "
                        f"flange via `reinforce_stl_flange` (or `repair_and_scale_stl` with `scale_factor=1.0`) "
                        f"using `flange_reinforcement_factor={recommended_factor}`, or evaluate '6061-T6' aluminum."
                    ),
                    recommended_next_tool="repair_and_scale_stl",
                    suggested_parameters={
                        "source_stl_path": validated.stl_path,
                        "output_stl_filename": reinforced_name,
                        "scale_factor": 1.0,
                        "fix_normals_and_winding": True,
                        "fill_missing_face_holes": True,
                        "flange_reinforcement_factor": recommended_factor,
                    },
                    partial_metrics=concise_physics_partial_metrics,
                ).model_dump()

            if all(not c.passes_mass_budget for c in evaluations):
                span.set_attribute("error.code", "MASS_BUDGET_EXCEEDED")
                return GuidedErrorResponse(
                    status="recoverable_error",
                    error_code="MASS_BUDGET_EXCEEDED",
                    diagnosis=(
                        f"Requested material(s) {[c.material_id for c in evaluations]} exceeded the "
                        f"{validated.max_mass_budget_g:.1f} g EV lightweighting mass budget "
                        f"(masses: {[c.computed_mass_g for c in evaluations]} g). Switch to lower-density "
                        "alloys/polymers such as '6061-T6' or 'PA66-GF30'."
                    ),
                    recommended_next_tool="evaluate_material_and_safety_factor",
                    suggested_parameters={
                        "stl_path": validated.stl_path,
                        "applied_load_n": validated.applied_load_n,
                        "operating_temp_c": validated.operating_temp_c,
                        "max_mass_budget_g": validated.max_mass_budget_g,
                        "candidate_material_ids": ["6061-T6", "PA66-GF30"],
                        "minimum_safety_factor": validated.minimum_safety_factor,
                    },
                    partial_metrics=concise_physics_partial_metrics,
                ).model_dump()

        recommended_id = qualified_candidates[0].material_id if qualified_candidates else None
        qualified_ids = [c.material_id for c in qualified_candidates]

        output_model = EvaluateMaterialOutput(
            status="physics_evaluated",
            stl_path=str(resolved_stl),
            mesh_volume_mm3=round(mesh_volume_mm3, 4),
            flange_thickness_mm=round(t_mm, 4),
            flange_width_mm=round(b_mm, 4),
            effective_moment_arm_mm=round(l_eff, 4),
            applied_load_n=validated.applied_load_n,
            operating_temp_c=validated.operating_temp_c,
            max_mass_budget_g=validated.max_mass_budget_g,
            minimum_safety_factor=validated.minimum_safety_factor,
            recommended_material_id=recommended_id,
            qualified_material_ids=qualified_ids,
            candidates=ordered_candidates,
        )
        result = output_model.model_dump()

        if tool_context is not None:
            tool_context.state[LATEST_PHYSICS_EVALUATION] = result

        span.set_attribute("physics.peak_bending_stress_mpa", peak_stress_mpa)
        span.set_attribute("physics.recommended_material_id", str(recommended_id or "NONE"))
        span.set_attribute("physics.qualified_count", len(qualified_ids))
        log_structured_event(
            "materials_physics_evaluated",
            f"Completed deterministic physics triage on {resolved_stl.name}; recommended={recommended_id}.",
            agent_name="materials_physics_specialist",
            payload={
                "stl_path": str(resolved_stl),
                "peak_bending_stress_mpa": peak_stress_mpa,
                "flange_thickness_mm": round(t_mm, 4),
                "recommended_material_id": recommended_id,
                "qualified_material_ids": qualified_ids,
            },
        )
        return result


@functools.wraps(evaluate_material_and_safety_factor)
async def evaluate_material_and_safety_factor_adk(
    stl_path: Annotated[
        str,
        Field(
            min_length=5,
            max_length=512,
            description="Path to the watertight 1:1 millimeter STL mesh to evaluate.",
        ),
    ],
    applied_load_n: Annotated[
        float,
        Field(
            gt=0.0,
            le=500_000.0,
            description="Applied cyclic mounting force in Newtons (N), e.g., 450.0.",
        ),
    ],
    operating_temp_c: Annotated[
        float,
        Field(
            ge=-60.0,
            le=500.0,
            description=(
                "Maximum continuous under-hood operating temperature in Celsius (°C), e.g., 110.0."
            ),
        ),
    ],
    max_mass_budget_g: Annotated[
        float,
        Field(
            gt=0.05,
            le=100_000.0,
            description="Maximum allowable component mass budget in grams (g), e.g., 160.0.",
        ),
    ],
    flange_thickness_mm: Annotated[
        float | None,
        Field(
            gt=0.5,
            le=1000.0,
            description=(
                "Override critical flange thickness in mm; if omitted, inferred deterministically "
                "from mesh geometry."
            ),
        ),
    ] = None,
    candidate_material_ids: Annotated[
        list[str] | None,
        Field(
            description=(
                "Optional subset of material IDs from `materials_knowledge_fabric.json` "
                "(valid catalog IDs: '6061-T6', 'PA66-GF30', 'DP600', 'ADC12', 'ABS-PC'; "
                "evaluates all catalog materials when omitted)."
            ),
        ),
    ] = None,
    minimum_safety_factor: Annotated[
        float,
        Field(
            ge=1.1,
            le=10.0,
            description="Required minimum automotive dynamic yield safety factor (default 2.0).",
        ),
    ] = 2.0,
    tool_context: ToolContext | None = None,
) -> dict[str, Any]:
    result = await asyncio.to_thread(
        evaluate_material_and_safety_factor,
        stl_path=stl_path,
        applied_load_n=applied_load_n,
        operating_temp_c=operating_temp_c,
        max_mass_budget_g=max_mass_budget_g,
        flange_thickness_mm=flange_thickness_mm,
        candidate_material_ids=candidate_material_ids,
        minimum_safety_factor=minimum_safety_factor,
        tool_context=tool_context,
    )
    return sanitize_tool_result_for_llm(result)
