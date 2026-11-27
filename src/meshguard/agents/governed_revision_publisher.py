"""Governed Engineering Change Notice (ECN) Revision Publisher with HITL Gate.

Human-in-the-Loop Governance:
- Dedicated specialist `LlmAgent` routed to `get_fast_model()` (`gemini-4-hydrogen`, `ThinkingLevel.MEDIUM`).
- Provides deterministic `prepare_hitl_ecn_brief` tool (wrapping `build_hitl_approval_summary(...)`)
  to synthesize before/after geometry diffs, qualified material selection, verified safety factor,
  and mass change directly from ADK session state for human reviewer sign-off.
- Wraps `export_approved_ecn_revision` inside ADK `FunctionTool(..., require_confirmation=True)`
  so irreversible `Rev_B` ECN publication pauses until a human engineer approves.
"""

from __future__ import annotations

import functools
import inspect
from collections.abc import Mapping
from typing import Annotated, Any

from google.adk.agents import LlmAgent
from google.adk.tools import FunctionTool, ToolContext
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from meshguard import tools as meshguard_tools
from meshguard.config.model_router import get_fast_model, get_fast_planner
from meshguard.observability.logging import log_structured_event
from meshguard.prompts.constitution import REVISION_PUBLISHER_CONSTITUTION
from meshguard.schemas.errors import GuidedErrorResponse
from meshguard.schemas.state_keys import (
    LATEST_GEOMETRY_REPORT,
    LATEST_PHYSICS_EVALUATION,
    LATEST_REPAIRED_GEOMETRY,
    LATEST_REPAIR_REPORT,
    REVISION_PUBLISHER_SUMMARY,
)
from meshguard.security.pii_redactor import get_pii_redactor
from meshguard.skills_loader import build_meshguard_skill_toolset
from meshguard.tools.export_approved_ecn import export_approved_ecn_revision

_cached_ecn_export_hitl_tool: FunctionTool | None = None
_cached_governed_revision_publisher: LlmAgent | None = None


