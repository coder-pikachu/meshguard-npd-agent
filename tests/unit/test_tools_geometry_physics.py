"""Comprehensive unit tests for Track A: 3D CAD Geometry, 4-View Rendering & Physics Tools."""

from __future__ import annotations

import ast
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from meshguard.observability.tracing import get_local_span_exporter  # noqa: E402
from meshguard.tools import (  # noqa: E402
    evaluate_material_and_safety_factor,
    export_approved_ecn_revision,
    inspect_stl_geometry,
    repair_and_scale_stl,
)
from scripts.generate_demo_stl import generate_defective_bracket_stl  # noqa: E402


class _StubToolContext:
    """Minimal stand-in for `google.adk.tools.tool_context.ToolContext` in direct unit tests."""

    def __init__(self) -> None:
        self.state: dict[str, Any] = {}


def test_generate_demo_stl_and_render_views(isolated_workspace: dict[str, Path]) -> None:
    stl_path = isolated_workspace["assets"] / "bracket_rev_a.stl"
    png_path = isolated_workspace["assets"] / "bracket_rev_a_views.png"

    summary = generate_defective_bracket_stl(output_stl_path=stl_path, render_png_path=png_path)

    assert stl_path.is_file()
    assert png_path.is_file()
    assert png_path.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    assert png_path.stat().st_size > 10_000

    assert summary["clean_watertight"] is True
    assert summary["clean_winding_consistent"] is True
    assert summary["defective_watertight"] is False
    assert summary["defective_winding_consistent"] is False
    assert summary["vertex_count"] >= 6_000
    assert 12_000 <= summary["face_count"] <= 30_000
    assert summary["extents_inches"] == (3.52, 1.6, 2.56)
    assert summary["expected_extents_mm"] == (89.408, 40.64, 65.024)
    assert 36_500.0 <= summary["clean_volume_mm3_at_25_4x"] <= 39_500.0
    assert 98.0 <= summary["expected_6061_t6_mass_g"] <= 107.0
    assert 285.0 <= summary["expected_dp600_steel_mass_g"] <= 310.0


def test_inspect_stl_geometry_flags_inch_hole_and_winding_defects(
    isolated_workspace: dict[str, Path],
) -> None:
    stl_path = isolated_workspace["assets"] / "bracket_rev_a.stl"
    generate_defective_bracket_stl(output_stl_path=stl_path)

    ctx = _StubToolContext()
    report = inspect_stl_geometry(
        stl_path="assets/bracket_rev_a.stl",
        part_id="EV-BRKT-402",
        tool_context=ctx,  # type: ignore[arg-type]
    )

    assert report["status"] == "recoverable_error"
    assert report["error_code"] == "UNIT_SCALE_INCH_ANOMALY"
    assert "NON_WATERTIGHT_MESH" in report["secondary_error_codes"]
    assert "INCONSISTENT_WINDING_NORMALS" in report["secondary_error_codes"]
    assert report["recommended_next_tool"] == "repair_and_scale_stl"
    assert report["suggested_parameters"]["scale_factor"] == 25.4
    assert report["suggested_parameters"]["output_stl_filename"] == "ev-brkt-402_repaired_mm.stl"

    metrics = report["partial_metrics"]
    assert metrics["is_watertight"] is False
    assert metrics["is_winding_consistent"] is False
    assert metrics["open_boundary_edge_count"] == 3
    assert metrics["non_manifold_edge_count"] == 0
    assert Path(metrics["orthographic_png_path"]).is_file()
    assert ctx.state["latest_geometry_report"]["passed_preflight"] is False


