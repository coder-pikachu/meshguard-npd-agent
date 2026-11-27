---
name: healing-non-manifold-meshes
description: >-
  Heals defective STL meshes by capping open boundary holes, unifying inverted
  face windings, applying isotropic 25.4x or 1000x mm scaling, and reinforcing
  thin flanges via reinforce_stl_flange. Do NOT use for pre-flight-only
  inspection, stress triage, or ECN export.
license: Apache-2.0
compatibility: MeshGuard NPD google-adk>=2.15.1, trimesh, numpy, Python>=3.11
allowed-tools: repair_and_scale_stl reinforce_stl_flange inspect_stl_geometry
metadata:
  tier: draft-only
  owner: cad-metrology-team
  version: "1.0.0"
---

# Healing Non-Manifold Meshes & Flange Reinforcement

## Scope & Governance Tier
- **Tier:** `draft-only` — generates candidate repaired or flange-reinforced `.stl` files strictly inside governed `outputs/`. Never overwrite raw source assets in place (`NON_IDEMPOTENT_INPLACE_MUTATION`).
- **Deterministic Authority:** Perform all scaling, hole capping, winding repairs, and wall-thickening warps exclusively through `repair_and_scale_stl` and `reinforce_stl_flange`.

## Remediation Protocol
1. **Select a Distinct Output Filename:**
   Write every modified mesh to a distinct `.stl` filename inside `outputs/` (e.g., `bracket_repaired_mm.stl` for normalization/repair, `bracket_reinforced_mm.stl` for flange thickening).
2. **Heal Topology & Normalize Scale (`repair_and_scale_stl`):**
   Use when pre-flight reports `UNIT_SCALE_INCH_ANOMALY`, `UNIT_SCALE_METER_ANOMALY`, `NON_WATERTIGHT_MESH`, or `INCONSISTENT_WINDING_NORMALS`:
   - `scale_factor`: explicitly pass `25.4` for inch exports, `1000.0` for meter exports, or `1.0` for already 1:1 mm meshes.
   - `fill_missing_face_holes=True` to cap open boundary loops.
   - `fix_normals_and_winding=True` to run dual-graph BFS winding unification and outward normal orientation.
   - `flange_reinforcement_factor=1.0` unless simultaneous polymer wall thickening is explicitly requested (`1.0 <= f <= 2.5`).
3. **Apply Targeted Flange Thickening (`reinforce_stl_flange`):**
   Use when a mesh is **already watertight, winding-consistent, and 1:1 mm** but failed structural safety factor (`INSUFFICIENT_SAFETY_FACTOR`) at baseline wall thickness:
   - Pass `flange_reinforcement_factor` strictly inside `(1.0, 2.5]` (e.g., `1.45` to thicken a ~4.06 mm flange to ~5.89 mm for `PA66-GF30`).
   - If `reinforce_stl_flange` returns `UNREPAIRED_GEOMETRY_PRECONDITION`, run `repair_and_scale_stl` first.
4. **Verify Post-Repair Quality Gate:**
   Confirm `after_watertight=True`, `after_winding_consistent=True`, valid 1:1 mm `after_extents_mm`, updated `effective_flange_thickness_mm`, and visually verify the regenerated 4-view orthographic PNG before passing the repaired basename to materials qualification.

## On-Demand Reference (L3)
For deterministic repair algorithm stages, quadratic bending-stiffness gains from flange thickening, and recoverable error playbooks, load:
`load_skill_resource(skill_name="healing-non-manifold-meshes", file_path="references/topology_repair_playbook.md")`.
