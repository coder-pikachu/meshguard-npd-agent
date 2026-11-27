"""Deterministic CSG Generator for the EV E-Axle Inverter & NVH Isolator Bracket (`EV-BRKT-402`).

Synthesizes an authentic Tier-1 automotive high-pressure die-cast / 5-axis CNC machined
structural mounting bracket (`assets/bracket_rev_a.stl`) in **inch** coordinates
(`3.520 x 1.600 x 2.560 in` -> `89.408 x 40.640 x 65.024 mm` at 25.4x scale) using exact
`manifold3d` boolean CSG with ~24,000 smooth curved triangles featuring:
- Horizontal chassis mounting plate (`0.160 in` / `4.064 mm` critical flange thickness)
  with twin rounded front bolt-ear lobes, scalloped front cutout, and underside DFM coring pockets
- Dual raised CNC-machined spotface bosses with concentric M8 socket-head counterbores
  and 64-segment M8 clearance through-bores
- Tapered vertical inverter bulkhead tower (`0.160 in` / `4.064 mm` thickness) with dual
  lower M8 mounting bores and raised machined spotface rings
- Tangential structural root fillet (`R = 0.220 in` / `5.59 mm`) across the inner L-junction
- Upper transverse E-Axle NVH elastomeric bushing housing collar with radial reinforcement
  end-rings, stepped precision press-fit bore, and top split-clamp expansion slot
- Twin swept concave-arch outer stiffening gusset webs (with 5-deg die-cast draft cant),
  central tapered spine rib, lateral cross-stiffening bridge rib, and rounded-triangular
  generative-design truss lightening windows

Deterministically injects two realistic NPD supplier CAD export defects:
1. One deleted facet on the upper bushing collar crown (`is_watertight == False`, 3 open edges)
2. One inverted triangle winding on the cantilever deck (`is_winding_consistent == False`)
"""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path
from typing import Any

import manifold3d as m3d
import numpy as np
import trimesh

_REPO_ROOT = Path(__file__).resolve().parents[1]
_SRC_DIR = _REPO_ROOT / "src"
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from meshguard.tools.render_views import render_stl_orthographic_views  # noqa: E402


def _extrude_xz_profile(
    pts_xz: list[tuple[float, float]],
    y0: float,
    y1: float,
) -> m3d.Manifold:
    """Extrude a 2D `(X, Z)` polygon prismatically along `+Y` from `y0` to `y1`."""
    cs = m3d.CrossSection([pts_xz])
    solid = cs.extrude(y1 - y0)
    return solid.transform(
        [
            [1.0, 0.0, 0.0, 0.0],
            [0.0, 0.0, -1.0, y1],
            [0.0, 1.0, 0.0, 0.0],
        ]
    )


def _cylinder_along_x(
    x0: float,
    x1: float,
    yc: float,
    zc: float,
    r0: float,
    r1: float | None = None,
    segments: int = 64,
) -> m3d.Manifold:
    """Construct a right circular cylinder/frustum aligned along `+X` from `x0` to `x1`."""
    cyl = m3d.Manifold.cylinder(x1 - x0, r0, r0 if r1 is None else r1, segments)
    return cyl.transform(
        [
            [0.0, 0.0, 1.0, x0],
            [1.0, 0.0, 0.0, yc],
            [0.0, 1.0, 0.0, zc],
        ]
    )


def _cylinder_along_y(
    y0: float,
    y1: float,
    xc: float,
    zc: float,
    r0: float,
    r1: float | None = None,
    segments: int = 64,
) -> m3d.Manifold:
    """Construct a right circular cylinder/frustum aligned along `+Y` from `y0` to `y1`."""
    cyl = m3d.Manifold.cylinder(y1 - y0, r0, r0 if r1 is None else r1, segments)
    return cyl.transform(
        [
            [1.0, 0.0, 0.0, xc],
            [0.0, 0.0, 1.0, y0],
            [0.0, -1.0, 0.0, zc],
        ]
    )


def _cylinder_along_z(
    z0: float,
    z1: float,
    xc: float,
    yc: float,
    r0: float,
    r1: float | None = None,
    segments: int = 64,
) -> m3d.Manifold:
    """Construct a right circular cylinder/frustum aligned along `+Z` from `z0` to `z1`."""
    cyl = m3d.Manifold.cylinder(z1 - z0, r0, r0 if r1 is None else r1, segments)
    return cyl.translate([xc, yc, z0])


