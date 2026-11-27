"""ADK Tool 2B: Dedicated 1:1 mm Structural Flange Wall Reinforcement for DFM Polymers.

Single-responsibility geometry tool that strictly accepts an already-watertight, consistent-winding
1:1 millimeter STL mesh, applies continuous orientation-preserving thin-wall flange thickening
(`1.0 < factor <= 2.5`), renders a post-reinforcement 4-view orthographic PNG, and updates
canonical session geometry/repair telemetry.
"""

from __future__ import annotations

import asyncio
import functools
import logging
from pathlib import Path
from typing import Annotated, Any

from google.adk.tools.tool_context import ToolContext
from pydantic import Field, ValidationError

from meshguard.config.settings import get_settings
from meshguard.observability.logging import log_structured_event
from meshguard.observability.tracing import get_tracer
from meshguard.schemas.domain import (
    BoundingBoxMm,
    PathConfinementError,
    ReinforceStlFlangeInput,
    ReinforceStlFlangeOutput,
)
from meshguard.schemas.errors import GuidedErrorResponse
from meshguard.schemas.state_keys import (
    LATEST_GEOMETRY_REPORT,
    LATEST_ORTHOGRAPHIC_ARTIFACT,
    LATEST_REPAIR_REPORT,
    LATEST_REPAIRED_GEOMETRY,
)
from meshguard.tools.inspect_stl_geometry import (
    analyze_mesh_topology,
    build_path_traversal_error,
    detect_unit_scale_anomaly,
    estimate_bracket_dimensions,
    load_raw_welded_stl,
    render_orthographic_views_threadsafe,
    resolve_governed_output_stl_path,
    resolve_governed_stl_path,
    sanitize_tool_result_for_llm,
    save_orthographic_artifact_if_present,
)
from meshguard.tools.repair_and_scale_stl import _apply_flange_reinforcement_warp


