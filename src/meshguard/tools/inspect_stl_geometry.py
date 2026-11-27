"""ADK Tool 1: 3D STL CAD Topology, Unit-Scale Anomaly & Multimodal Pre-Flight Gatekeeper.

Inspects raw STL triangle meshes strictly within governed `assets/` and `outputs/`
directories, detecting 25.4x inch-scale anomalies, open boundary holes, inverted
winding normals, and non-manifold edges while rendering a 4-view projection sheet.
"""

from __future__ import annotations

import asyncio
import functools
import inspect
import logging
import re
import threading
from pathlib import Path
from typing import Annotated, Any

import numpy as np
import trimesh
from google.adk.tools.tool_context import ToolContext
from google.genai import types
from pydantic import Field, ValidationError

from meshguard.config.settings import get_settings
from meshguard.observability.logging import log_structured_event
from meshguard.observability.tracing import get_tracer
from meshguard.schemas.domain import (
    BoundingBoxMm,
    InspectStlInput,
    InspectStlOutput,
    PathConfinementError,
)
from meshguard.schemas.errors import GuidedErrorResponse
from meshguard.schemas.state_keys import (
    LATEST_GEOMETRY_REPORT,
    LATEST_ORTHOGRAPHIC_ARTIFACT,
)
from meshguard.tools.render_views import render_stl_orthographic_views

_MATPLOTLIB_RENDER_LOCK = threading.Lock()
_HOST_GOVERNED_PATH_RE = re.compile(r"(?:/[^\s'\",;:()\[\]{}<>]+)+/(assets|outputs)/")


def resolve_governed_stl_path(raw_path: str) -> Path:
    """Resolve an input STL path strictly within `resolved_assets_dir` or `resolved_outputs_dir`.

    Supports:
    - Relative `'assets/<name>.stl'` or `'outputs/<name>.stl'`
    - Bare filename `'<name>.stl'` (prefers `assets/` if existing, else `outputs/` if existing)
    - Absolute paths ONLY when `.is_relative_to(resolved_assets_dir)` or `.is_relative_to(resolved_outputs_dir)`

    Raises:
        PathConfinementError: On `'..'`, null bytes, symlink escapes, or paths outside governed dirs.
    """
    cleaned = raw_path.strip() if isinstance(raw_path, str) else ""
    if not cleaned:
        raise ValueError("STL path must not be empty.")
    if "\x00" in cleaned:
        raise PathConfinementError("Null byte detected in STL path.")

    candidate = Path(cleaned)
    if ".." in candidate.parts:
        raise PathConfinementError(
            f"Path traversal token '..' is prohibited in governed NPD path: '{cleaned}'."
        )

    settings = get_settings()
    assets_dir = settings.resolved_assets_dir
    outputs_dir = settings.resolved_outputs_dir

    if candidate.is_absolute():
        resolved = candidate.resolve()
        if resolved.is_relative_to(assets_dir) or resolved.is_relative_to(outputs_dir):
            return resolved
        raise PathConfinementError(
            f"Path '{cleaned}' escapes governed 'assets/' and 'outputs/' workspace confinement."
        )

    parts = candidate.parts
    if parts[0] == "assets":
        if len(parts) < 2:
            raise PathConfinementError("Incomplete path 'assets' without STL filename.")
        resolved = (assets_dir / Path(*parts[1:])).resolve()
        if not resolved.is_relative_to(assets_dir):
            raise PathConfinementError(f"Resolved path '{resolved}' escapes governed assets_dir.")
        return resolved

    if parts[0] == "outputs":
        if len(parts) < 2:
            raise PathConfinementError("Incomplete path 'outputs' without STL filename.")
        resolved = (outputs_dir / Path(*parts[1:])).resolve()
        if not resolved.is_relative_to(outputs_dir):
            raise PathConfinementError(f"Resolved path '{resolved}' escapes governed outputs_dir.")
        return resolved

    if len(parts) == 1:
        in_assets = (assets_dir / candidate).resolve()
        in_outputs = (outputs_dir / candidate).resolve()
        if not in_assets.is_relative_to(assets_dir) or not in_outputs.is_relative_to(outputs_dir):
            raise PathConfinementError(f"Filename '{cleaned}' escapes governed directories.")
        if in_assets.is_file():
            return in_assets
        if in_outputs.is_file():
            return in_outputs
        return in_assets

    raise PathConfinementError(
        f"Relative path '{cleaned}' must reside inside governed 'assets/' or 'outputs/' directories."
    )