class _PrepareHitlEcnBriefInput(BaseModel):
    """Strict Pydantic v2 input contract for `prepare_hitl_ecn_brief`."""

    model_config = ConfigDict(extra="forbid")

    part_id: str = Field(
        min_length=2,
        max_length=64,
        pattern=r"^[A-Za-z0-9_\-]+$",
        description="Canonical automotive NPD part identifier (e.g., 'EV-BRKT-402').",
    )
    target_revision: str = Field(
        default="Rev_B",
        min_length=2,
        max_length=32,
        pattern=r"^[A-Za-z0-9_\-\.]+$",
        description="Target Engineering Change Notice revision tag (e.g., 'Rev_B').",
    )
    selected_material_id: str | None = Field(
        default=None,
        min_length=2,
        max_length=32,
        pattern=r"^[A-Za-z0-9_\-\.]+$",
        description="Optional qualified material ID override (e.g., '6061-T6').",
    )

    @field_validator("part_id", "target_revision", mode="before")
    @classmethod
    def _strip_required_str(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip()
        return value

    @field_validator("selected_material_id", mode="before")
    @classmethod
    def _clean_material_id(cls, value: Any) -> Any:
        if value is None:
            return None
        if isinstance(value, str):
            cleaned = value.strip().upper()
            return cleaned or None
        return value


def _alias_adk_callable(candidate: Any, canonical_name: str) -> Any:
    """Ensure the callable wrapped by `FunctionTool` advertises its canonical tool name."""
    if isinstance(candidate, FunctionTool) and candidate.func is not None:
        candidate = candidate.func
    if getattr(candidate, "__name__", None) == canonical_name:
        return candidate
    if inspect.iscoroutinefunction(candidate):

        @functools.wraps(candidate)
        async def _async_alias(*args: Any, **kwargs: Any) -> Any:
            return await candidate(*args, **kwargs)

        _async_alias.__name__ = canonical_name
        return _async_alias

    @functools.wraps(candidate)
    def _sync_alias(*args: Any, **kwargs: Any) -> Any:
        return candidate(*args, **kwargs)

    _sync_alias.__name__ = canonical_name
    return _sync_alias


def _resolve_ecn_export_callable() -> Any:
    candidate = getattr(
        meshguard_tools,
        "export_approved_ecn_revision_adk",
        export_approved_ecn_revision,
    )
    return _alias_adk_callable(candidate, "export_approved_ecn_revision")


def build_ecn_export_hitl_tool() -> FunctionTool:
    """Wrap `export_approved_ecn_revision` in an ADK `FunctionTool` requiring human confirmation."""
    return FunctionTool(_resolve_ecn_export_callable(), require_confirmation=True)


def build_hitl_approval_summary(
    *,
    part_id: str,
    target_revision: str = "Rev_B",
    geometry_report: dict[str, Any] | None = None,
    repair_report: dict[str, Any] | None = None,
    physics_evaluation: dict[str, Any] | None = None,
    selected_material_id: str | None = None,
    baseline_material_id: str = "DP600",
) -> dict[str, Any]:
    """Synthesize a deterministic before/after engineering sign-off packet for HITL confirmation."""
    geo = geometry_report or {}
    rep = repair_report or {}
    phys = physics_evaluation or {}

    chosen_material = selected_material_id or phys.get("recommended_material_id") or "6061-T6"
    candidates = phys.get("candidates") or []

    chosen_candidate: dict[str, Any] = {}
    baseline_candidate: dict[str, Any] = {}
    for cand in candidates:
        if not isinstance(cand, dict):
            continue
        if cand.get("material_id") == chosen_material:
            chosen_candidate = cand
        if cand.get("material_id") == baseline_material_id:
            baseline_candidate = cand

    verified_sf = chosen_candidate.get("computed_safety_factor")
    verified_mass_g = chosen_candidate.get("computed_mass_g")
    baseline_mass_g = baseline_candidate.get("computed_mass_g")
    mass_delta_g: float | None = None
    if isinstance(verified_mass_g, (int, float)) and isinstance(baseline_mass_g, (int, float)):
        mass_delta_g = round(float(verified_mass_g) - float(baseline_mass_g), 2)

    geometry_diff = {
        "source_stl_path": rep.get("source_stl_path") or geo.get("stl_path"),
        "validated_stl_path": rep.get("repaired_stl_path") or phys.get("stl_path") or geo.get("stl_path"),
        "applied_scale_factor": rep.get("applied_scale_factor", 1.0),
        "before_extents_raw": rep.get("before_extents_raw")
        or (geo.get("bounding_box") or {}).get("extents_xyz"),
        "after_extents_mm": rep.get("after_extents_mm")
        or (geo.get("bounding_box") or {}).get("extents_xyz"),
        "before_watertight": rep.get("before_watertight", geo.get("is_watertight")),
        "after_watertight": rep.get("after_watertight", geo.get("is_watertight", True)),
    }

    summary_packet = get_pii_redactor().redact_payload(
        {
            "part_id": part_id,
            "target_revision": target_revision,
            "requires_human_confirmation": True,
            "geometry_diff": geometry_diff,
            "selected_material_id": chosen_material,
            "dfm_process": chosen_candidate.get("dfm_process"),
            "verified_safety_factor": verified_sf,
            "minimum_safety_factor": phys.get("minimum_safety_factor", 2.0),
            "verified_mass_g": verified_mass_g,
            "max_mass_budget_g": phys.get("max_mass_budget_g"),
            "mass_delta_vs_steel_baseline_g": mass_delta_g,
            "operating_conditions": {
                "applied_load_n": phys.get("applied_load_n"),
                "operating_temp_c": phys.get("operating_temp_c"),
            },
        }
    )

    log_structured_event(
        event_type="hitl_approval_summary_prepared",
        message=(
            f"Prepared HITL ECN sign-off summary for '{part_id}' ({target_revision}) "
            f"with material '{chosen_material}'."
        ),
        agent_name="governed_revision_publisher",
        payload=summary_packet,
    )
    return summary_packet


def _extract_mapping(state: Mapping[str, Any], *keys: str) -> dict[str, Any] | None:
    """Return the first non-empty dict stored under any of `keys` in session state."""
    for key in keys:
        value = state.get(key)
        if isinstance(value, Mapping):
            result = dict(value)
            partial = result.get("partial_metrics")
            if isinstance(partial, Mapping) and "bounding_box" not in result and "bounding_box" in partial:
                merged = dict(partial)
                merged.update({k: v for k, v in result.items() if k != "partial_metrics"})
                return merged
            return result
    return None


def prepare_hitl_ecn_brief(
    part_id: Annotated[
        str,
        Field(
            min_length=2,
            max_length=64,
            pattern=r"^[A-Za-z0-9_\-]+$",
            description="Canonical automotive NPD part identifier (e.g., 'EV-BRKT-402').",
        ),
    ],
    target_revision: Annotated[
        str,
        Field(
            min_length=2,
            max_length=32,
            pattern=r"^[A-Za-z0-9_\-\.]+$",
            description="Target Engineering Change Notice revision tag (e.g., 'Rev_B').",
        ),
    ] = "Rev_B",
    selected_material_id: Annotated[
        str | None,
        Field(
            max_length=32,
            description=(
                "Optional qualified material ID override (e.g., '6061-T6', 'PA66-GF30'); "
                "defaults to `recommended_material_id` from session physics telemetry."
            ),
        ),
    ] = None,
    tool_context: ToolContext | None = None,
) -> dict[str, Any]:
    """Assemble a deterministic, PII-scrubbed HITL ECN sign-off packet from session telemetry.

    Reads verified `LATEST_GEOMETRY_REPORT`, `LATEST_REPAIR_REPORT` / `LATEST_REPAIRED_GEOMETRY`,
    and `LATEST_PHYSICS_EVALUATION` directly from `tool_context.state` and delegates to
    `build_hitl_approval_summary(...)` so the human reviewer sees exact before/after geometry
    deltas, qualified material specs, safety factor, and mass change before confirming
    `export_approved_ecn_revision`.
    """
    try:
        validated = _PrepareHitlEcnBriefInput(
            part_id=part_id,
            target_revision=target_revision,
            selected_material_id=selected_material_id,
        )
    except (ValidationError, ValueError, TypeError) as exc:
        return GuidedErrorResponse(
            status="recoverable_error",
            error_code="INVALID_TOOL_INPUT",
            diagnosis=f"Input validation failed for prepare_hitl_ecn_brief: {exc}",
            recommended_next_tool="prepare_hitl_ecn_brief",
            suggested_parameters={
                "part_id": "EV-BRKT-402",
                "target_revision": "Rev_B",
            },
        ).model_dump()

    raw_state = getattr(tool_context, "state", None) if tool_context is not None else None
    state: Any = raw_state if (raw_state is not None and callable(getattr(raw_state, "get", None))) else {}

    geometry_report = _extract_mapping(state, LATEST_GEOMETRY_REPORT)
    repair_report = _extract_mapping(state, LATEST_REPAIR_REPORT, LATEST_REPAIRED_GEOMETRY)
    physics_evaluation = _extract_mapping(state, LATEST_PHYSICS_EVALUATION)

    summary_packet = build_hitl_approval_summary(
        part_id=validated.part_id,
        target_revision=validated.target_revision,
        geometry_report=geometry_report,
        repair_report=repair_report,
        physics_evaluation=physics_evaluation,
        selected_material_id=validated.selected_material_id,
    )
    return {
        "status": "hitl_brief_prepared",
        **summary_packet,
    }


def build_governed_revision_publisher() -> LlmAgent:
    """Construct the HITL-gated `governed_revision_publisher` specialist `LlmAgent`."""
    return LlmAgent(
        name="governed_revision_publisher",
        model=get_fast_model(),
        planner=get_fast_planner(),
        description=(
            "Governed Engineering Change Notice (ECN) release officer that compiles deterministic "
            "before/after geometry and thermo-mechanical verification briefs (`prepare_hitl_ecn_brief`) "
            "and triggers human-confirmed Rev_B CAD + JSON release packages."
        ),
        instruction=REVISION_PUBLISHER_CONSTITUTION,
        tools=[
            prepare_hitl_ecn_brief,
            build_ecn_export_hitl_tool(),
            build_meshguard_skill_toolset(["publishing-governed-ecn"]),
        ],
        output_key=REVISION_PUBLISHER_SUMMARY,
    )


def __getattr__(name: str) -> Any:
    global _cached_ecn_export_hitl_tool, _cached_governed_revision_publisher
    if name == "ecn_export_hitl_tool":
        if _cached_ecn_export_hitl_tool is None:
            _cached_ecn_export_hitl_tool = build_ecn_export_hitl_tool()
        return _cached_ecn_export_hitl_tool
    if name == "governed_revision_publisher":
        if _cached_governed_revision_publisher is None:
            _cached_governed_revision_publisher = build_governed_revision_publisher()
        return _cached_governed_revision_publisher
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))


__all__ = [
    "build_ecn_export_hitl_tool",
    "build_governed_revision_publisher",
    "build_hitl_approval_summary",
    "ecn_export_hitl_tool",
    "governed_revision_publisher",
    "prepare_hitl_ecn_brief",
]