def test_repair_and_scale_stl_restores_manifold_mm_and_passes_reinspection(
    isolated_workspace: dict[str, Path],
) -> None:
    stl_path = isolated_workspace["assets"] / "bracket_rev_a.stl"
    generate_defective_bracket_stl(output_stl_path=stl_path)

    ctx = _StubToolContext()
    repaired = repair_and_scale_stl(
        source_stl_path="assets/bracket_rev_a.stl",
        output_stl_filename="bracket_repaired_mm.stl",
        scale_factor=25.4,
        fix_normals_and_winding=True,
        fill_missing_face_holes=True,
        flange_reinforcement_factor=1.0,
        tool_context=ctx,  # type: ignore[arg-type]
    )

    assert repaired["status"] == "repaired_and_normalized"
    assert repaired["before_watertight"] is False
    assert repaired["after_watertight"] is True
    assert repaired["before_winding_consistent"] is False
    assert repaired["after_winding_consistent"] is True
    assert repaired["before_extents_raw"] == (3.52, 1.6, 2.56)
    assert repaired["after_extents_mm"] == (89.408, 40.64, 65.024)
    assert repaired["effective_flange_thickness_mm"] == pytest.approx(4.064, abs=0.01)
    assert repaired["effective_flange_width_mm"] == pytest.approx(40.64, abs=0.01)
    assert repaired["effective_moment_arm_mm"] == 20.0
    assert 32_000.0 <= repaired["repaired_volume_mm3"] <= 44_000.0
    assert Path(repaired["repaired_stl_path"]).is_file()
    assert Path(repaired["orthographic_png_path"]).is_file()
    assert "latest_repaired_geometry" in ctx.state

    recheck = inspect_stl_geometry(
        stl_path="outputs/bracket_repaired_mm.stl",
        part_id="EV-BRKT-402",
        tool_context=ctx,  # type: ignore[arg-type]
    )
    assert recheck["status"] == "passed_preflight"
    assert recheck["inferred_unit_system"] == "millimeters"
    assert recheck["unit_scale_anomaly_detected"] is False
    assert recheck["is_watertight"] is True
    assert recheck["is_winding_consistent"] is True
    assert recheck["open_boundary_edge_count"] == 0
    assert recheck["non_manifold_edge_count"] == 0
    assert ctx.state["latest_geometry_report"]["passed_preflight"] is True


def test_evaluate_material_gatekeeper_and_full_catalog_physics(
    isolated_workspace: dict[str, Path],
) -> None:
    stl_path = isolated_workspace["assets"] / "bracket_rev_a.stl"
    generate_defective_bracket_stl(output_stl_path=stl_path)

    # 1. Unrepaired inch STL must be blocked before stress calculations
    blocked = evaluate_material_and_safety_factor(
        stl_path="assets/bracket_rev_a.stl",
        applied_load_n=450.0,
        operating_temp_c=110.0,
        max_mass_budget_g=160.0,
    )
    assert blocked["status"] == "recoverable_error"
    assert blocked["error_code"] == "UNREPAIRED_GEOMETRY_PRECONDITION"
    assert blocked["recommended_next_tool"] == "repair_and_scale_stl"

    # 2. Repair to 1:1 mm and evaluate full catalog
    ctx = _StubToolContext()
    repair_and_scale_stl(
        source_stl_path="assets/bracket_rev_a.stl",
        output_stl_filename="bracket_repaired_mm.stl",
        scale_factor=25.4,
        tool_context=ctx,  # type: ignore[arg-type]
    )

    eval_out = evaluate_material_and_safety_factor(
        stl_path="outputs/bracket_repaired_mm.stl",
        applied_load_n=450.0,
        operating_temp_c=110.0,
        max_mass_budget_g=160.0,
        tool_context=ctx,  # type: ignore[arg-type]
    )
    assert eval_out["status"] == "physics_evaluated"
    assert eval_out["recommended_material_id"] == "6061-T6"
    assert eval_out["qualified_material_ids"] == ["6061-T6"]
    assert "latest_physics_evaluation" in ctx.state

    by_id = {c["material_id"]: c for c in eval_out["candidates"]}
    al_6061 = by_id["6061-T6"]
    assert al_6061["peak_bending_stress_mpa"] == pytest.approx(115.65, abs=0.25)
    assert al_6061["computed_safety_factor"] == pytest.approx(2.265, abs=0.02)
    assert 85.0 <= al_6061["computed_mass_g"] <= 120.0
    assert al_6061["overall_qualified"] is True

    dp600 = by_id["DP600"]
    assert dp600["passes_safety_factor"] is True
    assert dp600["passes_mass_budget"] is False
    assert dp600["computed_mass_g"] > 160.0

    abs_pc = by_id["ABS-PC"]
    assert abs_pc["passes_thermal_limit"] is False