def resolve_governed_output_stl_path(raw_filename: str) -> Path:
    """Resolve an output STL filename strictly inside `settings.resolved_outputs_dir`."""
    cleaned = raw_filename.strip() if isinstance(raw_filename, str) else ""
    if not cleaned:
        raise ValueError("Output STL filename must not be empty.")
    if "\x00" in cleaned:
        raise PathConfinementError("Null byte detected in output STL path.")

    candidate = Path(cleaned)
    if ".." in candidate.parts:
        raise PathConfinementError(
            f"Path traversal token '..' is prohibited in output STL path: '{cleaned}'."
        )

    settings = get_settings()
    outputs_dir = settings.resolved_outputs_dir

    if candidate.is_absolute():
        resolved = candidate.resolve()
        if not resolved.is_relative_to(outputs_dir):
            raise PathConfinementError(
                f"Output path '{cleaned}' must reside strictly inside governed 'outputs/' directory."
            )
        return resolved

    parts = candidate.parts
    if parts[0] == "outputs":
        if len(parts) < 2:
            raise PathConfinementError("Incomplete output path 'outputs'.")
        resolved = (outputs_dir / Path(*parts[1:])).resolve()
    elif len(parts) == 1:
        resolved = (outputs_dir / candidate).resolve()
    else:
        raise PathConfinementError(
            f"Output path '{cleaned}' must target governed 'outputs/' directory."
        )

    if not resolved.is_relative_to(outputs_dir):
        raise PathConfinementError(f"Output path '{resolved}' escapes governed outputs_dir.")
    return resolved


def build_path_traversal_error(
    attempted_path: str,
    recommended_next_tool: str,
    suggested_parameters: dict[str, Any],
) -> dict[str, Any]:
    """Build standardized `PATH_TRAVERSAL_BLOCKED` GuidedErrorResponse dictionary."""
    return GuidedErrorResponse(
        status="policy_blocked",
        error_code="PATH_TRAVERSAL_BLOCKED",
        secondary_error_codes=[],
        diagnosis=(
            f"Security confinement blocked path '{attempted_path}'. All MeshGuard NPD CAD "
            "operations are strictly confined to governed 'assets/' and 'outputs/' directories."
        ),
        recommended_next_tool=recommended_next_tool,
        suggested_parameters=suggested_parameters,
        partial_metrics={"blocked_path": attempted_path},
    ).model_dump()


def render_orthographic_views_threadsafe(
    mesh: trimesh.Trimesh,
    output_png_path: Path,
    *,
    title: str,
    unit_label: str = "mm",
    highlight_defects: dict[str, Any] | None = None,
) -> Path:
    """Serialize Matplotlib `pyplot` rendering across worker threads safely."""
    with _MATPLOTLIB_RENDER_LOCK:
        return render_stl_orthographic_views(
            mesh,
            output_png_path,
            title=title,
            unit_label=unit_label,
            highlight_defects=highlight_defects,
        )


def to_governed_relative_path(raw_path: str | Path | None) -> str | None:
    """Normalize a host filesystem path under governed workspace roots to `assets/...` or `outputs/...`."""
    if raw_path is None:
        return None
    text = str(raw_path).strip()
    if not text:
        return text

    settings = get_settings()
    outputs_dir = settings.resolved_outputs_dir
    assets_dir = settings.resolved_assets_dir
    uploads_dir = settings.resolved_uploads_dir
    repo_root = settings.repo_root

    candidate = Path(text)
    if candidate.is_absolute():
        try:
            resolved = candidate.resolve()
        except OSError:
            resolved = candidate
        if resolved.is_relative_to(outputs_dir):
            rel = resolved.relative_to(outputs_dir).as_posix()
            return f"outputs/{rel}" if rel != "." else "outputs"
        if resolved.is_relative_to(assets_dir):
            rel = resolved.relative_to(assets_dir).as_posix()
            return f"assets/{rel}" if rel != "." else "assets"
        if uploads_dir != assets_dir and resolved.is_relative_to(uploads_dir):
            rel = resolved.relative_to(uploads_dir).as_posix()
            return f"uploads/{rel}" if rel != "." else "uploads"
        if resolved.is_relative_to(repo_root):
            return resolved.relative_to(repo_root).as_posix()

    return _HOST_GOVERNED_PATH_RE.sub(r"\1/", text)


def _sanitize_text_for_llm(text: str) -> str:
    """Strip host workspace prefixes from standalone paths and prose without altering non-host text."""
    if not text:
        return text
    if text.startswith("/") and not any(ch in text for ch in (" ", "\n", "\t")):
        normalized = to_governed_relative_path(text)
        return normalized if normalized is not None else text

    settings = get_settings()
    outputs_str = str(settings.resolved_outputs_dir)
    assets_str = str(settings.resolved_assets_dir)
    uploads_str = str(settings.resolved_uploads_dir)
    repo_str = str(settings.repo_root)

    cleaned = text
    for prefix, replacement in (
        (f"{outputs_str}/", "outputs/"),
        (f"{assets_str}/", "assets/"),
        (outputs_str, "outputs"),
        (assets_str, "assets"),
    ):
        if prefix and prefix in cleaned:
            cleaned = cleaned.replace(prefix, replacement)
    if uploads_str != assets_str:
        cleaned = cleaned.replace(f"{uploads_str}/", "uploads/").replace(uploads_str, "uploads")
    if repo_str:
        cleaned = cleaned.replace(f"{repo_str}/", "")
    return _HOST_GOVERNED_PATH_RE.sub(r"\1/", cleaned)


