---
name: qualifying-automotive-metals
description: >-
  Qualifies structural metals 6061-T6 wrought aluminum, ADC12 HPDC die-cast
  aluminum, and DP600 dual-phase steel for cantilever bending stress and EV
  lightweighting mass budgets. Do NOT use for polymer molding, mesh topology
  repair, ECN release, or non-CAD chat.
license: Apache-2.0
compatibility: MeshGuard NPD google-adk>=2.15.1, trimesh, numpy, Python>=3.11
allowed-tools: evaluate_material_and_safety_factor recall_part_dfm_history
metadata:
  tier: read-only
  owner: materials-dfm-team
  version: "1.0.0"
---

# Qualifying Automotive Metals (Alloys, HPDC, Stamping & EV Mass Budgets)

## Scope & Governance Tier
- **Tier:** `read-only` — evaluates structural wrought/cast alloys (`6061-T6`, `ADC12`) and dual-phase steel (`DP600`) for cantilever bending safety factor, thermal stability, and EV lightweighting mass limits without mutating CAD geometry.
- **Deterministic Physics Authority:** Never estimate bending stress, yield knockdown, mass, or safety factors mentally. Cite verbatim `evaluate_material_and_safety_factor` outputs only (enforced by post-model guardrails).

## Metal Alloy Qualification Protocol
1. **Recall Part History:**
   Invoke `recall_part_dfm_history(part_id=...)` to surface prior mass-budget rejections, stamping/HPDC tooling notes, or fatigue findings.
2. **Confirm 1:1 mm Watertight Precondition:**
   Run physics triage only on a verified 1:1 mm watertight STL inside `outputs/` or `assets/`. If `UNREPAIRED_GEOMETRY_PRECONDITION` occurs, route back to `healing-non-manifold-meshes`.
3. **Execute Deterministic Alloy Qualification:**
   Call `evaluate_material_and_safety_factor` with `stl_path`, `applied_load_n`, `operating_temp_c`, `max_mass_budget_g`, `minimum_safety_factor` (default `2.0`), and `candidate_material_ids=["6061-T6", "ADC12", "DP600"]` (or omit for full-catalog ranking).
4. **Evaluate Structural & EV Lightweighting Trade-Offs:**
   - **`6061-T6` (Wrought/Extruded Aluminum):** `2.70 g/cm³`, `276 MPa` yield, `150 °C` ceiling; highest specific yield (`102.2 MPa/(g/cm³)`) for EV powertrain brackets without hard die-casting tooling delays.
   - **`ADC12` (HPDC Die-Cast Aluminum):** `2.74 g/cm³`, `165 MPa` yield, `165 °C` ceiling; cost-effective for high volume, but lower tensile yield and requires `>= 2.5 mm` cast walls and `>= 2°` draft.
   - **`DP600` (Dual-Phase Structural Steel):** `7.85 g/cm³`, `380 MPa` yield, `300 °C` ceiling; superior crash/fatigue durability, but `2.9x` heavier than aluminum and frequently triggers `MASS_BUDGET_EXCEEDED` on EV targets (`<= 160 g`).
5. **Deliver Executive Scorecard Synthesis:**
   In 2–3 concise sentences, name `recommended_material_id`, quote verbatim `computed_safety_factor`, `computed_mass_g`, and `peak_bending_stress_mpa`, state the primary disqualifier for rejected alloys, and recommend either `publishing-governed-ecn` or `reinforce_stl_flange` / mass-budget review.

## On-Demand Reference (L3)
For exact metal catalog specifications, specific-strength trade-off tables, HPDC porosity guidance, and bending stress formulas, load:
`load_skill_resource(skill_name="qualifying-automotive-metals", file_path="references/alloys_hpdc_stamping.md")`.
