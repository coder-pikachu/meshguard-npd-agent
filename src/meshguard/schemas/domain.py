"""Strict Pydantic v2 domain schemas for MeshGuard NPD tools and Engineering Change Notices.

Enforces explicit JSON schema contracts by validating physical bounds,
units, file extensions, and path-traversal constraints across all tool inputs and outputs.
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class PathConfinementError(ValueError):
    """Raised when a requested file path escapes governed `assets/` or `outputs/` directories."""


MaterialIdLiteral = Literal["6061-T6", "PA66-GF30", "DP600", "ADC12", "ABS-PC"]
"""Governed automotive material identifiers registered in `data/materials_knowledge_fabric.json`."""


def validate_safe_stl_path_syntax(value: str) -> str:
    """Validate basic filename safety before resolving against governed workspace roots."""
    cleaned = value.strip()
    if not cleaned:
        raise ValueError("STL path must not be empty.")
    if "\x00" in cleaned:
        raise PathConfinementError("Null byte detected in STL path.")
    parts = Path(cleaned).parts
    if ".." in parts:
        raise PathConfinementError(
            f"Path traversal token '..' is prohibited in governed NPD path: '{cleaned}'."
        )
    if Path(cleaned).suffix.lower() != ".stl":
        raise ValueError(f"Expected '.stl' CAD mesh extension, got '{Path(cleaned).suffix}'.")
    return cleaned


# ==============================================================================
# Tool 1: inspect_stl_geometry
# ==============================================================================


class InspectStlInput(BaseModel):
    """Strict input contract for `inspect_stl_geometry`."""

    model_config = ConfigDict(extra="forbid")

    stl_path: str = Field(
        ...,
        min_length=5,
        max_length=512,
        description="Path to the candidate STL mesh inside `assets/` or `outputs/` (e.g., 'assets/bracket_rev_a.stl').",
    )
    part_id: str = Field(
        default="EV-BRKT-402",
        min_length=2,
        max_length=64,
        pattern=r"^[A-Za-z0-9_\-]+$",
        description="Canonical automotive NPD part identifier.",
    )
    expected_min_dimension_mm: float = Field(
        default=15.0,
        gt=1.0,
        le=5000.0,
        description="Minimum expected largest bounding-box dimension in millimeters (flags 25.4x inch-scale anomalies below threshold).",
    )
    render_orthographic_views: bool = Field(
        default=True,
        description="Whether to render a 4-view orthographic PNG (Front, Side, Top, Isometric) for multimodal visual inspection.",
    )

    @field_validator("stl_path")
    @classmethod
    def _check_stl_path(cls, value: str) -> str:
        return validate_safe_stl_path_syntax(value)


class BoundingBoxMm(BaseModel):
    """3D axis-aligned bounding box dimensions in millimeters (or raw file units prior to scaling)."""

    model_config = ConfigDict(extra="forbid")

    extents_xyz: tuple[float, float, float] = Field(
        ...,
        description="Bounding box dimensions (X, Y, Z) in mesh units.",
    )
    min_corner_xyz: tuple[float, float, float] = Field(
        ...,
        description="Minimum corner coordinates (X, Y, Z).",
    )
    max_corner_xyz: tuple[float, float, float] = Field(
        ...,
        description="Maximum corner coordinates (X, Y, Z).",
    )


class InspectStlOutput(BaseModel):
    """Strict output contract for a passing 1:1 millimeter `inspect_stl_geometry` pre-flight."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["passed_preflight"] = "passed_preflight"
    part_id: str
    stl_path: str
    inferred_unit_system: Literal["millimeters", "inches_suspected", "meters_suspected"]
    unit_scale_anomaly_detected: bool
    is_watertight: bool
    is_winding_consistent: bool
    open_boundary_edge_count: int = Field(ge=0)
    non_manifold_edge_count: int = Field(ge=0)
    vertex_count: int = Field(gt=0)
    face_count: int = Field(gt=0)
    bounding_box: BoundingBoxMm
    estimated_flange_thickness_mm: float = Field(gt=0.0)
    volume_mm3: float = Field(gt=0.0)
    surface_area_mm2: float = Field(gt=0.0)
    center_of_mass_xyz_mm: tuple[float, float, float]
    orthographic_png_path: str | None = None
    orthographic_artifact_name: str | None = None


# ==============================================================================
# Tool 2: repair_and_scale_stl
# ==============================================================================