def sanitize_tool_result_for_llm(payload: Any) -> Any:
    """Return a non-mutating copy of a tool result with host paths normalized for Gemini prose."""
    if isinstance(payload, dict):
        return {k: sanitize_tool_result_for_llm(v) for k, v in payload.items()}
    if isinstance(payload, list):
        return [sanitize_tool_result_for_llm(v) for v in payload]
    if isinstance(payload, tuple):
        return tuple(sanitize_tool_result_for_llm(v) for v in payload)
    if isinstance(payload, Path):
        return to_governed_relative_path(payload)
    if isinstance(payload, str):
        return _sanitize_text_for_llm(payload)
    return payload


async def save_orthographic_artifact_if_present(
    result: dict[str, Any],
    tool_context: ToolContext | None,
    *,
    agent_name: str = "cad_geometry_specialist",
) -> str | None:
    """Persist a rendered 4-view orthographic PNG into ADK's multimodal ArtifactService."""
    if not isinstance(result, dict):
        return None

    partial = result.get("partial_metrics") if isinstance(result.get("partial_metrics"), dict) else {}
    raw_png = result.get("orthographic_png_path") or partial.get("orthographic_png_path")
    artifact_name = (
        result.get("orthographic_artifact_name") or partial.get("orthographic_artifact_name")
    )
    if not raw_png:
        return None

    png_file = Path(str(raw_png))
    if not artifact_name:
        artifact_name = png_file.name
    artifact_name_str = str(artifact_name)

    if tool_context is None:
        return None

    state = getattr(tool_context, "state", None)
    if state is not None:
        try:
            state[LATEST_ORTHOGRAPHIC_ARTIFACT] = artifact_name_str
        except Exception:
            pass

    save_fn = getattr(tool_context, "save_artifact", None)
    if not callable(save_fn) or not png_file.is_file():
        return None

    try:
        png_bytes = await asyncio.to_thread(png_file.read_bytes)
        saved = save_fn(
            filename=artifact_name_str,
            artifact=types.Part.from_bytes(data=png_bytes, mime_type="image/png"),
        )
        version = await saved if inspect.isawaitable(saved) else saved
        log_structured_event(
            "cad_orthographic_artifact_saved",
            f"Saved 4-view orthographic PNG artifact '{artifact_name_str}' to ADK artifact store.",
            agent_name=agent_name,
            payload={
                "artifact_name": artifact_name_str,
                "artifact_version": version,
                "byte_length": len(png_bytes),
                "mime_type": "image/png",
            },
        )
        return artifact_name_str
    except Exception as exc:
        log_structured_event(
            "cad_orthographic_artifact_save_skipped",
            f"Skipped ADK artifact persistence for '{artifact_name_str}': {exc}",
            agent_name=agent_name,
            level=logging.WARNING,
            payload={"artifact_name": artifact_name_str, "reason": str(exc)},
        )
        return None


def load_raw_welded_stl(resolved_path: Path) -> trimesh.Trimesh:
    """Load STL with `process=False` and merge coincident vertex coordinates only.

    STL files store disconnected per-triangle vertex coordinates on disk. Loading with
    `process=False` prevents silent face deletion or normal alteration, while
    `merge_vertices(merge_tex=True, merge_norm=True)` reconstructs the exact edge-sharing
    graph so open boundary holes, non-manifold edges, and flipped face windings are
    preserved and accurately detected.
    """
    loaded = trimesh.load_mesh(resolved_path, file_type="stl", process=False)
    if isinstance(loaded, trimesh.Scene):
        mesh = loaded.dump(concatenate=True)
    else:
        mesh = loaded
    if len(mesh.vertices) > 0 and len(mesh.faces) > 0:
        mesh.merge_vertices(merge_tex=True, merge_norm=True)
    return mesh


def _compute_safe_volume_and_com(mesh: trimesh.Trimesh) -> tuple[float, tuple[float, float, float]]:
    """Compute positive mesh volume and center of mass with pure-NumPy open-mesh fallback."""
    if mesh.is_watertight:
        vol = float(abs(mesh.volume))
        if vol > 1e-9:
            com = tuple(round(float(c), 4) for c in mesh.center_mass)
            return round(vol, 4), (com[0], com[1], com[2])

    # Origin-invariant signed tetrahedral divergence sum around bounding-box center
    triangles = np.asarray(mesh.triangles, dtype=np.float64)
    center = np.asarray(mesh.bounds, dtype=np.float64).mean(axis=0)
    shifted = triangles - center[None, None, :]
    v0 = shifted[:, 0, :]
    v1 = shifted[:, 1, :]
    v2 = shifted[:, 2, :]
    approx_vol = float(abs(np.sum(np.einsum("ij,ij->i", v0, np.cross(v1, v2))) / 6.0))
    if approx_vol <= 1e-9:
        extents = np.maximum(np.asarray(mesh.extents, dtype=np.float64), 1e-3)
        approx_vol = float(np.prod(extents) * 0.25)

    centroid = np.asarray(mesh.centroid, dtype=np.float64)
    com_fallback = (
        round(float(centroid[0]), 4),
        round(float(centroid[1]), 4),
        round(float(centroid[2]), 4),
    )
    return round(approx_vol, 4), com_fallback