def test_guided_error_recovery_and_polymer_flange_reinforcement(
    isolated_workspace: dict[str, Path],
) -> None:
    stl_path = isolated_workspace["assets"] / "bracket_rev_a.stl"
    generate_defective_bracket_stl(output_stl_path=stl_path)
    repair_and_scale_stl(
        source_stl_path="assets/bracket_rev_a.stl",
        output_stl_filename="bracket_repaired_mm.stl",
        scale_factor=25.4,
    )

    # Explicit ABS-PC at 110 C -> THERMAL_CEILING_EXCEEDED
    thermal_err = evaluate_material_and_safety_factor(
        stl_path="outputs/bracket_repaired_mm.stl",
        applied_load_n=450.0,
        operating_temp_c=110.0,
        max_mass_budget_g=160.0,
        candidate_material_ids=["ABS-PC"],
    )
    assert thermal_err["status"] == "recoverable_error"
    assert thermal_err["error_code"] == "THERMAL_CEILING_EXCEEDED"
    assert thermal_err["recommended_next_tool"] == "evaluate_material_and_safety_factor"
    assert thermal_err["suggested_parameters"]["candidate_material_ids"] == [
        "6061-T6",
        "PA66-GF30",
    ]

    # Explicit PA66-GF30 at 1.0x flange -> INSUFFICIENT_SAFETY_FACTOR -> recommends 1.45x
    sf_err = evaluate_material_and_safety_factor(
        stl_path="outputs/bracket_repaired_mm.stl",
        applied_load_n=450.0,
        operating_temp_c=110.0,
        max_mass_budget_g=160.0,
        candidate_material_ids=["PA66-GF30"],
    )
    assert sf_err["status"] == "recoverable_error"
    assert sf_err["error_code"] == "INSUFFICIENT_SAFETY_FACTOR"
    assert sf_err["recommended_next_tool"] == "repair_and_scale_stl"
    suggested_factor = sf_err["suggested_parameters"]["flange_reinforcement_factor"]
    assert suggested_factor >= 1.45

    # Apply 1.45x flange reinforcement and re-evaluate without tool_context (pure STL geometry)
    reinforced = repair_and_scale_stl(
        source_stl_path="outputs/bracket_repaired_mm.stl",
        output_stl_filename="bracket_reinforced_mm.stl",
        scale_factor=1.0,
        flange_reinforcement_factor=1.45,
    )
    assert reinforced["after_watertight"] is True
    assert reinforced["after_winding_consistent"] is True
    assert reinforced["effective_flange_thickness_mm"] == pytest.approx(4.064 * 1.45, abs=0.02)

    poly_ok = evaluate_material_and_safety_factor(
        stl_path="outputs/bracket_reinforced_mm.stl",
        applied_load_n=450.0,
        operating_temp_c=110.0,
        max_mass_budget_g=160.0,
    )
    assert poly_ok["status"] == "physics_evaluated"
    assert "PA66-GF30" in poly_ok["qualified_material_ids"]
    # PA66-GF30 has relative_cost_index=1.0 < 6061-T6 (2.2), so it ranks #1
    assert poly_ok["recommended_material_id"] == "PA66-GF30"