def reinforce_stl_flange(
    source_stl_path: Annotated[
        str,
        Field(
            min_length=5,
            max_length=512,
            description=(
                "Path to an existing watertight 1:1 millimeter STL mesh inside "
                "`assets/` or `outputs/`."
            ),
        ),
    ],
    output_stl_filename: Annotated[
        str,
        Field(
            min_length=5,
            max_length=128,
            description=(
                "Filename (written inside `outputs/`) for the flange-reinforced "
                "1:1 mm STL candidate."
            ),
        ),
    ] = "bracket_reinforced_mm.stl",
    flange_reinforcement_factor: Annotated[
        float,
        Field(
            gt=1.0,
            le=2.5,
            description=(
                "Structural flange wall thickening multiplier strictly in (1.0, 2.5] "
                "(e.g., 1.45 for PA66-GF30 polymer DFM)."
            ),
        ),
    ] = 1.45,
    tool_context: ToolContext | None = None,
) -> dict[str, Any]:
    """Apply continuous thin-wall flange thickening to a watertight 1:1 mm STL mesh.

    Enforces a strict precondition gate ensuring `source_stl_path` is already manifold
    watertight, winding-consistent, and normalized to 1:1 millimeter coordinates before
    thickening thin-wall slab flanges by `flange_reinforcement_factor` (`1.0 < f <= 2.5`)
    and rendering a post-reinforcement 4-view orthographic PNG inside governed `outputs/`.

    Args:
        source_stl_path: Governed path to a watertight 1:1 millimeter STL file inside
            `outputs/` or `assets/`.
        output_stl_filename: Distinct target `.stl` filename written into governed `outputs/`
            (default `'bracket_reinforced_mm.stl'`).
        flange_reinforcement_factor: Structural flange wall thickening multiplier strictly
            bounded in `(1.0, 2.5]` (default `1.45`, e.g., thickening a 4.064 mm flange
            to ~5.89 mm for PA66-GF30 qualification).

    Returns:
        On success (`status="flange_reinforced"`), a dict containing keys: `status`,
        `source_stl_path`, `reinforced_stl_path`, `repaired_stl_path`, `applied_scale_factor`,
        `flange_reinforcement_factor`, `before_watertight`, `after_watertight`,
        `before_winding_consistent`, `after_winding_consistent`, `before_extents_mm`,
        `after_extents_mm`, `before_flange_thickness_mm`, `effective_flange_thickness_mm`,
        `effective_flange_width_mm`, `effective_moment_arm_mm`, `before_volume_mm3`,
        `repaired_volume_mm3`, `repaired_surface_area_mm2`, `orthographic_png_path`,
        `orthographic_artifact_name`.
        On precondition, confinement, idempotency, or schema failures
        (`status="recoverable_error"` or `"policy_blocked"`), a `GuidedErrorResponse` dict.

    Example:
        `reinforce_stl_flange(source_stl_path="outputs/bracket_repaired_mm.stl", output_stl_filename="bracket_reinforced_mm.stl", flange_reinforcement_factor=1.45)`
    """
    with get_tracer("meshguard.tools").start_as_current_span(
        "tool.reinforce_stl_flange"
    ) as span:
        span.set_attribute("tool.name", "reinforce_stl_flange")

        try:
            resolved_source = resolve_governed_stl_path(source_stl_path)
            resolved_output = resolve_governed_output_stl_path(output_stl_filename)
        except PathConfinementError as exc:
            span.set_attribute("error.code", "PATH_TRAVERSAL_BLOCKED")
            log_structured_event(
                "tool_policy_blocked",
                f"Blocked path confinement violation in reinforce_stl_flange: {exc}",
                agent_name="cad_geometry_specialist",
                level=logging.WARNING,
                payload={
                    "source_stl_path": str(source_stl_path),
                    "output_stl_filename": str(output_stl_filename),
                },
            )
            return build_path_traversal_error(
                attempted_path=f"{source_stl_path} -> {output_stl_filename}",
                recommended_next_tool="reinforce_stl_flange",
                suggested_parameters={
                    "source_stl_path": "outputs/bracket_repaired_mm.stl",
                    "output_stl_filename": "bracket_reinforced_mm.stl",
                    "flange_reinforcement_factor": 1.45,
                },
            )
        except (ValueError, TypeError) as exc:
            span.set_attribute("error.code", "INVALID_TOOL_INPUT")
            return GuidedErrorResponse(
                status="recoverable_error",
                error_code="INVALID_TOOL_INPUT",
                diagnosis=f"Invalid path parameter in reinforce_stl_flange: {exc}",
                recommended_next_tool="reinforce_stl_flange",
                suggested_parameters={
                    "source_stl_path": "outputs/bracket_repaired_mm.stl",
                    "output_stl_filename": "bracket_reinforced_mm.stl",
                    "flange_reinforcement_factor": 1.45,
                },
            ).model_dump()

        try:
            validated = ReinforceStlFlangeInput(
                source_stl_path=source_stl_path,
                output_stl_filename=output_stl_filename,
                flange_reinforcement_factor=flange_reinforcement_factor,
            )
        except (ValidationError, PathConfinementError, ValueError, TypeError) as exc:
            span.set_attribute("error.code", "INVALID_TOOL_INPUT")
            return GuidedErrorResponse(
                status="recoverable_error",
                error_code="INVALID_TOOL_INPUT",
                diagnosis=f"Schema validation failed for reinforce_stl_flange: {exc}",
                recommended_next_tool="reinforce_stl_flange",
                suggested_parameters={
                    "source_stl_path": "outputs/bracket_repaired_mm.stl",
                    "output_stl_filename": "bracket_reinforced_mm.stl",
                    "flange_reinforcement_factor": 1.45,
                },
            ).model_dump()

        span.set_attribute("cad.flange_reinforcement_factor", validated.flange_reinforcement_factor)

        if resolved_source == resolved_output:
            span.set_attribute("error.code", "NON_IDEMPOTENT_INPLACE_MUTATION")
            suggested_out = f"{resolved_source.stem}_reinforced.stl"
            log_structured_event(
                "cad_non_idempotent_inplace_mutation_blocked",
                (
                    f"Blocked in-place flange reinforcement on '{resolved_source.name}' "
                    f"(factor={validated.flange_reinforcement_factor})."
                ),
                agent_name="cad_geometry_specialist",
                level=logging.WARNING,
                payload={
                    "source_stl_path": validated.source_stl_path,
                    "output_stl_filename": validated.output_stl_filename,
                    "flange_reinforcement_factor": validated.flange_reinforcement_factor,
                },
            )
            return GuidedErrorResponse(
                status="recoverable_error",
                error_code="NON_IDEMPOTENT_INPLACE_MUTATION",
                diagnosis=(
                    f"Cannot overwrite '{validated.source_stl_path}' in-place during flange "
                    f"reinforcement (factor={validated.flange_reinforcement_factor}), because "
                    "re-running would compound flange wall thickness. Specify a distinct "
                    "`output_stl_filename` inside `outputs/`."
                ),
                recommended_next_tool="reinforce_stl_flange",
                suggested_parameters={
                    "source_stl_path": validated.source_stl_path,
                    "output_stl_filename": suggested_out,
                    "flange_reinforcement_factor": validated.flange_reinforcement_factor,
                },
                partial_metrics={
                    "source_stl_path": str(resolved_source),
                    "output_stl_filename": validated.output_stl_filename,
                    "flange_reinforcement_factor": validated.flange_reinforcement_factor,
                },
            ).model_dump()

        if not resolved_source.is_file():
            span.set_attribute("error.code", "FILE_NOT_FOUND")
            return GuidedErrorResponse(
                status="recoverable_error",
                error_code="FILE_NOT_FOUND",
                diagnosis=(
                    f"Source STL file '{validated.source_stl_path}' not found at '{resolved_source}'."
                ),
                recommended_next_tool="inspect_stl_geometry",
                suggested_parameters={"stl_path": "assets/bracket_rev_a.stl"},
            ).model_dump()

        try:
            mesh = load_raw_welded_stl(resolved_source)
        except Exception as exc:
            span.set_attribute("error.code", "CORRUPT_STL_FILE")
            return GuidedErrorResponse(
                status="recoverable_error",
                error_code="CORRUPT_STL_FILE",
                diagnosis=f"Failed to parse STL mesh '{validated.source_stl_path}': {exc}",
                recommended_next_tool="escalate_to_human_engineer",
                suggested_parameters={},
            ).model_dump()

        if len(mesh.vertices) == 0 or len(mesh.faces) == 0:
            span.set_attribute("error.code", "EMPTY_STL_MESH")
            return GuidedErrorResponse(
                status="recoverable_error",
                error_code="EMPTY_STL_MESH",
                diagnosis=(
                    f"STL file '{validated.source_stl_path}' contains 0 vertices or 0 triangle faces."
                ),
                recommended_next_tool="escalate_to_human_engineer",
                suggested_parameters={},
            ).model_dump()

        before_topo = analyze_mesh_topology(mesh)
        before_extents = before_topo["extents_xyz"]
        scale_check = detect_unit_scale_anomaly(before_extents, expected_min_dimension_mm=15.0)
        unit_scale_anomaly = bool(scale_check["unit_scale_anomaly_detected"])
        recommended_scale = float(scale_check["recommended_scale_factor"])
        is_watertight = bool(before_topo["is_watertight"])
        is_winding_consistent = bool(before_topo["is_winding_consistent"])

        if unit_scale_anomaly or not is_watertight or not is_winding_consistent:
            secondary_codes: list[str] = []
            reasons: list[str] = []
            if unit_scale_anomaly:
                secondary_codes.append(str(scale_check["error_code"]))
                unit_noun = "meter" if recommended_scale >= 500.0 else "inch"
                reasons.append(
                    f"bounding box max dimension is {max(before_extents):.3f} (< 15.0 mm "
                    f"{unit_noun}-scale threshold; requires {recommended_scale}x scaling)"
                )
            if not is_watertight:
                secondary_codes.append("NON_WATERTIGHT_MESH")
                reasons.append(
                    f"mesh is non-watertight ({before_topo['open_boundary_edge_count']} open boundary edges)"
                )
            if not is_winding_consistent:
                secondary_codes.append("INCONSISTENT_WINDING_NORMALS")
                reasons.append("facet normals have inconsistent winding")

            span.set_attribute("error.code", "UNREPAIRED_GEOMETRY_PRECONDITION")
            log_structured_event(
                "reinforce_gatekeeper_blocked_unrepaired_stl",
                f"Blocked flange reinforcement on unrepaired STL {resolved_source.name}.",
                agent_name="cad_geometry_specialist",
                level=logging.WARNING,
                payload={
                    "source_stl_path": str(resolved_source),
                    "secondary_error_codes": secondary_codes,
                    "extents_xyz": before_extents,
                },
            )
            return GuidedErrorResponse(
                status="recoverable_error",
                error_code="UNREPAIRED_GEOMETRY_PRECONDITION",
                secondary_error_codes=secondary_codes,
                diagnosis=(
                    f"Cannot reinforce flanges on '{validated.source_stl_path}' because "
                    f"{'; '.join(reasons)}. Invoke `repair_and_scale_stl` first to heal holes, "
                    "unify outward normals, and normalize coordinates to 1:1 millimeters."
                ),
                recommended_next_tool="repair_and_scale_stl",
                suggested_parameters={
                    "source_stl_path": validated.source_stl_path,
                    "output_stl_filename": f"{resolved_source.stem}_repaired_mm.stl",
                    "scale_factor": recommended_scale,
                    "fix_normals_and_winding": True,
                    "fill_missing_face_holes": True,
                    "flange_reinforcement_factor": 1.0,
                },
                partial_metrics={
                    "stl_path": str(resolved_source),
                    "inferred_unit_system": str(scale_check["inferred_unit_system"]),
                    "is_watertight": is_watertight,
                    "is_winding_consistent": is_winding_consistent,
                    "open_boundary_edge_count": before_topo["open_boundary_edge_count"],
                    "non_manifold_edge_count": before_topo["non_manifold_edge_count"],
                    "extents_xyz": before_extents,
                    "volume_mm3": before_topo["volume"],
                },
            ).model_dump()

        base_flange_mm, base_width_mm, thin_axes = estimate_bracket_dimensions(mesh)
        reinforced_mesh = _apply_flange_reinforcement_warp(
            mesh=mesh,
            base_flange_mm=base_flange_mm,
            thin_axes=thin_axes,
            reinforcement_factor=validated.flange_reinforcement_factor,
        )

        after_topo = analyze_mesh_topology(reinforced_mesh)
        effective_flange_thickness_mm = round(
            base_flange_mm * validated.flange_reinforcement_factor,
            4,
        )
        effective_flange_width_mm = round(base_width_mm, 4)
        effective_moment_arm_mm = round(
            20.0 / (1.0 + 0.05 * (validated.flange_reinforcement_factor - 1.0)),
            4,
        )

        resolved_output.parent.mkdir(parents=True, exist_ok=True)
        reinforced_mesh.export(str(resolved_output), file_type="stl")

        settings = get_settings()
        png_path = settings.resolved_outputs_dir / f"{resolved_output.stem}_views.png"
        rendered_png = render_orthographic_views_threadsafe(
            reinforced_mesh,
            png_path,
            title=(
                f"MeshGuard NPD Reinforced 1:1 mm ({validated.flange_reinforcement_factor:.2f}x) — "
                f"{resolved_output.name}"
            ),
            unit_label="mm",
            highlight_defects={
                "is_watertight": after_topo["is_watertight"],
                "is_winding_consistent": after_topo["is_winding_consistent"],
                "open_boundary_edge_count": after_topo["open_boundary_edge_count"],
            },
        )
        orthographic_artifact_name = Path(rendered_png).name

        output_model = ReinforceStlFlangeOutput(
            status="flange_reinforced",
            source_stl_path=str(resolved_source),
            reinforced_stl_path=str(resolved_output),
            repaired_stl_path=str(resolved_output),
            applied_scale_factor=1.0,
            flange_reinforcement_factor=validated.flange_reinforcement_factor,
            before_watertight=is_watertight,
            after_watertight=bool(after_topo["is_watertight"]),
            before_winding_consistent=is_winding_consistent,
            after_winding_consistent=bool(after_topo["is_winding_consistent"]),
            before_extents_mm=before_extents,
            after_extents_mm=after_topo["extents_xyz"],
            before_flange_thickness_mm=round(base_flange_mm, 4),
            effective_flange_thickness_mm=effective_flange_thickness_mm,
            effective_flange_width_mm=effective_flange_width_mm,
            effective_moment_arm_mm=effective_moment_arm_mm,
            before_volume_mm3=before_topo["volume"],
            repaired_volume_mm3=after_topo["volume"],
            repaired_surface_area_mm2=after_topo["surface_area"],
            orthographic_png_path=str(rendered_png),
            orthographic_artifact_name=orthographic_artifact_name,
        )
        result = output_model.model_dump()

        if tool_context is not None:
            tool_context.state[LATEST_REPAIR_REPORT] = result
            tool_context.state[LATEST_REPAIRED_GEOMETRY] = result
            tool_context.state[LATEST_ORTHOGRAPHIC_ARTIFACT] = orthographic_artifact_name
            existing_part_id = "EV-BRKT-402"
            prev_report = tool_context.state.get(LATEST_GEOMETRY_REPORT)
            if isinstance(prev_report, dict):
                candidate_part_id = prev_report.get("part_id")
                if not candidate_part_id:
                    partial = prev_report.get("partial_metrics")
                    if isinstance(partial, dict):
                        candidate_part_id = partial.get("part_id")
                if candidate_part_id:
                    existing_part_id = str(candidate_part_id)
            tool_context.state[LATEST_GEOMETRY_REPORT] = {
                "part_id": existing_part_id,
                "stl_path": str(resolved_output),
                "inferred_unit_system": "millimeters",
                "unit_scale_anomaly_detected": False,
                "is_watertight": bool(after_topo["is_watertight"]),
                "is_winding_consistent": bool(after_topo["is_winding_consistent"]),
                "open_boundary_edge_count": after_topo["open_boundary_edge_count"],
                "non_manifold_edge_count": after_topo["non_manifold_edge_count"],
                "vertex_count": after_topo["vertex_count"],
                "face_count": after_topo["face_count"],
                "bounding_box": BoundingBoxMm(
                    extents_xyz=after_topo["extents_xyz"],
                    min_corner_xyz=after_topo["min_corner_xyz"],
                    max_corner_xyz=after_topo["max_corner_xyz"],
                ).model_dump(),
                "estimated_flange_thickness_mm": effective_flange_thickness_mm,
                "estimated_flange_width_mm": effective_flange_width_mm,
                "volume_mm3": after_topo["volume"],
                "surface_area_mm2": after_topo["surface_area"],
                "center_of_mass_xyz_mm": after_topo["center_of_mass_xyz"],
                "orthographic_png_path": str(rendered_png),
                "orthographic_artifact_name": orthographic_artifact_name,
                "passed_preflight": bool(
                    after_topo["is_watertight"] and after_topo["is_winding_consistent"]
                ),
            }

        span.set_attribute("cad.after_watertight", bool(after_topo["is_watertight"]))
        span.set_attribute("cad.effective_flange_thickness_mm", effective_flange_thickness_mm)
        span.set_attribute("cad.repaired_volume_mm3", after_topo["volume"])
        log_structured_event(
            "cad_flange_reinforced",
            (
                f"Reinforced flange {base_flange_mm:.3f} mm -> {effective_flange_thickness_mm:.3f} mm "
                f"({validated.flange_reinforcement_factor:.2f}x) on {resolved_output.name}."
            ),
            agent_name="cad_geometry_specialist",
            payload={
                "source_stl_path": str(resolved_source),
                "reinforced_stl_path": str(resolved_output),
                "flange_reinforcement_factor": validated.flange_reinforcement_factor,
                "before_flange_thickness_mm": round(base_flange_mm, 4),
                "effective_flange_thickness_mm": effective_flange_thickness_mm,
                "after_watertight": bool(after_topo["is_watertight"]),
                "repaired_volume_mm3": after_topo["volume"],
            },
        )
        return result