def estimate_bracket_dimensions(mesh: trimesh.Trimesh) -> tuple[float, float, list[int]]:
    """Deterministically measure thin-wall flange thickness, transverse width, and thin axes.

    Inspects opposing axis-aligned planar face clusters (`-axis` outer datum vs `+axis`
    opposing flange top plane) weighted by surface area. Accurately extracts thin-wall
    slab thickness (~0.16 in raw / ~4.064 mm scaled) on L-brackets as well as flat plates.

    Returns:
        Tuple `(flange_thickness, flange_width, thin_slab_axes)`.
    """
    bounds = np.asarray(mesh.bounds, dtype=np.float64)
    extents = np.asarray(mesh.extents, dtype=np.float64)
    triangles = np.asarray(mesh.triangles, dtype=np.float64)

    v0 = triangles[:, 0, :]
    v1 = triangles[:, 1, :]
    v2 = triangles[:, 2, :]
    cross_vec = np.cross(v1 - v0, v2 - v0)
    double_areas = np.linalg.norm(cross_vec, axis=1)
    areas = 0.5 * double_areas
    normals = np.divide(cross_vec, np.maximum(double_areas[:, None], 1e-12))
    centroids = triangles.mean(axis=1)

    tol = max(float(np.max(extents)) * 1e-4, 1e-5)
    slab_thickness_by_axis: dict[int, float] = {}

    for axis in range(3):
        coord_min = float(bounds[0, axis])
        neg_mask = (normals[:, axis] < -0.9) & (np.abs(centroids[:, axis] - coord_min) <= 2.0 * tol)
        outer_back_area = float(np.sum(areas[neg_mask]))
        if outer_back_area <= 1e-9:
            continue

        pos_mask = (normals[:, axis] > 0.9) & ((centroids[:, axis] - coord_min) > 2.0 * tol)
        if not np.any(pos_mask):
            continue

        pos_deltas = centroids[pos_mask, axis] - coord_min
        pos_areas = areas[pos_mask]
        quantized = np.round(pos_deltas / tol) * tol
        unique_levels = np.unique(quantized)

        for level in np.sort(unique_levels):
            level_area = float(np.sum(pos_areas[np.abs(quantized - level) <= 1.5 * tol]))
            if level_area >= 0.25 * outer_back_area:
                slab_thickness_by_axis[axis] = float(level)
                break

    if slab_thickness_by_axis:
        flange_thickness = min(slab_thickness_by_axis.values())
        thin_axes = [
            ax
            for ax, val in sorted(slab_thickness_by_axis.items())
            if abs(val - flange_thickness) <= 0.08 * flange_thickness
        ]
    else:
        flange_thickness = max(float(np.min(extents)), 1e-4)
        thin_axes = [int(np.argmin(extents))]

    sorted_extents = sorted(float(x) for x in extents)
    flange_width = (
        sorted_extents[0]
        if sorted_extents[0] > 2.2 * flange_thickness
        else sorted_extents[1]
    )
    return round(flange_thickness, 4), round(flange_width, 4), thin_axes


def analyze_mesh_topology(mesh: trimesh.Trimesh) -> dict[str, Any]:
    """Compute comprehensive manifold, winding, edge-incidence, and dimensional metrics."""
    undirected_edges = np.sort(mesh.edges, axis=1)
    if len(undirected_edges) > 0:
        _, edge_counts = np.unique(undirected_edges, axis=0, return_counts=True)
        open_boundary_edges = int(np.sum(edge_counts == 1))
        non_manifold_edges = int(np.sum(edge_counts > 2))
    else:
        open_boundary_edges = 0
        non_manifold_edges = 0

    is_watertight = bool(mesh.is_watertight) and open_boundary_edges == 0 and non_manifold_edges == 0
    is_winding_consistent = bool(mesh.is_winding_consistent)

    extents = tuple(round(float(x), 4) for x in mesh.extents)
    min_corner = tuple(round(float(x), 4) for x in mesh.bounds[0])
    max_corner = tuple(round(float(x), 4) for x in mesh.bounds[1])
    volume_val, com_xyz = _compute_safe_volume_and_com(mesh)
    surface_area_val = round(max(float(mesh.area), 1e-6), 4)
    flange_thickness, flange_width, thin_axes = estimate_bracket_dimensions(mesh)

    return {
        "is_watertight": is_watertight,
        "is_winding_consistent": is_winding_consistent,
        "open_boundary_edge_count": open_boundary_edges,
        "non_manifold_edge_count": non_manifold_edges,
        "vertex_count": int(len(mesh.vertices)),
        "face_count": int(len(mesh.faces)),
        "extents_xyz": (extents[0], extents[1], extents[2]),
        "min_corner_xyz": (min_corner[0], min_corner[1], min_corner[2]),
        "max_corner_xyz": (max_corner[0], max_corner[1], max_corner[2]),
        "volume": volume_val,
        "surface_area": surface_area_val,
        "center_of_mass_xyz": com_xyz,
        "estimated_flange_thickness": flange_thickness,
        "estimated_flange_width": flange_width,
        "thin_axes": thin_axes,
    }


