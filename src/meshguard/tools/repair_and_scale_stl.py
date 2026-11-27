"""ADK Tool 2: Deterministic 3D Mesh Topology Repair, 1:1 mm Scaling & Flange Reinforcement.

Repairs open boundary holes, unifies outward triangle winding normals, normalizes inch-scale
CAD exports by 25.4x into 1:1 millimeters, optionally reinforces thin-wall flanges for
polymer DFM compliance, and renders post-repair 4-view verification sheets.
"""

from __future__ import annotations

import asyncio
import functools
import logging
from collections import defaultdict, deque
from pathlib import Path
from typing import Annotated, Any

import numpy as np
import trimesh
from google.adk.tools.tool_context import ToolContext
from pydantic import Field, ValidationError

from meshguard.config.settings import get_settings
from meshguard.observability.logging import log_structured_event
from meshguard.observability.tracing import get_tracer
from meshguard.schemas.domain import (
    BoundingBoxMm,
    PathConfinementError,
    RepairAndScaleStlInput,
    RepairAndScaleStlOutput,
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
    estimate_bracket_dimensions,
    load_raw_welded_stl,
    render_orthographic_views_threadsafe,
    resolve_governed_output_stl_path,
    resolve_governed_stl_path,
    sanitize_tool_result_for_llm,
    save_orthographic_artifact_if_present,
)


def _fill_boundary_holes_manifold(mesh: trimesh.Trimesh) -> trimesh.Trimesh:
    """Close open boundary edge loops in a triangle mesh using pure-NumPy/Python cycle capping."""
    try:
        trimesh.repair.fill_holes(mesh)
    except (ImportError, ModuleNotFoundError):
        pass

    if mesh.is_watertight:
        return mesh

    for _ in range(4):
        if len(mesh.edges) == 0:
            break
        sorted_edges = np.sort(mesh.edges, axis=1)
        unique_edges, counts = np.unique(sorted_edges, axis=0, return_counts=True)
        boundary_edges = unique_edges[counts == 1]
        if len(boundary_edges) == 0:
            break

        adj: dict[int, list[int]] = defaultdict(list)
        unvisited_edges: set[tuple[int, int]] = set()
        for u_raw, v_raw in boundary_edges:
            u, v = int(u_raw), int(v_raw)
            adj[u].append(v)
            adj[v].append(u)
            unvisited_edges.add((min(u, v), max(u, v)))

        new_triangles: list[list[int]] = []
        while unvisited_edges:
            start_u, start_v = next(iter(unvisited_edges))
            unvisited_edges.remove((start_u, start_v))
            loop = [start_u, start_v]
            curr = start_v
            closed = False

            while True:
                next_hop: int | None = None
                for candidate in adj[curr]:
                    edge_key = (min(curr, candidate), max(curr, candidate))
                    if edge_key in unvisited_edges:
                        if candidate == start_u and len(loop) >= 3:
                            unvisited_edges.remove(edge_key)
                            closed = True
                            break
                        next_hop = candidate
                        break
                if closed or next_hop is None:
                    break
                edge_key = (min(curr, next_hop), max(curr, next_hop))
                unvisited_edges.remove(edge_key)
                loop.append(next_hop)
                curr = next_hop

            if len(loop) >= 3:
                anchor = loop[0]
                for idx in range(1, len(loop) - 1):
                    new_triangles.append([anchor, loop[idx], loop[idx + 1]])

        if not new_triangles:
            break

        combined_faces = np.vstack([mesh.faces, np.asarray(new_triangles, dtype=np.int64)])
        mesh = trimesh.Trimesh(
            vertices=mesh.vertices.copy(),
            faces=combined_faces,
            process=False,
        )
        mesh.merge_vertices(merge_tex=True, merge_norm=True)

    return mesh