class RepairAndScaleStlInput(BaseModel):
    """Strict input contract for `repair_and_scale_stl`."""

    model_config = ConfigDict(extra="forbid")

    source_stl_path: str = Field(
        ...,
        min_length=5,
        max_length=512,
        description="Path to the defective or mis-scaled source STL inside `assets/` or `outputs/`.",
    )
    output_stl_filename: str = Field(
        default="bracket_repaired_mm.stl",
        min_length=5,
        max_length=128,
        description="Filename (written inside `outputs/`) for the repaired 1:1 mm STL candidate.",
    )
    scale_factor: float = Field(
        default=1.0,
        gt=0.01,
        le=1000.0,
        description="Isotropic coordinate scale factor to convert mesh into 1:1 millimeters (default 1.0; explicitly pass 25.4 for inches or 1000.0 for meters).",
    )
    fix_normals_and_winding: bool = Field(
        default=True,
        description="Repair inverted triangle winding and outward-facing facet normals.",
    )
    fill_missing_face_holes: bool = Field(
        default=True,
        description="Close open boundary holes to restore manifold watertightness.",
    )
    flange_reinforcement_factor: float = Field(
        default=1.0,
        ge=1.0,
        le=2.5,
        description="Optional structural wall/flange thickening multiplier (>=1.0) applied for DFM polymer reinforcement.",
    )

    @field_validator("source_stl_path", "output_stl_filename")
    @classmethod
    def _check_paths(cls, value: str) -> str:
        return validate_safe_stl_path_syntax(value)


class RepairAndScaleStlOutput(BaseModel):
    """Strict output contract returning before/after geometric deltas from `repair_and_scale_stl`."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["repaired_and_normalized"] = "repaired_and_normalized"
    source_stl_path: str
    repaired_stl_path: str
    applied_scale_factor: float
    flange_reinforcement_factor: float
    before_watertight: bool
    after_watertight: bool
    before_winding_consistent: bool
    after_winding_consistent: bool
    before_extents_raw: tuple[float, float, float]
    after_extents_mm: tuple[float, float, float]
    effective_flange_thickness_mm: float = Field(gt=0.0)
    effective_flange_width_mm: float = Field(gt=0.0)
    effective_moment_arm_mm: float = Field(gt=0.0)
    repaired_volume_mm3: float = Field(gt=0.0)
    repaired_surface_area_mm2: float = Field(gt=0.0)
    orthographic_png_path: str | None = None
    orthographic_artifact_name: str | None = None


# ==============================================================================
# Tool 2B: reinforce_stl_flange
# ==============================================================================


class ReinforceStlFlangeInput(BaseModel):
    """Strict input contract for dedicated 1:1 mm flange thickening (`reinforce_stl_flange`)."""

    model_config = ConfigDict(extra="forbid")

    source_stl_path: str = Field(
        ...,
        min_length=5,
        max_length=512,
        description="Path to an existing watertight 1:1 millimeter STL mesh inside `assets/` or `outputs/`.",
    )
    output_stl_filename: str = Field(
        default="bracket_reinforced_mm.stl",
        min_length=5,
        max_length=128,
        description="Filename (written inside `outputs/`) for the flange-reinforced 1:1 mm STL candidate.",
    )
    flange_reinforcement_factor: float = Field(
        default=1.45,
        gt=1.0,
        le=2.5,
        description="Structural flange wall thickening multiplier strictly in (1.0, 2.5] (e.g., 1.45 for PA66-GF30 polymer DFM).",
    )

    @field_validator("source_stl_path", "output_stl_filename")
    @classmethod
    def _check_paths(cls, value: str) -> str:
        return validate_safe_stl_path_syntax(value)


class ReinforceStlFlangeOutput(BaseModel):
    """Strict output contract for `reinforce_stl_flange` before/after flange thickening deltas."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["flange_reinforced"] = "flange_reinforced"
    source_stl_path: str
    reinforced_stl_path: str
    repaired_stl_path: str
    applied_scale_factor: float = 1.0
    flange_reinforcement_factor: float = Field(gt=1.0, le=2.5)
    before_watertight: bool = True
    after_watertight: bool
    before_winding_consistent: bool = True
    after_winding_consistent: bool
    before_extents_mm: tuple[float, float, float]
    after_extents_mm: tuple[float, float, float]
    before_flange_thickness_mm: float = Field(gt=0.0)
    effective_flange_thickness_mm: float = Field(gt=0.0)
    effective_flange_width_mm: float = Field(gt=0.0)
    effective_moment_arm_mm: float = Field(gt=0.0)
    before_volume_mm3: float = Field(gt=0.0)
    repaired_volume_mm3: float = Field(gt=0.0)
    repaired_surface_area_mm2: float = Field(gt=0.0)
    orthographic_png_path: str | None = None
    orthographic_artifact_name: str | None = None


# ==============================================================================
# Tool 3: evaluate_material_and_safety_factor
# ==============================================================================