def detect_unit_scale_anomaly(
    extents_xyz: tuple[float, float, float],
    expected_min_dimension_mm: float = 15.0,
) -> dict[str, Any]:
    """Classify 1:1 mm World-Law unit-scale anomalies for raw CAD bounding boxes.

    - `0.0 < max_dim < 0.8`: authentic meter-scale export -> `UNIT_SCALE_METER_ANOMALY` (`1000.0x`)
    - `0.8 <= max_dim < expected_min_dimension_mm`: inch-scale export -> `UNIT_SCALE_INCH_ANOMALY` (`25.4x`)
    - `max_dim >= expected_min_dimension_mm`: compliant 1:1 millimeter coordinate system (`1.0x`)
    """
    max_dim = float(max(extents_xyz)) if extents_xyz else 0.0
    if 0.0 < max_dim < 0.8:
        return {
            "max_dim": max_dim,
            "unit_scale_anomaly_detected": True,
            "error_code": "UNIT_SCALE_METER_ANOMALY",
            "inferred_unit_system": "meters_suspected",
            "recommended_scale_factor": 1000.0,
            "unit_label": "m (suspected)",
        }
    if max_dim < float(expected_min_dimension_mm):
        return {
            "max_dim": max_dim,
            "unit_scale_anomaly_detected": True,
            "error_code": "UNIT_SCALE_INCH_ANOMALY",
            "inferred_unit_system": "inches_suspected",
            "recommended_scale_factor": 25.4,
            "unit_label": "in (suspected)",
        }
    return {
        "max_dim": max_dim,
        "unit_scale_anomaly_detected": False,
        "error_code": None,
        "inferred_unit_system": "millimeters",
        "recommended_scale_factor": 1.0,
        "unit_label": "mm",
    }


