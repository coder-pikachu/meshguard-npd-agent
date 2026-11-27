# Topology Repair & Flange Reinforcement Playbook (L3 Reference)

## 1. Deterministic Pipeline Inside `repair_and_scale_stl`
Every invocation executes five reproducible geometry stages without mutating `source_stl_path`:
1. **Vertex Welding (`merge_vertices`):** Consolidates duplicate STL triangle vertices so shared edges have exact topological incidence.
2. **Open-Hole Cycle Capping (`_fill_boundary_holes_manifold`):** Identifies directed edges with incidence == 1, traces closed boundary loops, and triangulates missing face caps to restore closed solid watertightness (`after_watertight=True`).
3. **Dual-Graph BFS Winding & Outward Normal Unification (`_fix_winding_and_normals_manifold`):** Traverses adjacent face pairs across shared edges to align half-edge directions consistently, then checks signed solid volume so all facet normals point outward (`after_winding_consistent=True`, `volume > 0`).
4. **Isotropic Coordinate Scaling:** Multiplies all vertex coordinates uniformly by `scale_factor` (`25.4` for inches -> mm; `1000.0` for meters -> mm; `1.0` for compliant 1:1 mm meshes).
5. **Optional Continuous Slab Warp (`_apply_flange_reinforcement_warp`):** Expands thin-wall flange slabs along detected thin axes by `flange_reinforcement_factor` (`1.0 <= f <= 2.5`) while preserving manifold continuity and rendering an updated 4-view orthographic PNG.

## 2. Structural Impact of `reinforce_stl_flange`
For cantilever mounting brackets, bending section modulus scales with the **square** of flange thickness `t`:
- `Z = (b * t^2) / 6`
- Peak stress `sigma_peak = K_t * (F * L_eff * K_cyclic) / Z`
- Thickening a `4.064 mm` baseline flange by `flange_reinforcement_factor = 1.45` raises `t` to `~5.893 mm`:
  - Section modulus increases by `1.45^2 = 2.1025x`.
  - Peak cantilever bending stress drops by **`~52.4%`**, more than doubling yield safety factor while keeping `PA66-GF30` wall thickness within the `[2.5, 6.5] mm` injection-molding window and keeping total mass well below `80 g`.

## 3. Recoverable Error Recovery Matrix

| `error_code` | Root Cause | Required Recovery Action |
| --- | --- | --- |
| `NON_IDEMPOTENT_INPLACE_MUTATION` | `output_stl_filename` resolves to the same file as `source_stl_path` | Choose a distinct filename in `outputs/` (e.g., `bracket_repaired_mm.stl` or `bracket_reinforced_mm.stl`). |
| `UNREPAIRED_GEOMETRY_PRECONDITION` | `reinforce_stl_flange` received a non-watertight, inverted-winding, or unscaled STL | Run `repair_and_scale_stl` first using the returned `suggested_parameters`, then re-run `reinforce_stl_flange`. |
| `INVALID_TOOL_INPUT` | `scale_factor` outside `(0.01, 1000.0]` or `flange_reinforcement_factor` outside `(1.0, 2.5]` | Clamp parameters strictly inside Pydantic v2 bounds and retry. |
| `PATH_TRAVERSAL_BLOCKED` | Path escapes governed `assets/` or `outputs/` | Stop execution and escalate to a human engineer. |