class EvaluateMaterialInput(BaseModel):
    """Strict input contract for `evaluate_material_and_safety_factor`."""

    model_config = ConfigDict(extra="forbid")

    stl_path: str = Field(
        ...,
        min_length=5,
        max_length=512,
        description="Path to the watertight 1:1 millimeter STL mesh to evaluate.",
    )
    applied_load_n: float = Field(
        ...,
        gt=0.0,
        le=500_000.0,
        description="Applied cyclic mounting force in Newtons (N), e.g., 450.0.",
    )
    operating_temp_c: float = Field(
        ...,
        ge=-60.0,
        le=500.0,
        description="Maximum continuous under-hood operating temperature in Celsius (°C), e.g., 110.0.",
    )
    max_mass_budget_g: float = Field(
        ...,
        gt=0.05,
        le=100_000.0,
        description="Maximum allowable component mass budget in grams (g), e.g., 160.0.",
    )
    flange_thickness_mm: float | None = Field(
        default=None,
        gt=0.5,
        le=1000.0,
        description="Override critical flange thickness in mm; if omitted, inferred deterministically from mesh geometry.",
    )
    candidate_material_ids: list[str] | None = Field(
        default=None,
        description=(
            "Optional subset of material IDs from `materials_knowledge_fabric.json` "
            "(valid catalog IDs: '6061-T6', 'PA66-GF30', 'DP600', 'ADC12', 'ABS-PC'; "
            "evaluates all catalog materials when omitted)."
        ),
    )
    minimum_safety_factor: float = Field(
        default=2.0,
        ge=1.1,
        le=10.0,
        description="Required minimum automotive dynamic yield safety factor (default 2.0).",
    )

    @field_validator("stl_path")
    @classmethod
    def _check_stl(cls, value: str) -> str:
        return validate_safe_stl_path_syntax(value)


class CandidateMaterialEvaluation(BaseModel):
    """Physics-grounded evaluation result for a single automotive material."""

    model_config = ConfigDict(extra="forbid")

    material_id: str
    material_name: str
    dfm_process: str
    computed_mass_g: float
    peak_bending_stress_mpa: float
    derated_yield_strength_mpa: float
    computed_safety_factor: float
    max_service_temp_c: float
    passes_safety_factor: bool
    passes_thermal_limit: bool
    passes_mass_budget: bool
    passes_wall_thickness_dfm: bool
    overall_qualified: bool
    disqualification_reasons: list[str] = Field(default_factory=list)
    relative_cost_index: float


class EvaluateMaterialOutput(BaseModel):
    """Strict output contract for `evaluate_material_and_safety_factor`."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["physics_evaluated"] = "physics_evaluated"
    stl_path: str
    mesh_volume_mm3: float
    flange_thickness_mm: float
    flange_width_mm: float
    effective_moment_arm_mm: float
    applied_load_n: float
    operating_temp_c: float
    max_mass_budget_g: float
    minimum_safety_factor: float
    recommended_material_id: str | None
    qualified_material_ids: list[str]
    candidates: list[CandidateMaterialEvaluation]


# ==============================================================================
# Tool 4: export_approved_ecn_revision
# ==============================================================================


class ExportApprovedEcnInput(BaseModel):
    """Strict input contract for HITL-gated `export_approved_ecn_revision`."""

    model_config = ConfigDict(extra="forbid")

    part_id: str = Field(
        ...,
        min_length=2,
        max_length=64,
        pattern=r"^[A-Za-z0-9_\-]+$",
        description="Canonical automotive part ID (e.g., 'EV-BRKT-402').",
    )
    validated_stl_path: str = Field(
        ...,
        min_length=5,
        max_length=512,
        description="Path to the watertight, 1:1 mm validated STL file.",
    )
    target_revision: str = Field(
        default="Rev_B",
        pattern=r"^Rev_[A-Z0-9]+$",
        description="Target engineering revision tag (e.g., 'Rev_B').",
    )
    selected_material_id: str = Field(
        ...,
        min_length=2,
        max_length=32,
        description=(
            "Approved material identifier from `materials_knowledge_fabric.json` "
            "(valid catalog IDs: '6061-T6', 'PA66-GF30', 'DP600', 'ADC12', 'ABS-PC')."
        ),
    )
    verified_safety_factor: float = Field(
        ...,
        ge=1.1,
        le=10_000.0,
        description=(
            "Deterministic safety factor computed by `evaluate_material_and_safety_factor` "
            "(>= 2.0 required for automotive ECN release)."
        ),
    )
    verified_mass_g: float = Field(
        ...,
        gt=0.05,
        le=100_000.0,
        description="Deterministic component mass in grams computed from mesh volume and material density.",
    )
    engineer_signoff_note: str = Field(
        ...,
        min_length=5,
        max_length=1000,
        description="Human reviewer approval rationale or DFM release note (PII-scrubbed prior to storage).",
    )
    overwrite: bool = Field(
        default=False,
        description=(
            "Allow overwriting an existing released ECN revision with different geometry/material "
            "(default False)."
        ),
    )

    @field_validator("validated_stl_path")
    @classmethod
    def _check_stl(cls, value: str) -> str:
        return validate_safe_stl_path_syntax(value)


class ExportApprovedEcnOutput(BaseModel):
    """Strict output contract for `export_approved_ecn_revision`."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["ecn_released"] = "ecn_released"
    ecn_id: str
    part_id: str
    target_revision: str
    selected_material_id: str
    verified_safety_factor: float
    verified_mass_g: float
    exported_stl_path: str
    exported_ecn_json_path: str
    sha256_stl_digest: str
