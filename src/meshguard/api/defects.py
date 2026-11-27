"""3D Defect Overlay BFS Extraction & On-Demand 4-View Orthographic Renderer Router.

Extracts exact 3D vertex/edge defect coordinates (open boundary hole clusters via vertex BFS,
inverted face normals, and 1:1 mm unit-scale anomalies) and renders cached or on-demand 4-view
orthographic CAD projection PNGs, offloading all CPU-bound NumPy/trimesh/Matplotlib work via
`asyncio.to_thread`.
"""

from __future__ import annotations

import asyncio
from collections import defaultdict, deque
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
import numpy as np

from meshguard.api.storage import _resolve_confined_file
from meshguard.config.settings import MeshGuardSettings, get_settings
from meshguard.observability.logging import log_structured_event
from meshguard.tools.inspect_stl_geometry import analyze_mesh_topology, load_raw_welded_stl
from meshguard.tools.render_views import render_stl_orthographic_views

router = APIRouter(tags=["MeshGuard Studio"])


def _resolve_default_views_url(
    filename: str,
    assets_dir: Path,
    outputs_dir: Path,
) -> str | None:
    """Return existing or on-demand 4-view orthographic PNG URL for `filename`."""
    stl_file = assets_dir / filename
    stl_mtime = stl_file.stat().st_mtime if stl_file.is_file() else 0.0
    stem = Path(filename).stem
    for cand_png in (
        outputs_dir / f"{stem}_preflight_views.png",
        outputs_dir / f"{stem}_ortho_views.png",
        outputs_dir / f"{stem}_assets_ortho_views.png",
    ):
        if cand_png.is_file() and cand_png.stat().st_mtime >= stl_mtime:
            return f"/api/stl/files/outputs/{cand_png.name}"
    asset_png = assets_dir / f"{stem}_views.png"
    if asset_png.is_file() and asset_png.stat().st_mtime >= stl_mtime:
        return f"/api/stl/files/assets/{asset_png.name}"
    if stl_file.is_file():
        return f"/api/stl/views/assets/{filename}"
    return None


def _get_or_render_4view_png(
    stl_path: Path,
    scope: str,
    settings: MeshGuardSettings,
) -> Path:
    """Return a cached or freshly rendered 4-view orthographic projection PNG for `stl_path`."""
    outputs_dir = settings.resolved_outputs_dir.resolve()
    assets_dir = settings.resolved_assets_dir.resolve()
    outputs_dir.mkdir(parents=True, exist_ok=True)

    stl_mtime = stl_path.stat().st_mtime
    stem = stl_path.stem

    candidates: list[Path] = []
    if scope == "outputs":
        candidates.extend(
            [
                outputs_dir / f"{stem}_views.png",
                outputs_dir / f"{stem}_ortho_views.png",
                outputs_dir / f"{stem}_outputs_ortho_views.png",
            ]
        )
    else:
        candidates.extend(
            [
                outputs_dir / f"{stem}_preflight_views.png",
                outputs_dir / f"{stem}_ortho_views.png",
                outputs_dir / f"{stem}_assets_ortho_views.png",
                assets_dir / f"{stem}_views.png",
            ]
        )

    for cand in candidates:
        if cand.is_file() and cand.stat().st_mtime >= stl_mtime:
            return cand

    out_png = outputs_dir / f"{stem}_{scope}_ortho_views.png"
    mesh = load_raw_welded_stl(stl_path)
    topo = analyze_mesh_topology(mesh)
    max_extent = max(topo["extents_xyz"]) if topo["extents_xyz"] else 0.0
    unit_anom = (scope == "assets") and (0.0 < max_extent < 15.0)
    unit_label = "in (suspected)" if unit_anom else "mm"

    rendered = render_stl_orthographic_views(
        mesh,
        out_png,
        title=f"MeshGuard NPD — 4-View Orthographic & Isometric Sheet ({stl_path.name})",
        unit_label=unit_label,
        highlight_defects={
            "unit_scale_anomaly_detected": unit_anom,
            "is_watertight": topo["is_watertight"],
            "is_winding_consistent": topo["is_winding_consistent"],
            "open_boundary_edge_count": topo["open_boundary_edge_count"],
        },
        dpi=145,
    )
    log_structured_event(
        event_type="studio_4view_rendered_on_demand",
        message="Rendered 4-view orthographic sheet on demand for CAD part.",
        agent_name="studio_server",
        payload={
            "scope": scope,
            "stl_filename": stl_path.name,
            "output_png": rendered.name,
            "unit_label": unit_label,
        },
    )
    return rendered


