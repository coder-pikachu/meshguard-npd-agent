---
name: inspecting-stl-topology
description: >-
  Inspects 3D STL CAD topology for pre-flight watertightness, face normals, open
  boundary holes, 25.4x inch or 1000x meter scale anomalies, and 4-view
  orthographic checks. Do NOT use for material stress qualification, mesh
  modification, ECN publishing, or non-CAD chat.
license: Apache-2.0
compatibility: MeshGuard NPD google-adk>=2.15.1, trimesh, numpy, Python>=3.11
allowed-tools: inspect_stl_geometry recall_part_dfm_history load_artifacts
metadata:
  tier: read-only
  owner: cad-metrology-team
  version: "1.0.0"
---

# Inspecting STL Topology (Pre-Flight Metrology)

## Scope & Governance Tier
- **Tier:** `read-only` — audits 3D `.stl` files inside governed `assets/` or `outputs/` without modifying geometry.
- **World Law:** Automotive CAD pre-flight operates strictly in **1:1 millimeter (`mm`)** coordinates. Never estimate or invent bounding boxes, volumes, or face counts from prose; cite verbatim tool metrics only.

## Pre-Flight Execution Protocol
1. **Check Historical Lineage (Optional Repeat Parts):**
   Call `recall_part_dfm_history(part_id=...)` when a canonical part ID (e.g., `EV-BRKT-402`) is supplied to identify recurring supplier export anomalies.
2. **Run Deterministic Topology Metrology:**
   Call `inspect_stl_geometry` with:
   - `stl_path`: governed path in `assets/` or `outputs/` (reject traversal or external paths).
   - `part_id`: canonical part identifier.
   - `expected_min_dimension_mm`: default `15.0` (raise only when inspecting larger known chassis assemblies).
   - `render_orthographic_views`: `True` so a 2×2 orthographic + isometric PNG sheet is rendered and saved as an artifact.
3. **Perform 4-View Multimodal Visual Audit:**
   Review the attached 4-view orthographic PNG (Front, Side, Top, Isometric) to corroborate tool metrics:
   - Verify mounting-flange continuity, gusset alignment, and hole placement.
   - Visually confirm red-highlighted open boundary loops (`NON_WATERTIGHT_MESH`) or dark inverted facets (`INCONSISTENT_WINDING_NORMALS`).
   - Use `load_artifacts` if comparing against a prior revision's orthographic sheet.
4. **Classify Structured Outcomes:**
   - `status="passed_preflight"`: mesh is 1:1 mm, manifold watertight, and winding-consistent; ready for material qualification.
   - `status="recoverable_error"`: inspect `error_code`, `secondary_error_codes`, `diagnosis`, `recommended_next_tool`, and `suggested_parameters`.
   - `status="policy_blocked"`: refuse path confinement violations (`PATH_TRAVERSAL_BLOCKED`) cleanly.
5. **Respect Request Scope Before Handoff:**
   - **Pre-flight-only requests:** summarize detected defects in at most 3 concise bullets (referencing basenames only) and wait for engineer confirmation before triggering repair.
   - **End-to-end repair/qualification requests:** hand off immediately to the `healing-non-manifold-meshes` workflow using the exact `suggested_parameters`.

## On-Demand Reference (L3)
For exact meter (`1000.0x`) vs. inch (`25.4x`) bounding-box thresholds, edge-incidence definitions, and volumetric error multipliers, load:
`load_skill_resource(skill_name="inspecting-stl-topology", file_path="references/unit_scale_anomalies.md")`.
