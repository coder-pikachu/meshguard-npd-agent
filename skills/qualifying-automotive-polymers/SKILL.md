---
name: qualifying-automotive-polymers
description: >-
  Qualifies automotive polymers PA66-GF30 and ABS-PC for injection-molding wall
  thickness (2.0-6.5 mm), thermal yield derating, and polymer flange thickening.
  Do NOT use for steel or aluminum stamping/HPDC alloys, mesh repair, ECN
  release, or non-CAD requests.
license: Apache-2.0
compatibility: MeshGuard NPD google-adk>=2.15.1, trimesh, numpy, Python>=3.11
allowed-tools: evaluate_material_and_safety_factor recall_part_dfm_history
metadata:
  tier: read-only
  owner: materials-dfm-team
  version: "1.0.0"
---

# Qualifying Automotive Polymers (Injection-Molding DFM & Thermal Triage)

## Scope & Governance Tier
- **Tier:** `read-only` — performs deterministic thermo-mechanical and injection-molding DFM qualification for `PA66-GF30` and `ABS-PC` without mutating CAD files.
- **Zero Hallucination Law:** Post-model physics guardrails verify every cited safety factor (`SF`), bending stress (`MPa`), and mass (`g`) against session tool telemetry. Report verbatim outputs only.

## Polymer Qualification Protocol
1. **Recall Cross-Session Precedents:**
   Call `recall_part_dfm_history(part_id=...)` to check prior thermal rejections or flange-thickening multipliers for the part family.
2. **Verify 1:1 mm Watertight Precondition:**
   Ensure `stl_path` references a verified 1:1 mm watertight mesh in `outputs/` or `assets/`. If `evaluate_material_and_safety_factor` returns `UNREPAIRED_GEOMETRY_PRECONDITION`, route back to `healing-non-manifold-meshes`.
3. **Run Deterministic Polymer Triage:**
   Invoke `evaluate_material_and_safety_factor` with exact boundary conditions (`applied_load_n`, `operating_temp_c`, `max_mass_budget_g`, `minimum_safety_factor=2.0`) and `candidate_material_ids=["PA66-GF30", "ABS-PC"]` (or omit to rank polymers against catalog metals).
4. **Enforce Four Polymer Gates:**
   - **Thermal Ceiling:** `ABS-PC` is strictly cabin/interior only (`<= 95 °C`); `PA66-GF30` caps at `130 °C` with `3.3% / 10 °C` yield derating above `25 °C`.
   - **Injection-Molding Wall Window:** `ABS-PC` `[2.0, 4.5] mm`; `PA66-GF30` `[2.5, 6.5] mm` (thick walls > 6.5 mm risk sink marks and voiding).
   - **Dynamic Yield Safety Factor:** `computed_safety_factor >= minimum_safety_factor` (default `2.0`).
   - **Mass Budget:** `computed_mass_g <= max_mass_budget_g`.
5. **Execute Guided Polymer Recovery:**
   When `PA66-GF30` fails only `INSUFFICIENT_SAFETY_FACTOR` on a thin baseline wall, inspect `suggested_parameters` and recommend `reinforce_stl_flange` (e.g., `flange_reinforcement_factor=1.45`, keeping final thickness `<= 6.5 mm`) before re-evaluating.
   When `ABS-PC` triggers `THERMAL_CEILING_EXCEEDED` above `95 °C`, disqualify immediately and recommend `PA66-GF30` (if `<= 130 °C`) or an aluminum alloy.

## On-Demand Reference (L3)
For full polymer property tables, thermal derating equations, draft angles, and rib/gusset design rules, load:
`load_skill_resource(skill_name="qualifying-automotive-polymers", file_path="references/injection_molding_dfm.md")`.
