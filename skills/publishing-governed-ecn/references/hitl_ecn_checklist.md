# HITL Engineering Change Notice (ECN) Compliance Checklist (L3 Reference)

## 1. Seven-Point Pre-Release Verification Gate
`export_approved_ecn_revision` enforces every check deterministically before writing release artifacts:
1. **Path Confinement:** `validated_stl_path` must resolve strictly inside governed `assets/` or `outputs/` (`PATH_TRAVERSAL_BLOCKED` otherwise).
2. **Watertight 1:1 mm Geometry Gate:** Re-loads the candidate STL with `process=False` and verifies `is_watertight == True`, `is_winding_consistent == True`, and no inch/meter unit-scale anomaly (`UNVALIDATED_ECN_GEOMETRY`).
3. **Hard Automotive Safety-Factor Floor:** Requires `verified_safety_factor >= 2.0` (`ECN_SAFETY_FACTOR_BELOW_THRESHOLD`).
4. **Authoritative Session Physics Cross-Check:** When `latest_physics_evaluation` exists in session state:
   - `selected_material_id` must have `overall_qualified == True` (`ECN_MATERIAL_NOT_QUALIFIED`).
   - `verified_safety_factor` must match tool telemetry within `±0.05` and `verified_mass_g` within `±1.0 g` (`ECN_PHYSICS_STATE_MISMATCH`).
5. **Revision Immutability Guard:** Prevents overwriting an existing released ECN revision with different geometry or material unless `overwrite=True` is explicitly approved (`ECN_REVISION_ALREADY_RELEASED`, recommending the next revision tag such as `Rev_C`).
6. **Active PII & Secret Redaction:** Passes `engineer_signoff_note` and all log/JSON fields through `PIIRedactor` (Cloud DLP primary + deterministic regex fallback), replacing sensitive strings with `[REDACTED_EMAIL]`, `[REDACTED_PHONE]`, `[REDACTED_VIN]`, `[REDACTED_CONTRACT_ID]`, and `[REDACTED_API_KEY]`.
7. **Cryptographic Integrity & Artifact Naming:** Writes `outputs/{part_id}_{target_revision}.stl` and `outputs/ECN-{part_id}-{target_revision}.json` containing the verified `sha256_stl_digest`.

## 2. ECN Error-Code Remediation Matrix

| `error_code` | Trigger Condition | Recommended Next Action |
| --- | --- | --- |
| `UNVALIDATED_ECN_GEOMETRY` | STL is non-watertight, inverted normals, or unscaled | Route to `repair_and_scale_stl` (`healing-non-manifold-meshes`), then re-qualify. |
| `ECN_SAFETY_FACTOR_BELOW_THRESHOLD` | `verified_safety_factor < 2.0` | Re-run `evaluate_material_and_safety_factor` or thicken flange via `reinforce_stl_flange`. |
| `ECN_MATERIAL_NOT_QUALIFIED` | Selected material failed thermal, mass, SF, or DFM wall rules in session state | Switch to `recommended_material_id` or remediate geometry before re-attempting `prepare_hitl_ecn_brief`. |
| `ECN_PHYSICS_STATE_MISMATCH` | Supplied SF (`> ±0.05`) or mass (`> ±1.0 g`) deviates from tool telemetry | Re-read verbatim fields from `prepare_hitl_ecn_brief` and retry `export_approved_ecn_revision`. |
| `ECN_REVISION_ALREADY_RELEASED` | Target revision already exists with different geometry/material and `overwrite=False` | Advance `target_revision` (e.g., `Rev_C`) or obtain explicit approval to pass `overwrite=True`. |
