"""Headless 4-View Multimodal CAD Rendering Engine (Front, Side, Top, Isometric).

Generates deterministic 2x2 orthographic + isometric PNG projections for Gemini
multimodal visual inspection during NPD CAD pre-flight and post-repair sign-off.
Uses headless Matplotlib (`Agg` + smooth `Poly3DCollection` Lambertian/specular CAD
shading + depth-buffered dihedral feature-crease `Line3DCollection` edges) by default
for fast, zero-GPU determinism, with an opt-in headless Blender hook.
"""

from __future__ import annotations

import math
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import trimesh  # noqa: E402
from mpl_toolkits.mplot3d.art3d import Line3DCollection, Poly3DCollection  # noqa: E402

from meshguard.observability.logging import log_structured_event  # noqa: E402
from meshguard.observability.tracing import get_tracer  # noqa: E402

_BLENDER_HEADLESS_SCRIPT = """
import bpy, sys
argv = sys.argv[sys.argv.index("--") + 1:]
stl_path, png_path = argv[0], argv[1]
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.wm.stl_import(filepath=stl_path)
scene = bpy.context.scene
scene.render.engine = 'BLENDER_WORKBENCH'
scene.render.image_settings.file_format = 'PNG'
scene.render.resolution_x = 1400
scene.render.resolution_y = 1050
scene.render.filepath = png_path
cam_data = bpy.data.cameras.new("IsoCam")
cam_obj = bpy.data.objects.new("IsoCam", cam_data)
scene.collection.objects.link(cam_obj)
scene.camera = cam_obj
cam_obj.location = (6.0, -6.0, 5.0)
bpy.ops.render.render(write_still=True)
"""


def detect_blender_binary() -> str | None:
    """Return path to local `blender` executable if installed on PATH, else None."""
    return shutil.which("blender")