def _rounded_triangle_truss_prism_along_y(
    p0: tuple[float, float],
    p1: tuple[float, float],
    p2: tuple[float, float],
    corner_r: float,
    y0: float,
    y1: float,
    segments: int = 48,
) -> m3d.Manifold:
    """Build a rounded-triangular generative-design truss lightening pocket along `+Y`."""
    c0 = m3d.CrossSection.circle(corner_r, segments).translate([p0[0], p0[1]])
    c1 = m3d.CrossSection.circle(corner_r, segments).translate([p1[0], p1[1]])
    c2 = m3d.CrossSection.circle(corner_r, segments).translate([p2[0], p2[1]])
    hull_2d = m3d.CrossSection.batch_hull([c0, c1, c2])
    solid = hull_2d.extrude(y1 - y0)
    return solid.transform(
        [
            [1.0, 0.0, 0.0, 0.0],
            [0.0, 0.0, -1.0, y1],
            [0.0, 1.0, 0.0, 0.0],
        ]
    )


def build_clean_bracket_mesh_inches() -> trimesh.Trimesh:
    """Sculpt exact watertight manifold `EV-BRKT-402` CAD mesh in inch coordinates."""
    seg = 64
    t_flange = 0.160  # Exact 4.064 mm critical flange wall at 25.4x scale

    # 1. Horizontal Base Mounting Plate (z in [0.000, 0.160], envelope X=[0, 3.520], Y=[0, 1.600])
    rear_rect = m3d.CrossSection.square([2.650, 1.600])
    bridge_poly = m3d.CrossSection(
        [
            [
                (2.500, 0.000),
                (3.060, 0.010),
                (3.060, 1.590),
                (2.500, 1.600),
            ]
        ]
    )
    lobe_l = m3d.CrossSection.circle(0.460, seg).translate([3.060, 0.470])
    lobe_r = m3d.CrossSection.circle(0.460, seg).translate([3.060, 1.130])
    scallop_front = m3d.CrossSection.circle(0.320, seg).translate([3.520, 0.800])
    side_scallop_l = m3d.CrossSection.circle(0.420, seg).translate([1.780, -0.355])
    side_scallop_r = m3d.CrossSection.circle(0.420, seg).translate([1.780, 1.955])
    base_2d = (
        (rear_rect + bridge_poly + lobe_l + lobe_r)
        - scallop_front
        - side_scallop_l
        - side_scallop_r
    )
    base_plate = base_2d.extrude(t_flange)

    # 2. Raised Machined Spotface Bosses around the 2 Front M8 Chassis Bolt Lobes
    boss_l = _cylinder_along_z(0.060, 0.260, 3.060, 0.470, 0.340, 0.315, seg)
    boss_r = _cylinder_along_z(0.060, 0.260, 3.060, 1.130, 0.340, 0.315, seg)

    # 3. Tapered Vertical Inverter Bulkhead Wall (x in [0.000, 0.160])
    tower_yz_pts = [
        (0.025, 0.080),
        (1.575, 0.080),
        (1.575, 1.180),
        (1.360, 2.160),
        (0.240, 2.160),
        (0.025, 1.180),
    ]
    bulkhead = m3d.CrossSection([tower_yz_pts]).extrude(t_flange).transform(
        [
            [0.0, 0.0, 1.0, 0.0],
            [1.0, 0.0, 0.0, 0.0],
            [0.0, 1.0, 0.0, 0.0],
        ]
    )

    # 4. Tangential Structural Root Fillet (R = 0.220 in / 5.59 mm) along inner L-junction
    r_fillet = 0.220
    cx_f, cz_f = 0.372, 0.372
    fillet_pts: list[tuple[float, float]] = [(0.060, 0.060), (cx_f + 0.040, 0.060)]
    n_fillet = 24
    for k in range(n_fillet + 1):
        theta = -0.41 * math.pi - (0.68 * math.pi) * (k / n_fillet)
        fx = cx_f + r_fillet * math.cos(theta)
        fz = cz_f + r_fillet * math.sin(theta)
        fillet_pts.append((fx, fz))
    fillet_pts.append((0.060, fillet_pts[-1][1]))
    root_fillet = _extrude_xz_profile(fillet_pts, 0.040, 1.560)

    # 5. Upper Cylindrical E-Axle NVH Elastomeric Bushing Housing Collar (z_max = 2.560 in exact)
    xc_bush, zc_bush = 0.500, 2.100
    r_collar = 0.460
    bushing_mid = _cylinder_along_y(0.260, 1.340, xc_bush, zc_bush, 0.420, 0.420, seg)
    collar_ring_l = _cylinder_along_y(0.195, 0.325, xc_bush, zc_bush, r_collar, r_collar, seg)
    collar_ring_r = _cylinder_along_y(1.275, 1.405, xc_bush, zc_bush, r_collar, r_collar, seg)
    neck_xz = [
        (0.060, 1.540),
        (0.380, 1.780),
        (0.380, 2.320),
        (0.060, 2.060),
    ]
    bushing_neck = _extrude_xz_profile(neck_xz, 0.220, 1.380)

    # 6. Twin Swept Concave-Arch Outer Stiffening Gusset Webs (with ~5-deg die-cast cant)
    arch_pts: list[tuple[float, float]] = [(0.080, 0.080), (2.620, 0.080), (2.620, 0.235)]
    n_arch = 28
    p0, p1, p2 = (2.620, 0.235), (1.280, 0.530), (0.800, 1.800)
    for i in range(1, n_arch + 1):
        t = i / n_arch
        omt = 1.0 - t
        ax = omt * omt * p0[0] + 2.0 * omt * t * p1[0] + t * t * p2[0]
        az = omt * omt * p0[1] + 2.0 * omt * t * p1[1] + t * t * p2[1]
        arch_pts.append((ax, az))
    arch_pts.append((0.080, 1.800))

    gusset_thick = 0.150
    cant_slope = 0.085
    raw_gusset = _extrude_xz_profile(arch_pts, 0.000, gusset_thick)
    gusset_l = raw_gusset.transform(
        [
            [1.0, 0.0, 0.0, 0.0],
            [0.0, 1.0, cant_slope, 0.060],
            [0.0, 0.0, 1.0, 0.0],
        ]
    )
    gusset_r = raw_gusset.transform(
        [
            [1.0, 0.0, 0.0, 0.0],
            [0.0, 1.0, -cant_slope, 1.600 - 0.060 - gusset_thick],
            [0.0, 0.0, 1.0, 0.0],
        ]
    )

    # 7. Central Tapered Spine Rib (y in [0.725, 0.875])
    spine_pts: list[tuple[float, float]] = [(0.080, 0.080), (2.360, 0.080), (2.360, 0.225)]
    sp0, sp1, sp2 = (2.360, 0.225), (1.200, 0.490), (0.720, 1.740)
    for i in range(1, n_arch + 1):
        t = i / n_arch
        omt = 1.0 - t
        sx = omt * omt * sp0[0] + 2.0 * omt * t * sp1[0] + t * t * sp2[0]
        sz = omt * omt * sp0[1] + 2.0 * omt * t * sp1[1] + t * t * sp2[1]
        spine_pts.append((sx, sz))
    spine_pts.append((0.080, 1.740))
    spine_rib = _extrude_xz_profile(spine_pts, 0.725, 0.875)

    # 8. Lateral DFM Cross-Stiffening Bridge Rib + Lower Bulkhead M8 Machined Spotface Rings
    cross_rib = m3d.Manifold.cube([0.125, 1.340, 0.255]).translate([1.620, 0.130, 0.080])
    bh_boss_l = _cylinder_along_x(0.060, 0.235, 0.460, 0.960, 0.230, 0.210, seg)
    bh_boss_r = _cylinder_along_x(0.060, 0.235, 1.140, 0.960, 0.230, 0.210, seg)

    solid = m3d.Manifold.batch_boolean(
        [
            base_plate,
            boss_l,
            boss_r,
            bulkhead,
            root_fillet,
            bushing_mid,
            collar_ring_l,
            collar_ring_r,
            bushing_neck,
            gusset_l,
            gusset_r,
            spine_rib,
            cross_rib,
            bh_boss_l,
            bh_boss_r,
        ],
        m3d.OpType.Add,
    )

    # 9. Subtractive CNC Bores, Counterbores, Split-Clamp Slot, Truss Windows & DFM Coring Pockets
    cuts: list[m3d.Manifold] = []

    for yb in (0.470, 1.130):
        cuts.append(_cylinder_along_z(0.195, 0.310, 3.060, yb, 0.235, 0.235, seg))
        cuts.append(_cylinder_along_z(-0.050, 0.350, 3.060, yb, 0.168, 0.168, seg))

    cuts.append(_cylinder_along_y(0.100, 1.500, xc_bush, zc_bush, 0.280, 0.280, seg))
    cuts.append(_cylinder_along_y(0.140, 0.245, xc_bush, zc_bush, 0.330, 0.330, seg))
    cuts.append(_cylinder_along_y(1.355, 1.460, xc_bush, zc_bush, 0.330, 0.330, seg))
    cuts.append(
        m3d.Manifold.cube([0.070, 0.880, 0.340]).translate(
            [xc_bush - 0.035, 0.360, zc_bush + 0.200]
        )
    )

    for ybh in (0.460, 1.140):
        cuts.append(_cylinder_along_x(-0.040, 0.290, ybh, 0.960, 0.156, 0.156, seg))

    cuts.append(
        _rounded_triangle_truss_prism_along_y(
            (0.430, 0.430),
            (1.050, 0.390),
            (0.560, 1.110),
            0.090,
            -0.050,
            0.420,
            48,
        )
    )
    cuts.append(
        _rounded_triangle_truss_prism_along_y(
            (0.430, 0.430),
            (1.050, 0.390),
            (0.560, 1.110),
            0.090,
            1.180,
            1.650,
            48,
        )
    )
    cuts.append(_cylinder_along_y(-0.050, 0.420, 1.420, 0.340, 0.112, 0.112, 48))
    cuts.append(_cylinder_along_y(1.180, 1.650, 1.420, 0.340, 0.112, 0.112, 48))
    cuts.append(
        _rounded_triangle_truss_prism_along_y(
            (0.430, 0.410),
            (1.010, 0.370),
            (0.520, 1.050),
            0.082,
            0.650,
            0.950,
            48,
        )
    )

    pocket_depth = 0.044
    pocket_l = (
        m3d.CrossSection.square([0.920, 0.340])
        .offset(0.075, m3d.JoinType.Round, circular_segments=48)
        .translate([0.510, 0.320])
    )
    pocket_r = (
        m3d.CrossSection.square([0.920, 0.340])
        .offset(0.075, m3d.JoinType.Round, circular_segments=48)
        .translate([0.510, 0.940])
    )
    pocket_fwd = (
        m3d.CrossSection.square([0.480, 0.880])
        .offset(0.075, m3d.JoinType.Round, circular_segments=48)
        .translate([1.890, 0.360])
    )
    cuts.append(
        (pocket_l + pocket_r + pocket_fwd)
        .extrude(pocket_depth + 0.025)
        .translate([0.0, 0.0, -0.025])
    )

    solid = solid - m3d.Manifold.batch_boolean(cuts, m3d.OpType.Add)
    solid_refined = solid.refine_to_length(0.165)

    m_data = solid_refined.to_mesh64() if hasattr(solid_refined, "to_mesh64") else solid_refined.to_mesh()
    vertices_f32 = np.asarray(m_data.vert_properties[:, :3], dtype=np.float32).astype(np.float64)
    faces = np.asarray(m_data.tri_verts, dtype=np.int64)

    clean_mesh = trimesh.Trimesh(vertices=vertices_f32, faces=faces, process=False)
    clean_mesh.merge_vertices(merge_tex=True, merge_norm=True)

    if not clean_mesh.is_watertight or not clean_mesh.is_winding_consistent:
        raise RuntimeError(
            "Clean reference EV-BRKT-402 CAD mesh failed manifold watertightness/winding assertion."
        )
    return clean_mesh