def _extract_3d_defect_overlay(stl_path: Path, scope: str) -> dict[str, Any]:
    """Compute exact 3D coordinates of open boundary holes, flipped normals, and scale anomalies."""
    mesh = load_raw_welded_stl(stl_path)
    verts = np.asarray(mesh.vertices, dtype=np.float64)
    faces = np.asarray(mesh.faces, dtype=np.int64)

    if len(verts) == 0 or len(faces) == 0:
        return {
            "filename": stl_path.name,
            "scope": scope,
            "is_watertight": False,
            "is_winding_consistent": False,
            "has_defects": True,
            "face_count": 0,
            "vertex_count": 0,
            "bounds_min": [0.0, 0.0, 0.0],
            "bounds_max": [0.0, 0.0, 0.0],
            "bbox_center": [0.0, 0.0, 0.0],
            "extents": [0.0, 0.0, 0.0],
            "open_boundary_edge_count": 0,
            "non_manifold_edge_count": 0,
            "inverted_face_count": 0,
            "boundary_segments": [],
            "hole_clusters": [],
            "inverted_faces": [],
            "scale_anomaly": {
                "code": "EMPTY_MESH",
                "suspected_unit": "unknown",
                "recommended_scale_factor": 1.0,
                "normalized_extents_mm": [0.0, 0.0, 0.0],
            },
        }

    bounds_min = verts.min(axis=0)
    bounds_max = verts.max(axis=0)
    bbox_center = 0.5 * (bounds_min + bounds_max)
    extents = bounds_max - bounds_min
    max_dim = float(np.max(extents))

    # 1. Open boundary edges (counts == 1) & non-manifold edges (counts > 2)
    directed = np.asarray(mesh.edges, dtype=np.int64)
    edge_faces = np.asarray(mesh.edges_face, dtype=np.int64)
    undirected = np.sort(directed, axis=1)
    u_edges, _, u_counts = np.unique(undirected, axis=0, return_inverse=True, return_counts=True)

    open_edges = u_edges[u_counts == 1]
    non_manifold_edges = u_edges[u_counts > 2]
    all_bad_edges = (
        open_edges if len(non_manifold_edges) == 0 else np.vstack([open_edges, non_manifold_edges])
    )

    capped_edges = all_bad_edges[:500]
    boundary_segments: list[list[list[float]]] = [
        [
            [round(float(c), 5) for c in verts[int(u)]],
            [round(float(c), 5) for c in verts[int(v)]],
        ]
        for u, v in capped_edges
    ]

    # Cluster connected open boundary edges via vertex BFS to locate distinct 3D hole beacons
    hole_clusters: list[dict[str, Any]] = []
    if len(open_edges) > 0:
        adj: dict[int, list[int]] = defaultdict(list)
        edge_lookup: dict[int, list[tuple[int, int]]] = defaultdict(list)
        for u_raw, v_raw in open_edges:
            u_i, v_i = int(u_raw), int(v_raw)
            adj[u_i].append(v_i)
            adj[v_i].append(u_i)
            edge_lookup[u_i].append((u_i, v_i))

        visited_verts: set[int] = set()
        cluster_idx = 1
        for start_v in sorted(adj.keys()):
            if start_v in visited_verts:
                continue
            q: deque[int] = deque([start_v])
            visited_verts.add(start_v)
            comp_verts: list[int] = []
            comp_edge_set: set[tuple[int, int]] = set()
            while q:
                curr = q.popleft()
                comp_verts.append(curr)
                for e_pair in edge_lookup.get(curr, []):
                    comp_edge_set.add(e_pair)
                for nxt in adj[curr]:
                    if nxt not in visited_verts:
                        visited_verts.add(nxt)
                        q.append(nxt)
            pts = verts[np.array(comp_verts, dtype=np.int64)]
            c_xyz = pts.mean(axis=0)
            radius = (
                float(np.max(np.linalg.norm(pts - c_xyz[None, :], axis=1)))
                if len(pts) > 1
                else max_dim * 0.02
            )
            outward_dir = c_xyz - bbox_center
            norm_len = float(np.linalg.norm(outward_dir))
            outward_unit = (
                (outward_dir / norm_len) if norm_len > 1e-9 else np.array([0.0, 0.0, 1.0])
            )
            hole_clusters.append(
                {
                    "id": f"hole-{cluster_idx}",
                    "label": f"Open Boundary Hole #{cluster_idx} ({max(len(comp_edge_set), len(comp_verts))} unbound edges)",
                    "center": [round(float(x), 5) for x in c_xyz],
                    "outward_hint": [round(float(x), 5) for x in outward_unit],
                    "edge_count": int(max(len(comp_edge_set), len(comp_verts))),
                    "radius": round(max(radius, max_dim * 0.012), 5),
                }
            )
            cluster_idx += 1

    # 2. Inverted / inconsistent face normals via duplicate directed half-edge detection
    _, d_inv, d_counts = np.unique(directed, axis=0, return_inverse=True, return_counts=True)
    conflict_mask = d_counts[d_inv] >= 2
    face_conflict_score = np.bincount(edge_faces[conflict_mask], minlength=len(faces))
    inv_indices = np.where(face_conflict_score >= 2)[0]
    if len(inv_indices) == 0 and np.any(face_conflict_score >= 1):
        inv_indices = np.where(face_conflict_score >= 1)[0]

    triangles = verts[faces]
    face_normals = np.asarray(mesh.face_normals, dtype=np.float64)
    inverted_faces: list[dict[str, Any]] = []
    for idx_raw in inv_indices[:150]:
        f_i = int(idx_raw)
        tri = triangles[f_i]
        tri_center = tri.mean(axis=0)
        f_norm = face_normals[f_i]
        inverted_faces.append(
            {
                "face_index": f_i,
                "vertices": [[round(float(c), 5) for c in row] for row in tri],
                "center": [round(float(c), 5) for c in tri_center],
                "raw_normal": [round(float(c), 5) for c in f_norm],
            }
        )

    # 3. Unit-scale world-law check (1:1 mm automotive coordinate discipline)
    if scope == "outputs":
        scale_anomaly = {
            "code": "NONE",
            "suspected_unit": "mm",
            "recommended_scale_factor": 1.0,
            "raw_max_dim": round(max_dim, 4),
            "normalized_extents_mm": [round(float(x), 3) for x in extents],
        }
    elif 0.0 < max_dim < 0.8:
        scale_anomaly = {
            "code": "UNIT_SCALE_METER_ANOMALY",
            "suspected_unit": "m",
            "recommended_scale_factor": 1000.0,
            "raw_max_dim": round(max_dim, 4),
            "normalized_extents_mm": [round(float(x * 1000.0), 3) for x in extents],
        }
    elif 0.8 <= max_dim < 15.0:
        scale_anomaly = {
            "code": "UNIT_SCALE_INCH_ANOMALY",
            "suspected_unit": "in",
            "recommended_scale_factor": 25.4,
            "raw_max_dim": round(max_dim, 4),
            "normalized_extents_mm": [round(float(x * 25.4), 3) for x in extents],
        }
    else:
        scale_anomaly = {
            "code": "NONE",
            "suspected_unit": "mm",
            "recommended_scale_factor": 1.0,
            "raw_max_dim": round(max_dim, 4),
            "normalized_extents_mm": [round(float(x), 3) for x in extents],
        }

    is_watertight = (
        bool(mesh.is_watertight) and len(open_edges) == 0 and len(non_manifold_edges) == 0
    )
    is_winding_consistent = bool(mesh.is_winding_consistent) and len(inv_indices) == 0
    has_defects = (
        (not is_watertight)
        or (not is_winding_consistent)
        or (scale_anomaly["code"] != "NONE")
    )

    return {
        "filename": stl_path.name,
        "scope": scope,
        "is_watertight": is_watertight,
        "is_winding_consistent": is_winding_consistent,
        "has_defects": has_defects,
        "face_count": int(len(faces)),
        "vertex_count": int(len(verts)),
        "bounds_min": [round(float(x), 5) for x in bounds_min],
        "bounds_max": [round(float(x), 5) for x in bounds_max],
        "bbox_center": [round(float(x), 5) for x in bbox_center],
        "extents": [round(float(x), 4) for x in extents],
        "open_boundary_edge_count": int(len(open_edges)),
        "non_manifold_edge_count": int(len(non_manifold_edges)),
        "inverted_face_count": int(len(inv_indices)),
        "boundary_segments": boundary_segments,
        "hole_clusters": hole_clusters,
        "inverted_faces": inverted_faces,
        "scale_anomaly": scale_anomaly,
    }