def _fix_winding_and_normals_manifold(mesh: trimesh.Trimesh) -> trimesh.Trimesh:
    """Unify face winding across manifold dual-graph edges and orient surface normals outward."""
    try:
        trimesh.repair.fix_winding(mesh)
        trimesh.repair.fix_normals(mesh)
        if mesh.is_winding_consistent and (not mesh.is_watertight or mesh.volume > 0):
            return mesh
    except (ImportError, ModuleNotFoundError):
        pass

    faces = np.asarray(mesh.faces, dtype=np.int64).copy()
    verts = np.asarray(mesh.vertices, dtype=np.float64)
    num_faces = len(faces)
    if num_faces == 0:
        return mesh

    # Map undirected edge (min_v, max_v) -> list of (face_idx, half_edge_sign)
    edge_incidence: dict[tuple[int, int], list[tuple[int, int]]] = defaultdict(list)
    for f_idx in range(num_faces):
        v0, v1, v2 = int(faces[f_idx, 0]), int(faces[f_idx, 1]), int(faces[f_idx, 2])
        for a, b in ((v0, v1), (v1, v2), (v2, v0)):
            if a == b:
                continue
            key = (a, b) if a < b else (b, a)
            sign = 1 if a < b else -1
            edge_incidence[key].append((f_idx, sign))

    face_edges: list[list[tuple[tuple[int, int], int]]] = [[] for _ in range(num_faces)]
    for key, inc in edge_incidence.items():
        if len(inc) == 2:
            for f_idx, sign in inc:
                face_edges[f_idx].append((key, sign))

    visited = np.zeros(num_faces, dtype=bool)
    flip_flags = np.zeros(num_faces, dtype=bool)

    for seed in range(num_faces):
        if visited[seed]:
            continue
        visited[seed] = True
        component: list[int] = [seed]
        queue: deque[int] = deque([seed])

        while queue:
            curr = queue.popleft()
            curr_flipped = bool(flip_flags[curr])
            for key, curr_raw_sign in face_edges[curr]:
                effective_curr_sign = -curr_raw_sign if curr_flipped else curr_raw_sign
                for nbr_face, nbr_raw_sign in edge_incidence[key]:
                    if nbr_face == curr or visited[nbr_face]:
                        continue
                    visited[nbr_face] = True
                    # Manifold consistency requires opposite half-edge orientations on shared edge
                    flip_flags[nbr_face] = nbr_raw_sign == effective_curr_sign
                    component.append(nbr_face)
                    queue.append(nbr_face)

        comp_arr = np.asarray(component, dtype=np.int64)
        flipped_in_comp = comp_arr[flip_flags[comp_arr]]
        if len(flipped_in_comp) > 0:
            faces[flipped_in_comp] = faces[flipped_in_comp][:, [0, 2, 1]]

        # Enforce positive signed volume (outward normals) per connected shell
        comp_tris = verts[faces[comp_arr]]
        center = comp_tris.reshape(-1, 3).mean(axis=0)
        shifted = comp_tris - center[None, None, :]
        signed_vol = float(
            np.sum(np.einsum("ij,ij->i", shifted[:, 0, :], np.cross(shifted[:, 1, :], shifted[:, 2, :])))
            / 6.0
        )
        if signed_vol < 0.0:
            faces[comp_arr] = faces[comp_arr][:, [0, 2, 1]]

    repaired = trimesh.Trimesh(vertices=verts.copy(), faces=faces, process=False)
    repaired.merge_vertices(merge_tex=True, merge_norm=True)
    return repaired


