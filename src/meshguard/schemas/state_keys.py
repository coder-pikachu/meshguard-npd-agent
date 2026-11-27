"""Canonical Google ADK session state keys for MeshGuard NPD.

Centralizes all session-, user-, app-, and invocation-scoped (`temp:`) state keys
so tools, observability plugins, security guardrails, memory consolidation, and
sub-agents never diverge on state key names or clobber canonical engineering telemetry.
"""

from __future__ import annotations

# Session-scoped verified engineering telemetry (only updated on valid data, never clobbered by errors)
LATEST_GEOMETRY_REPORT: str = "latest_geometry_report"
LATEST_REPAIR_REPORT: str = "latest_repair_report"
LATEST_REPAIRED_GEOMETRY: str = "latest_repaired_geometry"  # Backward-compatible alias
LATEST_PHYSICS_EVALUATION: str = "latest_physics_evaluation"
LATEST_ECN_RELEASE: str = "latest_ecn_release"
LATEST_ORTHOGRAPHIC_ARTIFACT: str = "latest_orthographic_artifact"

# Specialist sub-agent output keys
GEOMETRY_INSPECTOR_SUMMARY: str = "geometry_inspector_summary"
MATERIALS_STRATEGIST_SUMMARY: str = "materials_strategist_summary"
REVISION_PUBLISHER_SUMMARY: str = "revision_publisher_summary"

# Invocation-scoped transient keys (`temp:` prefix — auto-cleared by ADK between turns)
TEMP_GEOMETRY_ERROR: str = "temp:latest_geometry_error"
TEMP_REPAIR_ERROR: str = "temp:latest_repair_error"
TEMP_PHYSICS_ERROR: str = "temp:latest_physics_error"
TEMP_ECN_ERROR: str = "temp:latest_ecn_error"
TEMP_LAST_CONSOLIDATED_HASH: str = "temp:last_consolidated_hash"

# User-scoped persistent preferences (`user:` prefix — shared across user sessions)
USER_MEMORY_OPT_OUT: str = "user:memory_opt_out"
USER_PREFERRED_MATERIAL_CLASS: str = "user:preferred_material_class"

# App-scoped constants (`app:` prefix — shared across all users/sessions)
APP_UNIT_WORLD_LAW: str = "app:unit_world_law"

# Persisted session-scoped watermark (tracks last consolidated state hash across turns)
LAST_CONSOLIDATED_STATE_HASH: str = "last_consolidated_state_hash"

__all__ = [
    "APP_UNIT_WORLD_LAW",
    "GEOMETRY_INSPECTOR_SUMMARY",
    "LAST_CONSOLIDATED_STATE_HASH",
    "LATEST_ECN_RELEASE",
    "LATEST_GEOMETRY_REPORT",
    "LATEST_ORTHOGRAPHIC_ARTIFACT",
    "LATEST_PHYSICS_EVALUATION",
    "LATEST_REPAIRED_GEOMETRY",
    "LATEST_REPAIR_REPORT",
    "MATERIALS_STRATEGIST_SUMMARY",
    "REVISION_PUBLISHER_SUMMARY",
    "TEMP_ECN_ERROR",
    "TEMP_GEOMETRY_ERROR",
    "TEMP_LAST_CONSOLIDATED_HASH",
    "TEMP_PHYSICS_ERROR",
    "TEMP_REPAIR_ERROR",
    "USER_MEMORY_OPT_OUT",
    "USER_PREFERRED_MATERIAL_CLASS",
]