def test_export_approved_ecn_gates_pii_scrubbing_and_sha256(
    isolated_workspace: dict[str, Path],
) -> None:
    stl_path = isolated_workspace["assets"] / "bracket_rev_a.stl"
    generate_defective_bracket_stl(output_stl_path=stl_path)
    repair_and_scale_stl(
        source_stl_path="assets/bracket_rev_a.stl",
        output_stl_filename="bracket_repaired_mm.stl",
        scale_factor=25.4,
    )

    # Gate 1: Reject safety factor < 2.0
    low_sf = export_approved_ecn_revision(
        part_id="EV-BRKT-402",
        validated_stl_path="outputs/bracket_repaired_mm.stl",
        selected_material_id="6061-T6",
        verified_safety_factor=1.65,
        verified_mass_g=102.21,
        engineer_signoff_note="Low safety factor gate verification.",
    )
    assert low_sf["status"] == "recoverable_error"
    assert low_sf["error_code"] == "ECN_SAFETY_FACTOR_BELOW_THRESHOLD"

    # Gate 2: Reject unrepaired STL
    bad_geo = export_approved_ecn_revision(
        part_id="EV-BRKT-402",
        validated_stl_path="assets/bracket_rev_a.stl",
        selected_material_id="6061-T6",
        verified_safety_factor=2.26,
        verified_mass_g=102.21,
        engineer_signoff_note="Unrepaired geometry gate verification.",
    )
    assert bad_geo["status"] == "recoverable_error"
    assert bad_geo["error_code"] == "UNVALIDATED_ECN_GEOMETRY"

    # Gate 3: Valid ECN export scrubs PII and signs STL with SHA-256
    ctx = _StubToolContext()
    raw_note = (
        "Signed off by lead engineer jane.doe@ev-motors.com (+1-313-555-0199) "
        "for prototype mule VIN 1HGCM82633A004352 under SUP-CNTR-99812."
    )
    ecn = export_approved_ecn_revision(
        part_id="EV-BRKT-402",
        validated_stl_path="outputs/bracket_repaired_mm.stl",
        target_revision="Rev_B",
        selected_material_id="6061-T6",
        verified_safety_factor=2.265,
        verified_mass_g=102.21,
        engineer_signoff_note=raw_note,
        tool_context=ctx,  # type: ignore[arg-type]
    )
    assert ecn["status"] == "ecn_released"
    assert ecn["ecn_id"] == "ECN-EV-BRKT-402-Rev_B"

    exported_stl = Path(ecn["exported_stl_path"])
    exported_json = Path(ecn["exported_ecn_json_path"])
    assert exported_stl.is_file()
    assert exported_json.is_file()
    assert ecn["sha256_stl_digest"] == hashlib.sha256(exported_stl.read_bytes()).hexdigest()

    manifest_text = exported_json.read_text(encoding="utf-8")
    assert "jane.doe@ev-motors.com" not in manifest_text
    assert "313-555-0199" not in manifest_text
    assert "1HGCM82633A004352" not in manifest_text
    assert "SUP-CNTR-99812" not in manifest_text

    manifest = json.loads(manifest_text)
    assert "[REDACTED_EMAIL]" in manifest["engineer_signoff_note"]
    assert "[REDACTED_PHONE]" in manifest["engineer_signoff_note"]
    assert "[REDACTED_VIN]" in manifest["engineer_signoff_note"]
    assert "[REDACTED_CONTRACT_ID]" in manifest["engineer_signoff_note"]
    assert ctx.state["latest_ecn_release"]["ecn_id"] == "ECN-EV-BRKT-402-Rev_B"


def test_path_confinement_missing_files_and_otel_spans(
    isolated_workspace: dict[str, Path],
) -> None:
    exporter = get_local_span_exporter()
    exporter.clear_memory_buffer()

    for evil_path in ("/etc/passwd", "../secret.stl", "assets/../../etc/passwd.stl"):
        r1 = inspect_stl_geometry(stl_path=evil_path)
        assert r1 == {**r1, "status": "policy_blocked", "error_code": "PATH_TRAVERSAL_BLOCKED"}

        r2 = repair_and_scale_stl(source_stl_path=evil_path)
        assert r2["status"] == "policy_blocked"
        assert r2["error_code"] == "PATH_TRAVERSAL_BLOCKED"

        r3 = evaluate_material_and_safety_factor(
            stl_path=evil_path,
            applied_load_n=450.0,
            operating_temp_c=110.0,
            max_mass_budget_g=160.0,
        )
        assert r3["status"] == "policy_blocked"
        assert r3["error_code"] == "PATH_TRAVERSAL_BLOCKED"

        r4 = export_approved_ecn_revision(
            part_id="EV-BRKT-402",
            validated_stl_path=evil_path,
            selected_material_id="6061-T6",
            verified_safety_factor=2.265,
            verified_mass_g=102.21,
            engineer_signoff_note="Path traversal gate verification.",
        )
        assert r4["status"] == "policy_blocked"
        assert r4["error_code"] == "PATH_TRAVERSAL_BLOCKED"

    missing = inspect_stl_geometry(stl_path="assets/does_not_exist.stl")
    assert missing["status"] == "recoverable_error"
    assert missing["error_code"] == "FILE_NOT_FOUND"

    span_names = {s["name"] for s in exporter.recorded_spans}
    assert "tool.inspect_stl_geometry" in span_names
    assert "tool.repair_and_scale_stl" in span_names
    assert "tool.evaluate_material_and_safety_factor" in span_names
    assert "tool.export_approved_ecn_revision" in span_names