@router.get("/api/stl/defects/{scope}/{filename:path}")
async def get_stl_defect_overlay(scope: str, filename: str) -> dict[str, Any]:
    """Extract 3D open-hole, flipped-normal, and unit-scale defect overlay coordinates."""
    curr = get_settings()
    target = _resolve_confined_file(filename, scope, curr)
    if target.suffix.lower() != ".stl":
        raise HTTPException(
            status_code=400,
            detail="3D defect topology extraction is supported only for '.stl' mesh files.",
        )
    return await asyncio.to_thread(_extract_3d_defect_overlay, target, scope)


@router.get("/api/stl/views/{scope}/{filename:path}")
async def get_or_render_stl_views(scope: str, filename: str) -> FileResponse:
    """Return cached or freshly rendered 4-view orthographic PNG for a governed `.stl` mesh."""
    curr = get_settings()
    target = _resolve_confined_file(filename, scope, curr)
    if target.suffix.lower() != ".stl":
        raise HTTPException(
            status_code=400,
            detail="On-demand 4-view orthographic projection is supported only for '.stl' mesh files.",
        )
    png_path = await asyncio.to_thread(_get_or_render_4view_png, target, scope, curr)
    return FileResponse(
        path=str(png_path),
        media_type="image/png",
        filename=png_path.name,
    )