@functools.wraps(reinforce_stl_flange)
async def reinforce_stl_flange_adk(
    source_stl_path: Annotated[
        str,
        Field(
            min_length=5,
            max_length=512,
            description=(
                "Path to an existing watertight 1:1 millimeter STL mesh inside "
                "`assets/` or `outputs/`."
            ),
        ),
    ],
    output_stl_filename: Annotated[
        str,
        Field(
            min_length=5,
            max_length=128,
            description=(
                "Filename (written inside `outputs/`) for the flange-reinforced "
                "1:1 mm STL candidate."
            ),
        ),
    ] = "bracket_reinforced_mm.stl",
    flange_reinforcement_factor: Annotated[
        float,
        Field(
            gt=1.0,
            le=2.5,
            description=(
                "Structural flange wall thickening multiplier strictly in (1.0, 2.5] "
                "(e.g., 1.45 for PA66-GF30 polymer DFM)."
            ),
        ),
    ] = 1.45,
    tool_context: ToolContext | None = None,
) -> dict[str, Any]:
    result = await asyncio.to_thread(
        reinforce_stl_flange,
        source_stl_path=source_stl_path,
        output_stl_filename=output_stl_filename,
        flange_reinforcement_factor=flange_reinforcement_factor,
        tool_context=tool_context,
    )
    await save_orthographic_artifact_if_present(
        result=result,
        tool_context=tool_context,
        agent_name="cad_geometry_specialist",
    )
    return sanitize_tool_result_for_llm(result)
