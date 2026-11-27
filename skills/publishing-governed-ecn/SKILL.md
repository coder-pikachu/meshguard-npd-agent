---
name: publishing-governed-ecn
description: >-
  Publishes governed Rev_B Engineering Change Notices by compiling HITL sign-off
  briefs via prepare_hitl_ecn_brief, scrubbing PII notes, and releasing SHA-256
  packages via export_approved_ecn_revision. Do NOT use for unverified meshes,
  raw pre-flight, or speculative screening.
license: Apache-2.0
compatibility: MeshGuard NPD google-adk>=2.15.1, pydantic>=2.0, Python>=3.11
allowed-tools: prepare_hitl_ecn_brief export_approved_ecn_revision
metadata:
  tier: action-allowed
  owner: plm-compliance-team
  version: "1.0.0"
---

# Publishing Governed Engineering Change Notices (HITL Release Gate)

## Scope & Governance Tier
- **Tier:** `action-allowed` — publishes immutable `Rev_B` (or higher) CAD STL + SHA-256 signed ECN JSON release artifacts inside governed `outputs/`.
- **Mandatory HITL Gate:** `export_approved_ecn_revision` is wrapped in ADK `FunctionTool(..., require_confirmation=True)`. Never bypass human confirmation or fabricate ECN IDs / SHA-256 digests prior to confirmed tool execution.

## Governed ECN Release Protocol
1. **Compile Deterministic HITL Sign-Off Brief First:**
   Always invoke `prepare_hitl_ecn_brief(part_id=..., target_revision="Rev_B", selected_material_id=...)` before attempting export. This reads authoritative session telemetry (`latest_geometry_report`, `latest_repair_report`/`latest_repaired_geometry`, `latest_physics_evaluation`), computes exact before/after 1:1 mm geometry deltas and mass delta vs. baseline steel, and scrubs PII.
2. **Audit Mandatory Pre-Release Gates:**
   Verify from the brief that:
   - `validated_stl_path` points to a watertight, 1:1 mm normalized STL inside governed `outputs/` or `assets/`.
   - `selected_material_id` is a qualified catalog material (`6061-T6`, `PA66-GF30`, `DP600`, `ADC12`, or `ABS-PC`).
   - `verified_safety_factor >= 2.0` and matches session physics state (`±0.05`).
   - `verified_mass_g` matches session physics state (`±1.0 g`).
3. **Trigger Human-Confirmed ECN Export:**
   Call `export_approved_ecn_revision` with exact verbatim parameters (`part_id`, `validated_stl_path`, `selected_material_id`, `verified_safety_factor`, `verified_mass_g`, `engineer_signoff_note`, `target_revision="Rev_B"`, `overwrite=False`).
   - `engineer_signoff_note` is automatically scrubbed via `PIIRedactor` (emails, phones, VINs, supplier contract IDs, API keys) before writing artifacts or logs.
   - Respect the HITL confirmation pause until the lead engineer approves.
4. **Handle Pre-Release Rejections & Report Basenames Only:**
   If `export_approved_ecn_revision` returns `status="recoverable_error"` (e.g., `ECN_MATERIAL_NOT_QUALIFIED`, `ECN_SAFETY_FACTOR_BELOW_THRESHOLD`, `ECN_PHYSICS_STATE_MISMATCH`, `ECN_REVISION_ALREADY_RELEASED`), state the exact gate failure without claiming release and follow `recommended_next_tool`. On confirmed release, summarize in 2–3 concise sentences citing basenames only (`{part_id}_{target_revision}.stl`, `ECN-{part_id}-{target_revision}.json`).

## On-Demand Reference (L3)
For the complete 7-point PLM compliance checklist, authoritative cross-check tolerances, PII redaction markers, and error remediation matrix, load:
`load_skill_resource(skill_name="publishing-governed-ecn", file_path="references/hitl_ecn_checklist.md")`.