def test_zero_print_calls_inside_tools_package() -> None:
    tools_dir = Path(__file__).resolve().parents[2] / "src" / "meshguard" / "tools"
    py_files = sorted(tools_dir.glob("*.py"))
    assert len(py_files) >= 7

    for py_file in py_files:
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                assert node.func.id != "print", f"Forbidden print() found in {py_file}"


def test_non_manifold_edge_detection_and_invalid_input_recovery(
    isolated_workspace: dict[str, Path],
) -> None:
    import numpy as np
    import trimesh

    # Create a 1:1 mm box with an extra T-junction fin triangle sharing edge (0, 1) -> 3 incident faces
    box = trimesh.creation.box(extents=[50.0, 40.0, 20.0])
    extra_vert = np.array([[0.0, 0.0, 35.0]], dtype=np.float64)
    verts = np.vstack([box.vertices, extra_vert])
    e0, e1 = int(box.faces[0, 0]), int(box.faces[0, 1])
    fin_face = np.array([[e0, e1, len(verts) - 1]], dtype=np.int64)
    nm_mesh = trimesh.Trimesh(vertices=verts, faces=np.vstack([box.faces, fin_face]), process=False)

    nm_stl = isolated_workspace["assets"] / "non_manifold_test.stl"
    nm_mesh.export(str(nm_stl), file_type="stl")

    nm_res = inspect_stl_geometry(stl_path="assets/non_manifold_test.stl", part_id="NM-01")
    assert nm_res["status"] == "recoverable_error"
    assert nm_res["partial_metrics"]["non_manifold_edge_count"] >= 1
    all_codes = [nm_res["error_code"], *nm_res["secondary_error_codes"]]
    assert "NON_MANIFOLD_EDGES" in all_codes

    # Invalid Pydantic inputs return GuidedErrorResponse instead of raising exceptions
    bad_ext = inspect_stl_geometry(stl_path="assets/not_stl.obj")
    assert bad_ext["status"] == "recoverable_error"
    assert bad_ext["error_code"] == "INVALID_TOOL_INPUT"

    bad_load = evaluate_material_and_safety_factor(
        stl_path="assets/non_manifold_test.stl",
        applied_load_n=-50.0,
        operating_temp_c=110.0,
        max_mass_budget_g=160.0,
    )
    assert bad_load["status"] == "recoverable_error"
    assert bad_load["error_code"] == "INVALID_TOOL_INPUT"


def test_adk_function_tool_wrapping_and_mass_budget_guided_error(
    isolated_workspace: dict[str, Path],
) -> None:
    from google.adk.tools.function_tool import FunctionTool

    wrapped_tools = [
        FunctionTool(inspect_stl_geometry),
        FunctionTool(repair_and_scale_stl),
        FunctionTool(evaluate_material_and_safety_factor),
        FunctionTool(export_approved_ecn_revision),
    ]
    assert [t.name for t in wrapped_tools] == [
        "inspect_stl_geometry",
        "repair_and_scale_stl",
        "evaluate_material_and_safety_factor",
        "export_approved_ecn_revision",
    ]

    stl_path = isolated_workspace["assets"] / "bracket_rev_a.stl"
    generate_defective_bracket_stl(output_stl_path=stl_path)
    repair_and_scale_stl(
        source_stl_path="assets/bracket_rev_a.stl",
        output_stl_filename="bracket_repaired_mm.stl",
        scale_factor=25.4,
    )

    mass_err = evaluate_material_and_safety_factor(
        stl_path="outputs/bracket_repaired_mm.stl",
        applied_load_n=450.0,
        operating_temp_c=110.0,
        max_mass_budget_g=160.0,
        candidate_material_ids=["DP600"],
    )
    assert mass_err["status"] == "recoverable_error"
    assert mass_err["error_code"] == "MASS_BUDGET_EXCEEDED"

    unknown_mat = evaluate_material_and_safety_factor(
        stl_path="outputs/bracket_repaired_mm.stl",
        applied_load_n=450.0,
        operating_temp_c=110.0,
        max_mass_budget_g=160.0,
        candidate_material_ids=["UNOBTANIUM-99"],
    )
    assert unknown_mat["status"] == "recoverable_error"
    assert unknown_mat["error_code"] == "UNKNOWN_MATERIAL_ID"