def inspect_stl_geometry(
    stl_path: Annotated[
        str,
        Field(
            min_length=5,
            max_length=512,
            description=(
                "Path to the candidate STL mesh inside `assets/` or `outputs/` "
                "(e.g., 'assets/bracket_rev_a.stl')."
            ),
        ),
    ],
    part_id: Annotated[
        str,
        Field(
            min_length=2,
            max_length=64,
            pattern=r"^[A-Za-z0-9_\-]+$",
            description="Canonical automotive NPD part identifier.",
        ),
    ] = "EV-BRKT-402",
    expected_min_dimension_mm: Annotated[
        float,
        Field(
            gt=1.0,
            le=5000.0,
            description=(
                "Minimum expected largest bounding-box dimension in millimeters "
                "(flags 25.4x inch-scale anomalies below threshold)."
            ),
        ),
    ] = 15.0,
    render_orthographic_views: Annotated[
        bool,
        Field(
            description=(
                "Whether to render a 4-view orthographic PNG (Front, Side, Top, Isometric) "
                "for multimodal visual inspection."
            ),
        ),
    ] = True,
    tool_context: ToolContext | None = None,
) -> dict[str, Any]:
    """Inspect a 3D STL CAD mesh for unit-scale anomalies, manifold watertightness, and normals.

    Loads the candidate STL mesh with `process=False` inside governed `assets/` or `outputs/`
    directories, measures exact vertex/face/edge-incidence topology, flags 25.4x inch-scale
    or 1000x meter-scale dimensional anomalies when the largest bounding-box axis falls below
    `expected_min_dimension_mm`, and renders a 4-view orthographic + isometric PNG sheet.

    Args:
        stl_path: Relative or governed path to the candidate `.stl` file
            (e.g., `'assets/bracket_rev_a.stl'` or `'outputs/bracket_repaired_mm.stl'`).
        part_id: Canonical automotive NPD part identifier (default `'EV-BRKT-402'`).
        expected_min_dimension_mm: Minimum largest bounding-box dimension expected in 1:1
            millimeters; meshes smaller than this threshold are flagged as `'inches_suspected'`
            or `'meters_suspected'`.
        render_orthographic_views: Whether to generate a 2x2 orthographic/isometric PNG in
            `outputs/{stem}_preflight_views.png` for multimodal visual inspection.

    Returns:
        On passing 1:1 mm pre-flight (`status="passed_preflight"`), a dict containing keys:
        `status`, `part_id`, `stl_path`, `inferred_unit_system`, `unit_scale_anomaly_detected`,
        `is_watertight`, `is_winding_consistent`, `open_boundary_edge_count`,
        `non_manifold_edge_count`, `vertex_count`, `face_count`, `bounding_box`,
        `estimated_flange_thickness_mm`, `volume_mm3`, `surface_area_mm2`,
        `center_of_mass_xyz_mm`, `orthographic_png_path`, `orthographic_artifact_name`.
        On defects or policy violations (`status="recoverable_error"` or `"policy_blocked"`), a
        `GuidedErrorResponse` dict containing keys: `status`, `error_code`,
        `secondary_error_codes`, `diagnosis`, `recommended_next_tool`, `suggested_parameters`,
        `partial_metrics`.

    Example:
        `inspect_stl_geometry(stl_path="assets/bracket_rev_a.stl", part_id="EV-BRKT-402")`
    """
    with get_tracer("meshguard.tools").start_as_current_span(
        "tool.inspect_stl_geometry"
    ) as span:
        span.set_attribute("tool.name", "inspect_stl_geometry")

        try:
            resolved_path = resolve_governed_stl_path(stl_path)
        except PathConfinementError as exc:
            span.set_attribute("error.code", "PATH_TRAVERSAL_BLOCKED")
            log_structured_event(
                "tool_policy_blocked",
                f"Blocked STL path outside governed directories: {exc}",
                agent_name="cad_geometry_specialist",
                level=logging.WARNING,
                payload={"attempted_path": str(stl_path), "part_id": str(part_id)},
            )
            return build_path_traversal_error(
                attempted_path=str(stl_path),
                recommended_next_tool="inspect_stl_geometry",
                suggested_parameters={
                    "stl_path": "assets/bracket_rev_a.stl",
                    "part_id": part_id if isinstance(part_id, str) and part_id else "EV-BRKT-402",
                },
            )
        except (ValueError, TypeError) as exc:
            span.set_attribute("error.code", "INVALID_TOOL_INPUT")
            return GuidedErrorResponse(
                status="recoverable_error",
                error_code="INVALID_TOOL_INPUT",
                diagnosis=f"Invalid STL path syntax '{stl_path}': {exc}",
                recommended_next_tool="inspect_stl_geometry",
                suggested_parameters={"stl_path": "assets/bracket_rev_a.stl", "part_id": "EV-BRKT-402"},
            ).model_dump()

        try:
            validated = InspectStlInput(
                stl_path=stl_path,
                part_id=part_id,
                expected_min_dimension_mm=expected_min_dimension_mm,
                render_orthographic_views=render_orthographic_views,
            )
        except (ValidationError, PathConfinementError, ValueError, TypeError) as exc:
            span.set_attribute("error.code", "INVALID_TOOL_INPUT")
            return GuidedErrorResponse(
                status="recoverable_error",
                error_code="INVALID_TOOL_INPUT",
                diagnosis=f"Input schema validation failed for inspect_stl_geometry: {exc}",
                recommended_next_tool="inspect_stl_geometry",
                suggested_parameters={
                    "stl_path": "assets/bracket_rev_a.stl",
                    "part_id": "EV-BRKT-402",
                    "expected_min_dimension_mm": 15.0,
                    "render_orthographic_views": True,
                },
            ).model_dump()

        span.set_attribute("cad.part_id", validated.part_id)

        if not resolved_path.is_file():
            span.set_attribute("error.code", "FILE_NOT_FOUND")
            log_structured_event(
                "cad_preflight_file_missing",
                f"STL file not found at {resolved_path}.",
                agent_name="cad_geometry_specialist",
                level=logging.WARNING,
                payload={"stl_path": validated.stl_path, "resolved_path": str(resolved_path)},
            )
            return GuidedErrorResponse(
                status="recoverable_error",
                error_code="FILE_NOT_FOUND",
                diagnosis=(
                    f"Candidate STL file '{validated.stl_path}' does not exist at governed location "
                    f"'{resolved_path}'. Verify the filename inside 'assets/' or 'outputs/'."
                ),
                recommended_next_tool="inspect_stl_geometry",
                suggested_parameters={
                    "stl_path": "assets/bracket_rev_a.stl",
                    "part_id": validated.part_id,
                    "expected_min_dimension_mm": validated.expected_min_dimension_mm,
                    "render_orthographic_views": validated.render_orthographic_views,
                },
                partial_metrics={"checked_path": str(resolved_path)},
            ).model_dump()

        try:
            mesh = load_raw_welded_stl(resolved_path)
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
        scale_check = detect_unit_scale_anomaly(
            extents_xyz,
            expected_min_dimension_mm=validated.expected_min_dimension_mm,
        )
        max_dim = float(scale_check["max_dim"])
        unit_scale_anomaly = bool(scale_check["unit_scale_anomaly_detected"])
        inferred_units = str(scale_check["inferred_unit_system"])
        recommended_scale = float(scale_check["recommended_scale_factor"])

        bbox = BoundingBoxMm(
            extents_xyz=extents_xyz,
            min_corner_xyz=topo["min_corner_xyz"],
            max_corner_xyz=topo["max_corner_xyz"],
        )

        orthographic_png: str | None = None
        orthographic_artifact_name: str | None = None
        if validated.render_orthographic_views:
            settings = get_settings()
            png_target = settings.resolved_outputs_dir / f"{resolved_path.stem}_preflight_views.png"
            rendered = render_orthographic_views_threadsafe(
                mesh,
                png_target,
                title=f"MeshGuard NPD Pre-Flight — {validated.part_id} ({resolved_path.name})",
                unit_label=str(scale_check["unit_label"]),
                highlight_defects={
                    "unit_scale_anomaly_detected": unit_scale_anomaly,
                    "is_watertight": topo["is_watertight"],
                    "is_winding_consistent": topo["is_winding_consistent"],
                    "open_boundary_edge_count": topo["open_boundary_edge_count"],
                },
            )
            orthographic_png = str(rendered)
            orthographic_artifact_name = Path(rendered).name

        defect_codes: list[str] = []
        diagnosis_clauses: list[str] = []
        if unit_scale_anomaly:
            defect_codes.append(str(scale_check["error_code"]))
            scaled_preview = tuple(round(x * recommended_scale, 2) for x in extents_xyz)
            unit_noun = "meter" if recommended_scale >= 500.0 else "inch"
            scale_tag = f"{int(recommended_scale)}x" if recommended_scale >= 500.0 else f"{recommended_scale}x"
            diagnosis_clauses.append(
                f"{scale_tag} unit-scale anomaly: raw bounding box is {extents_xyz[0]} × {extents_xyz[1]} × "
                f"{extents_xyz[2]} units (max {max_dim:.3f} < {validated.expected_min_dimension_mm:.1f} mm "
                f"threshold), indicating {unit_noun} export instead of 1:1 mm (expected ~{scaled_preview[0]} × "
                f"{scaled_preview[1]} × {scaled_preview[2]} mm)"
            )
        if not topo["is_watertight"]:
            defect_codes.append("NON_WATERTIGHT_MESH")
            diagnosis_clauses.append(
                f"non-watertight surface topology with {topo['open_boundary_edge_count']} open boundary "
                "edge(s) preventing closed finite-volume sign-off"
            )
        if not topo["is_winding_consistent"]:
            defect_codes.append("INCONSISTENT_WINDING_NORMALS")
            diagnosis_clauses.append(
                "inconsistent facet vertex winding / inverted outward surface normals"
            )
        if topo["non_manifold_edge_count"] > 0:
            defect_codes.append("NON_MANIFOLD_EDGES")
            diagnosis_clauses.append(
                f"{topo['non_manifold_edge_count']} non-manifold edge(s) shared by >2 triangles"
            )

        geometry_state_record: dict[str, Any] = {
            "part_id": validated.part_id,
            "stl_path": str(resolved_path),
            "requested_stl_path": validated.stl_path,
            "inferred_unit_system": inferred_units,
            "unit_scale_anomaly_detected": unit_scale_anomaly,
            "recommended_scale_factor": recommended_scale,
            "is_watertight": topo["is_watertight"],
            "is_winding_consistent": topo["is_winding_consistent"],
            "open_boundary_edge_count": topo["open_boundary_edge_count"],
            "non_manifold_edge_count": topo["non_manifold_edge_count"],
            "vertex_count": topo["vertex_count"],
            "face_count": topo["face_count"],
            "bounding_box": bbox.model_dump(),
            "estimated_flange_thickness_mm": topo["estimated_flange_thickness"],
            "estimated_flange_width_mm": topo["estimated_flange_width"],
            "volume_mm3": topo["volume"],
            "surface_area_mm2": topo["surface_area"],
            "center_of_mass_xyz_mm": topo["center_of_mass_xyz"],
            "orthographic_png_path": orthographic_png,
            "orthographic_artifact_name": orthographic_artifact_name,
            "passed_preflight": len(defect_codes) == 0,
        }
        if defect_codes:
            geometry_state_record["error_code"] = defect_codes[0]
            geometry_state_record["secondary_error_codes"] = defect_codes[1:]
        if tool_context is not None:
            tool_context.state[LATEST_GEOMETRY_REPORT] = geometry_state_record
            if orthographic_artifact_name:
                tool_context.state[LATEST_ORTHOGRAPHIC_ARTIFACT] = orthographic_artifact_name

        span.set_attribute("cad.is_watertight", topo["is_watertight"])
        span.set_attribute("cad.is_winding_consistent", topo["is_winding_consistent"])
        span.set_attribute("cad.unit_scale_anomaly", unit_scale_anomaly)
        span.set_attribute("cad.recommended_scale_factor", recommended_scale)
        span.set_attribute("cad.open_boundary_edges", topo["open_boundary_edge_count"])

        if defect_codes:
            primary_code = defect_codes[0]
            secondary_codes = defect_codes[1:]
            suggested_output_name = f"{validated.part_id.lower()}_repaired_mm.stl"
            concise_partial_metrics: dict[str, Any] = {
                "part_id": validated.part_id,
                "stl_path": str(resolved_path),
                "inferred_unit_system": inferred_units,
                "is_watertight": topo["is_watertight"],
                "is_winding_consistent": topo["is_winding_consistent"],
                "open_boundary_edge_count": topo["open_boundary_edge_count"],
                "non_manifold_edge_count": topo["non_manifold_edge_count"],
                "extents_xyz": extents_xyz,
                "volume_mm3": topo["volume"],
                "orthographic_png_path": orthographic_png,
                "orthographic_artifact_name": orthographic_artifact_name,
            }
            err_response = GuidedErrorResponse(
                status="recoverable_error",
                error_code=primary_code,
                secondary_error_codes=secondary_codes,
                diagnosis=(
                    f"Pre-flight gate rejected '{validated.stl_path}' for part '{validated.part_id}': "
                    + "; ".join(diagnosis_clauses)
                    + ". Invoke `repair_and_scale_stl` to close holes, unify outward normals, and "
                    "normalize geometry to 1:1 millimeters."
                ),
                recommended_next_tool="repair_and_scale_stl",
                suggested_parameters={
                    "source_stl_path": validated.stl_path,
                    "output_stl_filename": suggested_output_name,
                    "scale_factor": recommended_scale,
                    "fix_normals_and_winding": True,
                    "fill_missing_face_holes": True,
                    "flange_reinforcement_factor": 1.0,
                },
                partial_metrics=concise_partial_metrics,
            ).model_dump()

            log_structured_event(
                "cad_preflight_defects_detected",
                f"CAD pre-flight flagged {len(defect_codes)} defect(s) on {resolved_path.name}.",
                agent_name="cad_geometry_specialist",
                level=logging.WARNING,
                payload={
                    "part_id": validated.part_id,
                    "primary_error_code": primary_code,
                    "secondary_error_codes": secondary_codes,
                    "extents_raw": extents_xyz,
                    "open_boundary_edges": topo["open_boundary_edge_count"],
                },
            )
            return err_response

        output_model = InspectStlOutput(
            status="passed_preflight",
            part_id=validated.part_id,
            stl_path=str(resolved_path),
            inferred_unit_system=inferred_units,
            unit_scale_anomaly_detected=unit_scale_anomaly,
            is_watertight=topo["is_watertight"],
            is_winding_consistent=topo["is_winding_consistent"],
            open_boundary_edge_count=topo["open_boundary_edge_count"],
            non_manifold_edge_count=topo["non_manifold_edge_count"],
            vertex_count=topo["vertex_count"],
            face_count=topo["face_count"],
            bounding_box=bbox,
            estimated_flange_thickness_mm=topo["estimated_flange_thickness"],
            volume_mm3=topo["volume"],
            surface_area_mm2=topo["surface_area"],
            center_of_mass_xyz_mm=topo["center_of_mass_xyz"],
            orthographic_png_path=orthographic_png,
            orthographic_artifact_name=orthographic_artifact_name,
        )
        result = output_model.model_dump()

        log_structured_event(
            "cad_preflight_passed",
            f"CAD pre-flight passed 1:1 mm verification for {resolved_path.name}.",
            agent_name="cad_geometry_specialist",
            payload={
                "part_id": validated.part_id,
                "volume_mm3": output_model.volume_mm3,
                "extents_mm": extents_xyz,
            },
        )
        return result