def _try_render_with_blender(stl_path: Path, output_png_path: Path) -> bool:
    """Attempt headless Blender Workbench render if explicitly opted in."""
    blender_bin = detect_blender_binary()
    if blender_bin is None or not stl_path.is_file():
        return False

    output_png_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", suffix=".py", encoding="utf-8", delete=True) as script:
        script.write(_BLENDER_HEADLESS_SCRIPT)
        script.flush()
        try:
            completed = subprocess.run(
                [
                    blender_bin,
                    "--background",
                    "--python",
                    script.name,
                    "--",
                    str(stl_path),
                    str(output_png_path),
                ],
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
            return completed.returncode == 0 and output_png_path.is_file()
        except Exception:
            return False


def _compute_face_colors(
    triangles: np.ndarray,
    *,
    has_defects: bool,
) -> np.ndarray:
    """Compute 2-light Lambertian + Blinn-Phong specular-tint RGBA CAD face colors."""
    if len(triangles) == 0:
        return np.empty((0, 4), dtype=np.float64)

    v0 = triangles[:, 0, :]
    v1 = triangles[:, 1, :]
    v2 = triangles[:, 2, :]
    raw_normals = np.cross(v1 - v0, v2 - v0)
    norms = np.linalg.norm(raw_normals, axis=1, keepdims=True)
    unit_normals = np.divide(raw_normals, np.maximum(norms, 1e-12))

    key_light = np.array([0.46, -0.58, 0.67], dtype=np.float64)
    key_light /= np.linalg.norm(key_light)
    fill_light = np.array([-0.55, 0.44, 0.36], dtype=np.float64)
    fill_light /= np.linalg.norm(fill_light)
    view_dir = np.array([0.52, -0.60, 0.61], dtype=np.float64)
    view_dir /= np.linalg.norm(view_dir)
    half_vec = key_light + view_dir
    half_vec /= np.linalg.norm(half_vec)

    key_term = np.clip(unit_normals @ key_light, 0.0, 1.0)
    fill_term = np.clip(unit_normals @ fill_light, 0.0, 1.0)
    hemi_term = 0.5 * (unit_normals[:, 2] + 1.0)
    diffuse = np.clip(0.30 + 0.50 * key_term + 0.18 * fill_term + 0.08 * hemi_term, 0.22, 0.98)
    specular = np.power(np.clip(unit_normals @ half_vec, 0.0, 1.0), 22.0)

    # Brushed copper-amber alert tint when defects exist; anodized metallic slate-blue when manifold
    if has_defects:
        base_rgb = np.array([0.86, 0.46, 0.23], dtype=np.float64)
        spec_rgb = np.array([1.00, 0.94, 0.86], dtype=np.float64)
    else:
        base_rgb = np.array([0.28, 0.54, 0.84], dtype=np.float64)
        spec_rgb = np.array([0.95, 0.98, 1.00], dtype=np.float64)

    rgb = np.clip(
        diffuse[:, None] * base_rgb[None, :] + 0.24 * specular[:, None] * spec_rgb[None, :],
        0.0,
        1.0,
    )
    alpha = np.full((len(triangles), 1), 1.0, dtype=np.float64)
    return np.hstack([rgb, alpha])


def _extract_crease_edges_with_normals(
    mesh: trimesh.Trimesh,
    *,
    crease_angle_deg: float = 22.0,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Extract sharp CAD feature-crease `(M, 2, 3)` segments and adjacent `(n1, n2)` unit normals."""
    working = mesh.copy()
    working.merge_vertices(merge_tex=True, merge_norm=True)
    faces = np.asarray(working.faces, dtype=np.int64)
    if len(faces) == 0:
        empty_seg = np.empty((0, 2, 3), dtype=np.float64)
        empty_n = np.empty((0, 3), dtype=np.float64)
        return empty_seg, empty_n, empty_n

    verts = np.asarray(working.vertices, dtype=np.float64)
    tris = verts[faces]
    raw_normals = np.cross(tris[:, 1, :] - tris[:, 0, :], tris[:, 2, :] - tris[:, 0, :])
    norms = np.linalg.norm(raw_normals, axis=1, keepdims=True)
    unit_normals = np.divide(raw_normals, np.maximum(norms, 1e-12))

    n_faces = len(faces)
    edges_directed = np.vstack([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]])
    face_ids = np.tile(np.arange(n_faces, dtype=np.int64), 3)
    edges_undir = np.sort(edges_directed, axis=1)

    order = np.lexsort((edges_undir[:, 1], edges_undir[:, 0]))
    sorted_e = edges_undir[order]
    sorted_f = face_ids[order]

    if len(sorted_e) < 2:
        empty_seg = np.empty((0, 2, 3), dtype=np.float64)
        empty_n = np.empty((0, 3), dtype=np.float64)
        return empty_seg, empty_n, empty_n

    same_next = np.all(sorted_e[:-1] == sorted_e[1:], axis=1)
    same_prev = np.concatenate([np.array([False]), same_next[:-1]])
    same_next2 = np.concatenate([same_next[1:], np.array([False])])
    pair_idx = np.flatnonzero(same_next & (~same_prev) & (~same_next2))
    if len(pair_idx) == 0:
        empty_seg = np.empty((0, 2, 3), dtype=np.float64)
        empty_n = np.empty((0, 3), dtype=np.float64)
        return empty_seg, empty_n, empty_n

    f1 = sorted_f[pair_idx]
    f2 = sorted_f[pair_idx + 1]
    dots = np.einsum("ij,ij->i", unit_normals[f1], unit_normals[f2])
    cos_threshold = float(np.cos(np.deg2rad(crease_angle_deg)))
    keep = dots < cos_threshold
    if not np.any(keep):
        empty_seg = np.empty((0, 2, 3), dtype=np.float64)
        empty_n = np.empty((0, 3), dtype=np.float64)
        return empty_seg, empty_n, empty_n

    sel = pair_idx[keep]
    crease_edges = sorted_e[sel]
    segments = np.asarray(verts[crease_edges], dtype=np.float64)
    return segments, unit_normals[sorted_f[sel]], unit_normals[sorted_f[sel + 1]]


def _filter_visible_crease_segments(
    crease_segments: np.ndarray,
    crease_n1: np.ndarray,
    crease_n2: np.ndarray,
    triangles: np.ndarray,
    *,
    elev_deg: float,
    azim_deg: float,
    center: np.ndarray,
    half_span: float,
) -> np.ndarray:
    """Filter CAD feature-crease segments to front-facing, unoccluded lines via orthographic Z-buffer."""
    if len(crease_segments) == 0 or len(triangles) == 0:
        return crease_segments

    el = math.radians(elev_deg)
    az = math.radians(azim_deg)
    cam_dir = np.array(
        [math.cos(el) * math.cos(az), math.cos(el) * math.sin(az), math.sin(el)],
        dtype=np.float64,
    )
    u_axis = np.array([-math.sin(az), math.cos(az), 0.0], dtype=np.float64)
    v_axis = np.cross(cam_dir, u_axis)

    # 1. Back-face cull creases where BOTH adjacent faces point away from camera
    front_mask = ((crease_n1 @ cam_dir) > -0.03) | ((crease_n2 @ cam_dir) > -0.03)
    cand_segs = crease_segments[front_mask]
    if len(cand_segs) == 0:
        return cand_segs

    # 2. Fast pure-NumPy 256x256 orthographic screen-space depth buffer over front-facing triangles
    v0 = triangles[:, 0, :]
    v1 = triangles[:, 1, :]
    v2 = triangles[:, 2, :]
    tri_normals = np.cross(v1 - v0, v2 - v0)
    front_tris = triangles[(tri_normals @ cam_dir) >= -1e-9]
    if len(front_tris) == 0:
        return cand_segs

    # Dense 10-point barycentric sample per triangle for watertight depth splatting
    b0 = front_tris[:, 0, :]
    b1 = front_tris[:, 1, :]
    b2 = front_tris[:, 2, :]
    samples = np.concatenate(
        [
            b0,
            b1,
            b2,
            0.5 * (b0 + b1),
            0.5 * (b1 + b2),
            0.5 * (b2 + b0),
            (b0 + b1 + b2) / 3.0,
            0.6 * b0 + 0.2 * b1 + 0.2 * b2,
            0.2 * b0 + 0.6 * b1 + 0.2 * b2,
            0.2 * b0 + 0.2 * b1 + 0.6 * b2,
        ],
        axis=0,
    )
    rel = samples - center[None, :]
    grid_n = 256
    span = max(2.0 * half_span, 1e-6)
    scale_px = (grid_n - 1) / span

    su = np.clip(np.rint((rel @ u_axis + half_span) * scale_px).astype(np.int32), 0, grid_n - 1)
    sv = np.clip(np.rint((rel @ v_axis + half_span) * scale_px).astype(np.int32), 0, grid_n - 1)
    sz = rel @ cam_dir

    zbuf = np.full((grid_n, grid_n), -1e30, dtype=np.float64)
    np.maximum.at(zbuf, (su, sv), sz)
    # 3x3 morphological dilation seals sub-pixel interior raster gaps cleanly
    zbuf_dil = zbuf.copy()
    for du in (-1, 0, 1):
        for dv in (-1, 0, 1):
            if du == 0 and dv == 0:
                continue
            shifted = np.full_like(zbuf, -1e30)
            u_src = slice(max(0, -du), grid_n - max(0, du))
            v_src = slice(max(0, -dv), grid_n - max(0, dv))
            u_dst = slice(max(0, du), grid_n + min(0, du))
            v_dst = slice(max(0, dv), grid_n + min(0, dv))
            shifted[u_dst, v_dst] = zbuf[u_src, v_src]
            zbuf_dil = np.maximum(zbuf_dil, shifted)

    # Test midpoint and quarter-points of each candidate crease edge against dilated Z-buffer
    p_a = cand_segs[:, 0, :]
    p_b = cand_segs[:, 1, :]
    depth_tol = 0.032 * half_span
    vis_votes = np.zeros(len(cand_segs), dtype=np.int32)
    for w in (0.25, 0.50, 0.75):
        probe = (1.0 - w) * p_a + w * p_b - center[None, :]
        pu = np.clip(np.rint((probe @ u_axis + half_span) * scale_px).astype(np.int32), 0, grid_n - 1)
        pv = np.clip(np.rint((probe @ v_axis + half_span) * scale_px).astype(np.int32), 0, grid_n - 1)
        pz = probe @ cam_dir
        vis_votes += (pz >= (zbuf_dil[pu, pv] - depth_tol)).astype(np.int32)

    return cand_segs[vis_votes >= 2]


def _extract_open_boundary_segments(mesh: trimesh.Trimesh) -> np.ndarray:
    """Return `(K, 2, 3)` array of open boundary edge segments (`count == 1`) for visual callout."""
    working = mesh.copy()
    working.merge_vertices(merge_tex=True, merge_norm=True)
    if len(working.edges) == 0:
        return np.empty((0, 2, 3), dtype=np.float64)
    sorted_edges = np.sort(working.edges, axis=1)
    unique_edges, counts = np.unique(sorted_edges, axis=0, return_counts=True)
    open_edges = unique_edges[counts == 1]
    if len(open_edges) == 0:
        return np.empty((0, 2, 3), dtype=np.float64)
    return np.asarray(working.vertices[open_edges], dtype=np.float64)


def render_stl_orthographic_views(
    stl_or_mesh: Path | str | trimesh.Trimesh,
    output_png_path: Path | str,
    *,
    title: str = "MeshGuard NPD — 4-View CAD Orthographic & Isometric Pre-Flight",
    unit_label: str = "mm",
    highlight_defects: dict[str, Any] | None = None,
    use_blender_if_available: bool = False,
    dpi: int = 150,
) -> Path:
    """Render a 2x2 engineering projection sheet (Front, Side, Top, Isometric 3D) to PNG.

    Args:
        stl_or_mesh: Source STL filesystem path or loaded `trimesh.Trimesh` instance.
        output_png_path: Destination PNG path inside governed `outputs/` or `assets/`.
        title: Header title rendered at the top of the engineering drawing sheet.
        unit_label: Coordinate unit annotation label (e.g., `'mm'` or `'in (raw)'`).
        highlight_defects: Optional dict summarizing topology status for title-block callouts.
        use_blender_if_available: If True and `blender` exists on PATH, tries Blender Workbench
            rendering first before falling back to deterministic headless `matplotlib`.
        dpi: Output PNG resolution in dots per inch.

    Returns:
        Resolved `Path` to the written 4-view PNG image.
    """
    target_png = Path(output_png_path).resolve()
    target_png.parent.mkdir(parents=True, exist_ok=True)

    with get_tracer("meshguard.tools").start_as_current_span("tool.render_views") as span:
        span.set_attribute("render.output_png", str(target_png))
        span.set_attribute("render.unit_label", unit_label)

        stl_source_path: Path | None = None
        if isinstance(stl_or_mesh, trimesh.Trimesh):
            mesh = stl_or_mesh.copy()
        else:
            stl_source_path = Path(stl_or_mesh).resolve()
            if use_blender_if_available and _try_render_with_blender(stl_source_path, target_png):
                log_structured_event(
                    "cad_views_rendered",
                    "Rendered 3D CAD views via headless Blender.",
                    agent_name="cad_geometry_specialist",
                    payload={"output_png": str(target_png), "backend": "blender"},
                )
                return target_png
            loaded = trimesh.load_mesh(stl_source_path, file_type="stl", process=False)
            if isinstance(loaded, trimesh.Scene):
                mesh = loaded.dump(concatenate=True)
            else:
                mesh = loaded

        triangles = np.asarray(mesh.triangles, dtype=np.float64)
        max_render_faces = 40_000
        if len(triangles) > max_render_faces:
            step = max(1, len(triangles) // max_render_faces)
            triangles_vis = triangles[::step]
        else:
            triangles_vis = triangles

        bounds = np.asarray(mesh.bounds, dtype=np.float64)
        extents = np.asarray(mesh.extents, dtype=np.float64)
        center = bounds.mean(axis=0)
        half_span = max(float(np.max(extents)) * 0.53, 1e-3)

        defect_info = highlight_defects or {}
        has_defects = bool(
            defect_info.get("has_defects", False)
            or defect_info.get("open_boundary_edge_count", 0) > 0
            or defect_info.get("unit_scale_anomaly_detected", False)
            or defect_info.get("is_watertight") is False
            or defect_info.get("is_winding_consistent") is False
        )

        face_colors = _compute_face_colors(triangles_vis, has_defects=has_defects)
        crease_segments, crease_n1, crease_n2 = _extract_crease_edges_with_normals(
            mesh,
            crease_angle_deg=22.0,
        )
        open_segments = _extract_open_boundary_segments(mesh)
        defect_centroid: np.ndarray | None = (
            open_segments.reshape(-1, 3).mean(axis=0) if len(open_segments) > 0 else None
        )

        view_specs: list[tuple[str, float, float]] = [
            (f"Front Orthographic (X-Z) [{unit_label}]", 0.0, -90.0),
            (f"Side Orthographic (Y-Z) [{unit_label}]", 0.0, 0.0),
            (f"Top Orthographic (X-Y) [{unit_label}]", 90.0, -90.0),
            (f"Isometric 3D CAD Inspection [{unit_label}]", 26.0, -48.0),
        ]

        fig = plt.figure(figsize=(12.0, 9.2), dpi=dpi, facecolor="#f8fafc")
        try:
            status_badge = "PRE-FLIGHT DEFECTS FLAGGED" if has_defects else "MANIFOLD 1:1 MM"
            badge_color = "#b91c1c" if has_defects else "#15803d"
            fig.suptitle(
                title,
                fontsize=12.8,
                fontweight="bold",
                color="#0f172a",
                y=0.975,
            )
            subtitle = (
                f"Envelope: {extents[0]:.3f} × {extents[1]:.3f} × {extents[2]:.3f} {unit_label}  |  "
                f"Triangles: {len(mesh.faces):,}  |  Feature Creases: {len(crease_segments):,}  |  "
                f"Open Boundary Edges: {len(open_segments)}  |  Status: {status_badge}"
            )
            fig.text(
                0.5,
                0.94,
                subtitle,
                ha="center",
                va="center",
                fontsize=9.1,
                color=badge_color,
                fontweight="bold",
            )

            for idx, (panel_title, elev, azim) in enumerate(view_specs, start=1):
                ax = fig.add_subplot(2, 2, idx, projection="3d", facecolor="#ffffff")
                ax.set_proj_type("ortho")
                ax.computed_zorder = False

                poly = Poly3DCollection(
                    triangles_vis,
                    facecolors=face_colors,
                    edgecolor="none",
                    linewidths=0.0,
                    antialiased=False,
                    zorder=1,
                )
                ax.add_collection3d(poly)

                vis_creases = _filter_visible_crease_segments(
                    crease_segments,
                    crease_n1,
                    crease_n2,
                    triangles_vis,
                    elev_deg=elev,
                    azim_deg=azim,
                    center=center,
                    half_span=half_span,
                )
                if len(vis_creases) > 0:
                    crease_lines = Line3DCollection(
                        vis_creases,
                        colors="#0f172a",
                        linewidths=0.55,
                        alpha=0.88,
                        zorder=2,
                    )
                    ax.add_collection3d(crease_lines)

                if len(open_segments) > 0:
                    defect_lines = Line3DCollection(
                        open_segments,
                        colors="#dc2626",
                        linewidths=2.4,
                        zorder=5,
                    )
                    ax.add_collection3d(defect_lines)
                    if defect_centroid is not None:
                        ax.scatter(
                            [float(defect_centroid[0])],
                            [float(defect_centroid[1])],
                            [float(defect_centroid[2])],
                            s=230,
                            facecolors="none",
                            edgecolors="#dc2626",
                            linewidths=2.1,
                            depthshade=False,
                            zorder=6,
                        )

                ax.set_xlim(center[0] - half_span, center[0] + half_span)
                ax.set_ylim(center[1] - half_span, center[1] + half_span)
                ax.set_zlim(center[2] - half_span, center[2] + half_span)
                ax.set_box_aspect((1.0, 1.0, 1.0), zoom=1.13 if idx == 4 else 1.18)
                ax.view_init(elev=elev, azim=azim)

                ax.set_title(panel_title, fontsize=10.0, fontweight="bold", color="#1e293b", pad=4)
                ax.set_xlabel(f"X ({unit_label})", fontsize=8, labelpad=2)
                ax.set_ylabel(f"Y ({unit_label})", fontsize=8, labelpad=2)
                ax.set_zlabel(f"Z ({unit_label})", fontsize=8, labelpad=2)
                if idx == 1:  # Front (X-Z): hide foreshortened Y ticks
                    ax.set_yticks([])
                    ax.set_ylabel("")
                elif idx == 2:  # Side (Y-Z): hide foreshortened X ticks
                    ax.set_xticks([])
                    ax.set_xlabel("")
                elif idx == 3:  # Top (X-Y): hide foreshortened Z ticks
                    ax.set_zticks([])
                    ax.set_zlabel("")
                ax.tick_params(axis="both", which="major", labelsize=7)

            fig.subplots_adjust(
                left=0.03,
                right=0.97,
                bottom=0.06,
                top=0.90,
                wspace=0.10,
                hspace=0.16,
            )
            fig.savefig(target_png, format="png", dpi=dpi)
        finally:
            plt.close(fig)

        span.set_attribute("render.face_count", int(len(mesh.faces)))
        span.set_attribute("render.crease_edge_count", int(len(crease_segments)))
        span.set_attribute("render.open_boundary_edges", int(len(open_segments)))
        log_structured_event(
            "cad_views_rendered",
            f"Rendered 4-view orthographic PNG to {target_png.name}.",
            agent_name="cad_geometry_specialist",
            payload={
                "output_png": str(target_png),
                "backend": "matplotlib_agg_crease_cad",
                "unit_label": unit_label,
                "face_count": int(len(mesh.faces)),
                "crease_edge_count": int(len(crease_segments)),
                "open_boundary_edges": int(len(open_segments)),
            },
        )
        return target_png