def test_meter_scale_1000x_chain_high_sf_ecn_and_float32_wall_tolerance(
    isolated_workspace: dict[str, Path],
) -> None:
    import trimesh

    # 1. Authentic meter-scale export (0.160 x 0.040 x 0.010 m -> 160 x 40 x 10 mm)
    meter_box = trimesh.creation.box(extents=(0.160, 0.040, 0.010))
    meter_stl = isolated_workspace["assets"] / "meter_wrench_sample.stl"
    meter_box.export(str(meter_stl))

    report = inspect_stl_geometry(
        stl_path="assets/meter_wrench_sample.stl",
        part_id="MTR-WRENCH-01",
        render_orthographic_views=False,
    )
    assert report["status"] == "recoverable_error"
    assert report["error_code"] == "UNIT_SCALE_METER_ANOMALY"
    assert report["suggested_parameters"]["scale_factor"] == pytest.approx(1000.0)
    assert report["partial_metrics"]["inferred_unit_system"] == "meters_suspected"

    # Precondition gate on raw meter STL also recommends 1000.0x scaling
    pre_err = evaluate_material_and_safety_factor(
        stl_path="assets/meter_wrench_sample.stl",
        applied_load_n=120.0,
        operating_temp_c=60.0,
        max_mass_budget_g=300.0,
    )
    assert pre_err["status"] == "recoverable_error"
    assert pre_err["error_code"] == "UNREPAIRED_GEOMETRY_PRECONDITION"
    assert "UNIT_SCALE_METER_ANOMALY" in pre_err["secondary_error_codes"]
    assert pre_err["suggested_parameters"]["scale_factor"] == pytest.approx(1000.0)

    # Repair by 1000x -> evaluate physics (high SF > 50) -> release ECN cleanly without SF ceiling error
    repaired = repair_and_scale_stl(
        source_stl_path="assets/meter_wrench_sample.stl",
        output_stl_filename="meter_wrench_mm.stl",
        scale_factor=1000.0,
    )
    assert repaired["status"] == "repaired_and_normalized"
    assert repaired["after_extents_mm"][0] == pytest.approx(160.0, abs=0.1)

    phys = evaluate_material_and_safety_factor(
        stl_path="outputs/meter_wrench_mm.stl",
        applied_load_n=50.0,
        operating_temp_c=40.0,
        max_mass_budget_g=300.0,
    )
    assert phys["status"] == "physics_evaluated"
    rec = phys["recommended_material_id"]
    assert rec is not None
    rec_cand = next(c for c in phys["candidates"] if c["material_id"] == rec)
    assert rec_cand["computed_safety_factor"] > 50.0

    ecn = export_approved_ecn_revision(
        part_id="MTR-WRENCH-01",
        validated_stl_path="outputs/meter_wrench_mm.stl",
        target_revision="Rev_B",
        selected_material_id=rec,
        verified_safety_factor=rec_cand["computed_safety_factor"],
        verified_mass_g=rec_cand["computed_mass_g"],
        engineer_signoff_note="Verified meter-scale 1000x normalization and high-SF release.",
    )
    assert ecn["status"] == "ecn_released"

    # 2. Float32 STL chord/tessellation tolerance: 1.9992 mm satisfies 2.0 mm min wall check
    thin_box = trimesh.creation.box(extents=(56.0, 30.0, 1.9992))
    thin_stl = isolated_workspace["assets"] / "float32_wall_sample.stl"
    thin_box.export(str(thin_stl))
    thin_phys = evaluate_material_and_safety_factor(
        stl_path="assets/float32_wall_sample.stl",
        applied_load_n=10.0,
        operating_temp_c=60.0,
        max_mass_budget_g=50.0,
    )
    assert thin_phys["status"] == "physics_evaluated"
    assert "6061-T6" in thin_phys["qualified_material_ids"]

