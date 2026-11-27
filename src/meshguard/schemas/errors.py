"""Guided error recovery schemas for deterministic LLM tool self-healing."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class GuidedErrorResponse(BaseModel):
    """Structured error payload guiding the LLM to remediate domain or input failures cleanly.

    Instead of raising raw Python exceptions that terminate multi-step engineering workflows,
    every MeshGuard NPD tool returns a serialized `GuidedErrorResponse` with machine-readable
    diagnostics and concrete next-step tool parameters.
    """

    model_config = ConfigDict(extra="forbid")

    status: Literal["recoverable_error", "policy_blocked"] = Field(
        default="recoverable_error",
        description="Indicates a recoverable engineering defect or enforced security boundary.",
    )
    error_code: str = Field(
        ...,
        min_length=3,
        description=(
            "Canonical machine-readable code (e.g., NON_WATERTIGHT_MESH, UNIT_SCALE_INCH_ANOMALY, "
            "CORRUPT_STL_FILE, EMPTY_STL_MESH, ECN_MATERIAL_NOT_QUALIFIED, ECN_PHYSICS_STATE_MISMATCH)."
        ),
    )
    secondary_error_codes: list[str] = Field(
        default_factory=list,
        description="Additional co-occurring engineering defect codes detected during pre-flight.",
    )
    diagnosis: str = Field(
        ...,
        min_length=10,
        description="Detailed physical root-cause explanation including exact measured values and units.",
    )
    recommended_next_tool: str = Field(
        ...,
        description="Exact tool name the LLM agent should invoke next, or 'escalate_to_human_engineer'.",
    )
    suggested_parameters: dict[str, Any] = Field(
        default_factory=dict,
        description="Concrete validated argument dictionary to pass to `recommended_next_tool`.",
    )
    partial_metrics: dict[str, Any] = Field(
        default_factory=dict,
        description="Deterministic telemetry captured prior to gating (e.g., raw bounding box, 4-view PNG path).",
    )