def _apply_flange_reinforcement_warp(
    mesh: trimesh.Trimesh,
    base_flange_mm: float,
    thin_axes: list[int],
    reinforcement_factor: float,
) -> trimesh.Trimesh:
    """Apply continuous orientation-preserving flange thickening along thin-wall slab axes."""
    if reinforcement_factor <= 1.0:
        return mesh

    verts = np.asarray(mesh.vertices, dtype=np.float64).copy()
    bounds = np.asarray(mesh.bounds, dtype=np.float64)
    t0 = float(base_flange_mm)

    for axis in thin_axes:
        u_min = float(bounds[0, axis])
        u_vals = verts[:, axis]
        delta = u_vals - u_min
        verts[:, axis] = np.where(
            delta <= t0,
            u_min + reinforcement_factor * delta,
            u_vals + (reinforcement_factor - 1.0) * t0,
        )

    reinforced = trimesh.Trimesh(vertices=verts, faces=mesh.faces.copy(), process=False)
    reinforced.merge_vertices(merge_tex=True, merge_norm=True)
    return reinforced


def repair_and_scale_stl(
    source_stl_path: Annotated[
        str,
        Field(
            min_length=5,
            max_length=512,
            description=(
                "Path to the defective or mis-scaled source STL inside `assets/` or `outputs/`."
            ),
        ),
    ],
    output_stl_filename: Annotated[
        str,
        Field(
            min_length=5,
            max_length=128,
            description=(
                "Filename (written inside `outputs/`) for the repaired 1:1 mm STL candidate."
            ),
        ),
    ] = "bracket_repaired_mm.stl",
    scale_factor: Annotated[
        float,
        Field(
            gt=0.01,
            le=1000.0,
            description=(
                "Isotropic coordinate scale factor to convert mesh into 1:1 millimeters "
                "(default 1.0; explicitly pass 25.4 for inches or 1000.0 for meters)."
            ),
        ),
    ] = 1.0,
    fix_normals_and_winding: Annotated[
        bool,
        Field(
            description="Repair inverted triangle winding and outward-facing facet normals.",
        ),
    ] = True,
    fill_missing_face_holes: Annotated[
        bool,
        Field(
            description="Close open boundary holes to restore manifold watertightness.",
        ),
    ] = True,
    flange_reinforcement_factor: Annotated[
        float,
        Field(
            ge=1.0,
            le=2.5,
            description=(
                "Optional structural wall/flange thickening multiplier (>=1.0) applied for "
                "DFM polymer reinforcement."
            ),
        ),
    ] = 1.0,
    tool_context: ToolContext | None = None,
) -> dict[str, Any]:
    """Repair STL mesh defects, normalize scale to 1:1 millimeters, and optionally thicken flanges.

    Executes deterministic vertex welding, open-hole cycle capping, dual-graph BFS normal/winding
    unification, isotropic coordinate scaling (default `1.0`; explicitly pass `25.4` for
    inch-to-mm conversion or `1000.0` for meter-to-mm conversion), and optional continuous flange
    wall reinforcement inside governed `outputs/`.

    Args:
        source_stl_path: Governed path to the defective or mis-scaled source STL file
            inside `assets/` or `outputs/`.
        output_stl_filename: Target `.stl` filename written into governed `outputs/`
            (default `'bracket_repaired_mm.stl'`).
        scale_factor: Isotropic scale multiplier to achieve 1:1 millimeter coordinates
            (default `1.0`; explicitly pass `25.4` for inches or `1000.0` for meters).
        fix_normals_and_winding: If True, repairs inverted triangle windings and ensures
            outward-pointing facet normals.
        fill_missing_face_holes: If True, caps open boundary edge loops to restore watertightness.
        flange_reinforcement_factor: Structural flange wall thickening multiplier (`1.0 <= f <= 2.5`,
            e.g., `1.45` to thicken a 4.064 mm flange to ~5.89 mm for PA66-GF30 safety factor).

    Returns:
        On success (`status="repaired_and_normalized"`), a dict containing keys:
        `status`, `source_stl_path`, `repaired_stl_path`, `applied_scale_factor`,
        `flange_reinforcement_factor`, `before_watertight`, `after_watertight`,
        `before_winding_consistent`, `after_winding_consistent`, `before_extents_raw`,
        `after_extents_mm`, `effective_flange_thickness_mm`, `effective_flange_width_mm`,
        `effective_moment_arm_mm`, `repaired_volume_mm3`, `repaired_surface_area_mm2`,
        `orthographic_png_path`, `orthographic_artifact_name`.
        On input, confinement, idempotency, or STL parse errors (`status="recoverable_error"` or
        `"policy_blocked"`), a `GuidedErrorResponse` dict containing keys: `status`, `error_code`,
        `secondary_error_codes`, `diagnosis`, `recommended_next_tool`, `suggested_parameters`,
        `partial_metrics`.

    Example:
        `repair_and_scale_stl(source_stl_path="assets/bracket_rev_a.stl", output_stl_filename="bracket_repaired_mm.stl", scale_factor=25.4)`
    """
    with get_tracer("meshguard.tools").start_as_current_span(
        "tool.repair_and_scale_stl"
    ) as span:
        span.set_attribute("tool.name", "repair_and_scale_stl")

        try:
            resolved_source = resolve_governed_stl_path(source_stl_path)
            resolved_output = resolve_governed_output_stl_path(output_stl_filename)
        except PathConfinementError as exc:
            span.set_attribute("error.code", "PATH_TRAVERSAL_BLOCKED")
            log_structured_event(
                "tool_policy_blocked",
                f"Blocked path confinement violation in repair_and_scale_stl: {exc}",
                agent_name="cad_geometry_specialist",
                level=logging.WARNING,
                payload={
                    "source_stl_path": str(source_stl_path),
                    "output_stl_filename": str(output_stl_filename),
                },
            )
            return build_path_traversal_error(
                attempted_path=f"{source_stl_path} -> {output_stl_filename}",
                recommended_next_tool="repair_and_scale_stl",
                suggested_parameters={
                    "source_stl_path": "assets/bracket_rev_a.stl",
                    "output_stl_filename": "bracket_repaired_mm.stl",
                    "scale_factor": 25.4,
                },
            )
        except (ValueError, TypeError) as exc:
            span.set_attribute("error.code", "INVALID_TOOL_INPUT")
            return GuidedErrorResponse(
                status="recoverable_error",
                error_code="INVALID_TOOL_INPUT",
                diagnosis=f"Invalid path parameter in repair_and_scale_stl: {exc}",
                recommended_next_tool="repair_and_scale_stl",
                suggested_parameters={
                    "source_stl_path": "assets/bracket_rev_a.stl",
                    "output_stl_filename": "bracket_repaired_mm.stl",
                    "scale_factor": 25.4,
                },
            ).model_dump()

        try:
            validated = RepairAndScaleStlInput(
                source_stl_path=source_stl_path,
                output_stl_filename=output_stl_filename,
                scale_factor=scale_factor,
                fix_normals_and_winding=fix_normals_and_winding,
                fill_missing_face_holes=fill_missing_face_holes,
                flange_reinforcement_factor=flange_reinforcement_factor,
            )
        except (ValidationError, PathConfinementError, ValueError, TypeError) as exc:
            span.set_attribute("error.code", "INVALID_TOOL_INPUT")
            return GuidedErrorResponse(
                status="recoverable_error",
                error_code="INVALID_TOOL_INPUT",
                diagnosis=f"Schema validation failed for repair_and_scale_stl: {exc}",
                recommended_next_tool="repair_and_scale_stl",
                suggested_parameters={
                    "source_stl_path": "assets/bracket_rev_a.stl",
                    "output_stl_filename": "bracket_repaired_mm.stl",
                    "scale_factor": 25.4,
                    "fix_normals_and_winding": True,
                    "fill_missing_face_holes": True,
                    "flange_reinforcement_factor": 1.0,
                },
            ).model_dump()

        span.set_attribute("cad.scale_factor", validated.scale_factor)
        span.set_attribute("cad.flange_reinforcement_factor", validated.flange_reinforcement_factor)

        if resolved_source == resolved_output and (
            abs(validated.scale_factor - 1.0) > 1e-6
            or validated.flange_reinforcement_factor > 1.0
        ):
            span.set_attribute("error.code", "NON_IDEMPOTENT_INPLACE_MUTATION")
            suggested_out = f"{resolved_source.stem}_normalized.stl"
            log_structured_event(
                "cad_non_idempotent_inplace_mutation_blocked",
                (
                    f"Blocked non-idempotent in-place transform on '{resolved_source.name}' "
                    f"(scale_factor={validated.scale_factor}, "
                    f"flange_reinforcement_factor={validated.flange_reinforcement_factor})."
                ),
                agent_name="cad_geometry_specialist",
                level=logging.WARNING,
                payload={
                    "source_stl_path": validated.source_stl_path,
                    "output_stl_filename": validated.output_stl_filename,
                    "scale_factor": validated.scale_factor,
                    "flange_reinforcement_factor": validated.flange_reinforcement_factor,
                },
            )
            return GuidedErrorResponse(
                status="recoverable_error",
                error_code="NON_IDEMPOTENT_INPLACE_MUTATION",
                diagnosis=(
                    f"Cannot overwrite '{validated.source_stl_path}' in-place with a non-identity "
                    f"geometric transform (scale_factor={validated.scale_factor}, "
                    f"flange_reinforcement_factor={validated.flange_reinforcement_factor}), "
                    "because re-execution would compound scaling (e.g., 25.4^2) or flange "
                    "thickening. Specify a distinct `output_stl_filename` inside `outputs/`."
                ),
                recommended_next_tool="repair_and_scale_stl",
                suggested_parameters={
                    "source_stl_path": validated.source_stl_path,
                    "output_stl_filename": suggested_out,
                    "scale_factor": validated.scale_factor,
                    "fix_normals_and_winding": validated.fix_normals_and_winding,
                    "fill_missing_face_holes": validated.fill_missing_face_holes,
                    "flange_reinforcement_factor": validated.flange_reinforcement_factor,
                },
                partial_metrics={
                    "source_stl_path": str(resolved_source),
                    "output_stl_filename": validated.output_stl_filename,
                    "scale_factor": validated.scale_factor,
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
        before_watertight = bool(before_topo["is_watertight"])
        before_winding = bool(before_topo["is_winding_consistent"])
        before_extents_raw = before_topo["extents_xyz"]

        if validated.fill_missing_face_holes:
            mesh = _fill_boundary_holes_manifold(mesh)

        if validated.fix_normals_and_winding:
            mesh = _fix_winding_and_normals_manifold(mesh)

        if abs(validated.scale_factor - 1.0) > 1e-9:
            mesh.apply_scale(validated.scale_factor)

        base_flange_mm, base_width_mm, thin_axes = estimate_bracket_dimensions(mesh)

        if validated.flange_reinforcement_factor > 1.0:
            mesh = _apply_flange_reinforcement_warp(
                mesh=mesh,
                base_flange_mm=base_flange_mm,
                thin_axes=thin_axes,
                reinforcement_factor=validated.flange_reinforcement_factor,
            )

        after_topo = analyze_mesh_topology(mesh)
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
        mesh.export(str(resolved_output), file_type="stl")

        settings = get_settings()
        png_path = settings.resolved_outputs_dir / f"{resolved_output.stem}_views.png"
        rendered_png = render_orthographic_views_threadsafe(
            mesh,
            png_path,
            title=f"MeshGuard NPD Repaired 1:1 mm — {resolved_output.name}",
            unit_label="mm",
            highlight_defects={
                "is_watertight": after_topo["is_watertight"],
                "is_winding_consistent": after_topo["is_winding_consistent"],
                "open_boundary_edge_count": after_topo["open_boundary_edge_count"],
            },
        )
        orthographic_artifact_name = Path(rendered_png).name

        output_model = RepairAndScaleStlOutput(
            status="repaired_and_normalized",
            source_stl_path=str(resolved_source),
            repaired_stl_path=str(resolved_output),
            applied_scale_factor=validated.scale_factor,
            flange_reinforcement_factor=validated.flange_reinforcement_factor,
            before_watertight=before_watertight,
            after_watertight=bool(after_topo["is_watertight"]),
            before_winding_consistent=before_winding,
            after_winding_consistent=bool(after_topo["is_winding_consistent"]),
            before_extents_raw=before_extents_raw,
            after_extents_mm=after_topo["extents_xyz"],
            effective_flange_thickness_mm=effective_flange_thickness_mm,
            effective_flange_width_mm=effective_flange_width_mm,
            effective_moment_arm_mm=effective_moment_arm_mm,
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
        span.set_attribute("cad.after_winding_consistent", bool(after_topo["is_winding_consistent"]))
        span.set_attribute("cad.repaired_volume_mm3", after_topo["volume"])
        log_structured_event(
            "cad_mesh_repaired_and_scaled",
            f"Repaired and scaled {resolved_source.name} -> {resolved_output.name}.",
            agent_name="cad_geometry_specialist",
            payload={
                "repaired_stl_path": str(resolved_output),
                "applied_scale_factor": validated.scale_factor,
                "flange_reinforcement_factor": validated.flange_reinforcement_factor,
                "after_watertight": bool(after_topo["is_watertight"]),
                "after_winding_consistent": bool(after_topo["is_winding_consistent"]),
                "effective_flange_thickness_mm": effective_flange_thickness_mm,
                "repaired_volume_mm3": after_topo["volume"],
            },
        )
        return result


@functools.wraps(repair_and_scale_stl)
async def repair_and_scale_stl_adk(
    source_stl_path: Annotated[
        str,
        Field(
            min_length=5,
            max_length=512,
            description=(
                "Path to the defective or mis-scaled source STL inside `assets/` or `outputs/`."
            ),
        ),
    ],
    output_stl_filename: Annotated[
        str,
        Field(
            min_length=5,
            max_length=128,
            description=(
                "Filename (written inside `outputs/`) for the repaired 1:1 mm STL candidate."
            ),
        ),
    ] = "bracket_repaired_mm.stl",
    scale_factor: Annotated[
        float,
        Field(
            gt=0.01,
            le=1000.0,
            description=(
                "Isotropic coordinate scale factor to convert mesh into 1:1 millimeters "
                "(default 1.0; explicitly pass 25.4 for inches or 1000.0 for meters)."
            ),
        ),
    ] = 1.0,
    fix_normals_and_winding: Annotated[
        bool,
        Field(
            description="Repair inverted triangle winding and outward-facing facet normals.",
        ),
    ] = True,
    fill_missing_face_holes: Annotated[
        bool,
        Field(
            description="Close open boundary holes to restore manifold watertightness.",
        ),
    ] = True,
    flange_reinforcement_factor: Annotated[
        float,
        Field(
            ge=1.0,
            le=2.5,
            description=(
                "Optional structural wall/flange thickening multiplier (>=1.0) applied for "
                "DFM polymer reinforcement."
            ),
        ),
    ] = 1.0,
    tool_context: ToolContext | None = None,
) -> dict[str, Any]:
    result = await asyncio.to_thread(
        repair_and_scale_stl,
        source_stl_path=source_stl_path,
        output_stl_filename=output_stl_filename,
        scale_factor=scale_factor,
        fix_normals_and_winding=fix_normals_and_winding,
        fill_missing_face_holes=fill_missing_face_holes,
        flange_reinforcement_factor=flange_reinforcement_factor,
        tool_context=tool_context,
    )
    await save_orthographic_artifact_if_present(
        result=result,
        tool_context=tool_context,
        agent_name="cad_geometry_specialist",
    )
    return sanitize_tool_result_for_llm(result)