def generate_defective_bracket_stl(
    output_stl_path: Path,
    render_png_path: Path | None = None,
) -> dict[str, Any]:
    """Generate defective inch-scaled EV E-Axle mounting bracket STL and optional 4-view PNG.

    Args:
        output_stl_path: Destination `.stl` path (e.g., `assets/bracket_rev_a.stl`).
        render_png_path: Optional destination `.png` path (e.g., `assets/bracket_rev_a_views.png`).

    Returns:
        Dictionary summarizing clean vs defective topological and physical properties.
    """
    clean_mesh = build_clean_bracket_mesh_inches()
    clean_volume_in3 = float(clean_mesh.volume)
    clean_volume_mm3 = round(clean_volume_in3 * (25.4**3), 2)

    faces = np.asarray(clean_mesh.faces, dtype=np.int64).copy()
    centroids = clean_mesh.triangles.mean(axis=1)

    # 1. Select 1 prominent facet on the upper front-left NVH bushing collar crown (visible in all 4 views)
    hole_target = np.array([0.74, 0.25, 2.40], dtype=np.float64)
    hole_idx = int(np.argmin(np.linalg.norm(centroids - hole_target[None, :], axis=1)))
    hole_verts = set(int(v) for v in faces[hole_idx])

    # 2. Select 1 non-adjacent facet on the right cantilever deck to invert vertex winding
    flip_target = np.array([2.40, 1.25, 0.16], dtype=np.float64)
    flip_order = np.argsort(np.linalg.norm(centroids - flip_target[None, :], axis=1))
    flip_idx = int(flip_order[0])
    for candidate_raw in flip_order:
        cand = int(candidate_raw)
        if cand != hole_idx and hole_verts.isdisjoint(int(v) for v in faces[cand]):
            flip_idx = cand
            break

    faces[flip_idx] = faces[flip_idx][[0, 2, 1]]
    faces = np.delete(faces, hole_idx, axis=0)

    defective_mesh = trimesh.Trimesh(
        vertices=clean_mesh.vertices.copy(),
        faces=faces,
        process=False,
    )
    defective_mesh.merge_vertices(merge_tex=True, merge_norm=True)

    target_stl = Path(output_stl_path).resolve()
    target_stl.parent.mkdir(parents=True, exist_ok=True)
    defective_mesh.export(str(target_stl), file_type="stl")

    rendered_png_str: str | None = None
    if render_png_path is not None:
        target_png = Path(render_png_path).resolve()
        rendered = render_stl_orthographic_views(
            defective_mesh,
            target_png,
            title="EV-BRKT-402 Rev A — Raw Supplier STL (Inch Anomaly + Open Hole + Flipped Normal)",
            unit_label="in (raw)",
            highlight_defects={
                "has_defects": True,
                "unit_scale_anomaly_detected": True,
                "is_watertight": False,
                "is_winding_consistent": False,
                "open_boundary_edge_count": 3,
            },
        )
        rendered_png_str = str(rendered)

    extents_in = tuple(round(float(x), 4) for x in defective_mesh.extents)
    extents_mm = tuple(round(float(x * 25.4), 3) for x in defective_mesh.extents)

    return {
        "output_stl_path": str(target_stl),
        "render_png_path": rendered_png_str,
        "clean_watertight": True,
        "clean_winding_consistent": True,
        "defective_watertight": bool(defective_mesh.is_watertight),
        "defective_winding_consistent": bool(defective_mesh.is_winding_consistent),
        "vertex_count": int(len(defective_mesh.vertices)),
        "face_count": int(len(defective_mesh.faces)),
        "extents_inches": extents_in,
        "expected_extents_mm": extents_mm,
        "clean_volume_mm3_at_25_4x": clean_volume_mm3,
        "expected_6061_t6_mass_g": round((clean_volume_mm3 / 1000.0) * 2.70, 2),
        "expected_dp600_steel_mass_g": round((clean_volume_mm3 / 1000.0) * 7.85, 2),
    }


def main() -> None:
    """CLI entrypoint generating `assets/bracket_rev_a.stl` and `assets/bracket_rev_a_views.png`."""
    parser = argparse.ArgumentParser(
        description="Generate defective inch-scaled EV E-Axle Mounting Bracket demo STL."
    )
    parser.add_argument(
        "--stl-out",
        type=Path,
        default=_REPO_ROOT / "assets" / "bracket_rev_a.stl",
        help="Output path for generated defective STL.",
    )
    parser.add_argument(
        "--png-out",
        type=Path,
        default=_REPO_ROOT / "assets" / "bracket_rev_a_views.png",
        help="Output path for 4-view orthographic PNG.",
    )
    args = parser.parse_args()

    summary = generate_defective_bracket_stl(
        output_stl_path=args.stl_out,
        render_png_path=args.png_out,
    )
    print("Generated MeshGuard NPD demo CAD asset:")
    for key, value in summary.items():
        print(f"  {key}: {value}")


if __name__ == "__main__":
    main()