@functools.wraps(inspect_stl_geometry)
async def inspect_stl_geometry_adk(
    stl_path: Annotated[
        str,
        Field(
            min_length=5,
            max_length=512,
            description=(
                "Path to the candidate STL mesh inside `assets/` or `outputs/` "
                "(e.g., 'assets/bracket_rev_a.stl')."
            ),
        ),
    ],
    part_id: Annotated[
        str,
        Field(
            min_length=2,
            max_length=64,
            pattern=r"^[A-Za-z0-9_\-]+$",
            description="Canonical automotive NPD part identifier.",
        ),
    ] = "EV-BRKT-402",
    expected_min_dimension_mm: Annotated[
        float,
        Field(
            gt=1.0,
            le=5000.0,
            description=(
                "Minimum expected largest bounding-box dimension in millimeters "
                "(flags 25.4x inch-scale anomalies below threshold)."
            ),
        ),
    ] = 15.0,
    render_orthographic_views: Annotated[
        bool,
        Field(
            description=(
                "Whether to render a 4-view orthographic PNG (Front, Side, Top, Isometric) "
                "for multimodal visual inspection."
            ),
        ),
    ] = True,
    tool_context: ToolContext | None = None,
) -> dict[str, Any]:
    result = await asyncio.to_thread(
        inspect_stl_geometry,
        stl_path=stl_path,
        part_id=part_id,
        expected_min_dimension_mm=expected_min_dimension_mm,
        render_orthographic_views=render_orthographic_views,
        tool_context=tool_context,
    )
    await save_orthographic_artifact_if_present(
        result=result,
        tool_context=tool_context,
        agent_name="cad_geometry_specialist",
    )
    return sanitize_tool_result_for_llm(result)
