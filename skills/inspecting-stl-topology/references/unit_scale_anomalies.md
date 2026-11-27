# Unit-Scale Anomalies & Topology Defect Diagnostics (L3 Reference)

## 1. Deterministic 1:1 Millimeter Unit-Scale Heuristics
`inspect_stl_geometry` evaluates the largest bounding-box axis `max_dim = max(extent_x, extent_y, extent_z)` via `detect_unit_scale_anomaly(extents_xyz, expected_min_dimension_mm=15.0)`:

| Measured `max_dim` | Error Code | Inferred Unit System | Recommended `scale_factor` | Typical Root Cause |
| --- | --- | --- | --- | --- |
| `0.0 < max_dim < 0.8` | `UNIT_SCALE_METER_ANOMALY` | `meters_suspected` | `1000.0` | STEP/Parasolid or FEA solver export written in SI meters (`m`) |
| `0.8 <= max_dim < expected_min_dimension_mm` | `UNIT_SCALE_INCH_ANOMALY` | `inches_suspected` | `25.4` | Legacy North American CAD export written in inches (`in`) |
| `max_dim >= expected_min_dimension_mm` | `None` (compliant) | `millimeters` | `1.0` | Compliant 1:1 automotive millimeter (`mm`) coordinate frame |

### Physical Distortion of Uncorrected Scale Errors
Because mass scales with volume (`s^3`) and cantilever bending stress scales with `1 / s^2` (since moment `F * L` scales by `s` while section modulus `Z = b * t^2 / 6` scales by `s^3`):
- **Inch-to-mm error (`s = 25.4`):** raw volume is understated by **`16,387x`** (`25.4^3`), while cantilever bending stress is overstated by **`645.16x`** (`25.4^2`).
- **Meter-to-mm error (`s = 1000.0`):** raw volume is understated by **`10^9x`**, while bending stress is overstated by **`10^6x`**.

## 2. Mesh Topology Defect Taxonomy
`analyze_mesh_topology` loads STL files with `process=False` (preserving raw defects before welding) and computes exact edge-incidence counts:

| Error Code | Metric Trigger | Physical Impact on DFM & Physics |
| --- | --- | --- |
| `NON_WATERTIGHT_MESH` | `open_boundary_edge_count > 0` (edges shared by only 1 triangle) or `is_watertight == False` | Enclosed volume is undefined; mass computation and CNC/molding solid Boolean operations fail. |
| `INCONSISTENT_WINDING_NORMALS` | `is_winding_consistent == False` or negative signed volume | Inverted facet orientation produces negative signed volume and corrupts outward tooling offset directions. |
| `NON_MANIFOLD_EDGES` | `non_manifold_edge_count > 0` (edges shared by `> 2` triangles) | Self-intersecting or T-junction shells cannot be sliced, cast, or meshed cleanly for FEA. |
| `FILE_NOT_FOUND` | Governed STL missing on disk | Recoverable input error; verify basename inside `assets/` or `outputs/`. |
| `CORRUPT_STL_FILE` / `EMPTY_STL_MESH` | Zero faces/vertices or unparseable binary/ASCII STL | Request re-export from upstream CAD workstation. |
| `PATH_TRAVERSAL_BLOCKED` | `..`, null bytes, or paths outside governed `assets/` and `outputs/` | Security policy block; escalate to human engineer. |

## 3. 4-View Orthographic Visual Verification Checklist
When inspecting the rendered `outputs/{stem}_preflight_views.png` (Front, Side, Top, Isometric):
1. **Boundary Loops:** Check for bright red wireframe segments marking open boundary edges (`_extract_open_boundary_segments`).
2. **Shading Continuity:** Confirm adjacent planar faces share uniform lighting without dark inverted-normal patches.
3. **Flange & Gusset Geometry:** Verify mounting bolt-hole bosses, ribs, and L-bracket root fillets appear structurally continuous before approving handoff to `healing-non-manifold-meshes` or `qualifying-automotive-metals` / `qualifying-automotive-polymers`.
