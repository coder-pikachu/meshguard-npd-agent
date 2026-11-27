"""A2UI v0.9 Deterministic Tool-as-Template Adapter & Open Protocols FastAPI Router.

Implements three enterprise open-protocol integration surfaces:
1. **A2UI v0.9 Hybrid Output Adapter (`build_a2ui_v09_hybrid_response`)**:
   Deterministically transforms raw MeshGuard tool payloads (`inspect_stl_geometry`,
   `repair_and_scale_stl`, `reinforce_stl_flange`, `evaluate_material_and_safety_factor`,
   `export_approved_ecn_revision`) into strict JSON-Schema-validated A2UI v0.9 declarative
   UI surfaces (`data`, `ui_available`, `ui.{version, surfaceId, catalogId,
   updateComponents, updateDataModel}`) with active PII redaction.
2. **A2A v0.3 Discovery (`GET /.well-known/agent.json`)**:
   Serves `src/meshguard/agent.json` with dynamic base-URL injection for cloud and local deployments.
3. **MCP `2025-06-18` Streamable HTTP (`POST /mcp`)**:
   Delegates JSON-RPC 2.0 requests (`initialize`, `tools/list`, `tools/call`) to
   `CadPhysicsMcpServer`, translating `X-MeshGuard-Human-Confirmed: true` into explicit
   HITL confirmation for `export_approved_ecn_revision`.
"""

from __future__ import annotations

import copy
import json
import logging
from pathlib import Path
from typing import Any, Literal

import jsonschema
from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from meshguard.mcp.cad_physics_server import (
    MCP_PROTOCOL_VERSION,
    get_cad_physics_mcp_server,
)
from meshguard.observability.logging import log_structured_event
from meshguard.security.pii_redactor import get_pii_redactor

A2UI_V09_VERSION: str = "0.9"
A2UI_V09_CATALOG_ID: str = "meshguard.npd.v09"

A2uiToolNameLiteral = Literal[
    "inspect_stl_geometry",
    "repair_and_scale_stl",
    "reinforce_stl_flange",
    "evaluate_material_and_safety_factor",
    "export_approved_ecn_revision",
]

SUPPORTED_A2UI_TOOLS: frozenset[str] = frozenset(
    {
        "inspect_stl_geometry",
        "repair_and_scale_stl",
        "reinforce_stl_flange",
        "evaluate_material_and_safety_factor",
        "export_approved_ecn_revision",
    }
)

_SURFACE_IDS: dict[str, str] = {
    "inspect_stl_geometry": "meshguard-geometry-preflight-surface",
    "repair_and_scale_stl": "meshguard-mesh-repair-surface",
    "reinforce_stl_flange": "meshguard-flange-reinforcement-surface",
    "evaluate_material_and_safety_factor": "meshguard-material-triage-surface",
    "export_approved_ecn_revision": "meshguard-ecn-release-surface",
}

_ERROR_STATUSES: frozenset[str] = frozenset(
    {"recoverable_error", "policy_blocked", "error"}
)

A2UI_V09_JSON_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "MeshGuardA2uiV09HybridResponse",
    "type": "object",
    "additionalProperties": False,
    "required": ["data", "ui_available", "ui"],
    "properties": {
        "data": {
            "type": "object",
        },
        "ui_available": {
            "type": "boolean",
        },
        "ui": {
            "type": "object",
            "additionalProperties": False,
            "required": [
                "version",
                "surfaceId",
                "catalogId",
                "updateComponents",
                "updateDataModel",
            ],
            "properties": {
                "version": {
                    "type": "string",
                    "const": A2UI_V09_VERSION,
                },
                "surfaceId": {
                    "type": "string",
                    "pattern": r"^meshguard-[a-z0-9-]+-surface$",
                },
                "catalogId": {
                    "type": "string",
                    "const": A2UI_V09_CATALOG_ID,
                },
                "updateComponents": {
                    "type": "array",
                    "minItems": 1,
                    "prefixItems": [
                        {
                            "type": "object",
                            "required": ["id", "component", "children"],
                            "properties": {
                                "id": {"const": "root"},
                                "component": {"const": "Card"},
                                "children": {
                                    "type": "array",
                                    "minItems": 1,
                                    "items": {"type": "string", "minLength": 1},
                                },
                                "props": {"type": "object"},
                                "dataBinding": {"type": "string"},
                            },
                            "additionalProperties": False,
                        }
                    ],
                    "items": {
                        "type": "object",
                        "additionalProperties": False,
                        "required": ["id", "component"],
                        "properties": {
                            "id": {"type": "string", "minLength": 1},
                            "component": {
                                "type": "string",
                                "enum": [
                                    "Card",
                                    "Row",
                                    "Column",
                                    "Text",
                                    "Badge",
                                    "MetricTile",
                                    "KeyValueList",
                                    "DataTable",
                                    "Image",
                                    "Alert",
                                    "Divider",
                                    "Button",
                                ],
                            },
                            "children": {
                                "type": "array",
                                "items": {"type": "string", "minLength": 1},
                            },
                            "props": {"type": "object"},
                            "dataBinding": {"type": "string"},
                        },
                    },
                },
                "updateDataModel": {
                    "type": "object",
                },
            },
        },
    },
}


class A2uiRenderRequest(BaseModel):
    """Strict request contract for `POST /api/studio/a2ui/render`."""

    model_config = ConfigDict(extra="forbid")

    tool_name: A2uiToolNameLiteral = Field(
        ...,
        description="Governed MeshGuard engineering tool name to render as an A2UI v0.9 surface.",
    )
    tool_result: dict[str, Any] = Field(
        ...,
        description="Structured JSON dictionary returned by the governed MeshGuard tool.",
    )


def _fmt_num(value: Any, decimals: int = 2, suffix: str = "") -> str:
    """Format numeric telemetry deterministically without fabricating missing values."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return f"{value:.{decimals}f}{suffix}"
    if value is None:
        return "N/A"
    return f"{value}{suffix}"


def _fmt_xyz(value: Any, unit: str = "mm") -> str:
    """Format a 3-element XYZ coordinate or extent sequence."""
    if isinstance(value, (list, tuple)) and len(value) == 3:
        parts = [_fmt_num(v, 2) for v in value]
        return f"{parts[0]} x {parts[1]} x {parts[2]} {unit}"
    return "N/A"


def _build_error_surface(
    tool_name: str,
    surface_id: str,
    data: dict[str, Any],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Build deterministic A2UI v0.9 error/remediation card for GuidedErrorResponse payloads."""
    status = str(data.get("status") or "recoverable_error")
    error_code = str(data.get("error_code") or "UNKNOWN_ERROR")
    diagnosis = str(data.get("diagnosis") or "Engineering gate blocked progression.")
    next_tool = str(data.get("recommended_next_tool") or "escalate_to_human_engineer")
    suggested_params = data.get("suggested_parameters")
    if not isinstance(suggested_params, dict):
        suggested_params = {}
    secondary_codes = data.get("secondary_error_codes")
    if not isinstance(secondary_codes, list):
        secondary_codes = []

    tone = "danger" if status == "policy_blocked" else "warning"
    components: list[dict[str, Any]] = [
        {
            "id": "root",
            "component": "Card",
            "children": [
                "header_row",
                "error_alert",
                "remediation_kv",
            ],
            "props": {"elevation": "raised", "tone": tone},
        },
        {
            "id": "header_row",
            "component": "Row",
            "children": ["title_text", "status_badge"],
            "props": {"justify": "space-between", "align": "center"},
        },
        {
            "id": "title_text",
            "component": "Text",
            "props": {"variant": "heading", "text": f"{tool_name} — Guided Recovery"},
        },
        {
            "id": "status_badge",
            "component": "Badge",
            "props": {"tone": tone, "label": error_code},
            "dataBinding": "/error_code",
        },
        {
            "id": "error_alert",
            "component": "Alert",
            "props": {
                "severity": tone,
                "title": f"Gate Status: {status}",
                "message": diagnosis,
            },
            "dataBinding": "/diagnosis",
        },
        {
            "id": "remediation_kv",
            "component": "KeyValueList",
            "props": {
                "items": [
                    {"label": "Primary Error Code", "value": error_code},
                    {
                        "label": "Secondary Codes",
                        "value": ", ".join(str(c) for c in secondary_codes) or "None",
                    },
                    {"label": "Recommended Next Tool", "value": next_tool},
                    {
                        "label": "Suggested Parameters",
                        "value": json.dumps(suggested_params, sort_keys=True, default=str),
                    },
                ]
            },
            "dataBinding": "/remediation",
        },
    ]

    data_model: dict[str, Any] = {
        "tool_name": tool_name,
        "surface_id": surface_id,
        "status": status,
        "error_code": error_code,
        "secondary_error_codes": [str(c) for c in secondary_codes],
        "diagnosis": diagnosis,
        "remediation": {
            "recommended_next_tool": next_tool,
            "suggested_parameters": suggested_params,
        },
    }
    return components, data_model


def _build_inspect_surface(
    data: dict[str, Any],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    bbox = data.get("bounding_box") if isinstance(data.get("bounding_box"), dict) else {}
    extents = bbox.get("extents_xyz")
    is_watertight = bool(data.get("is_watertight", False))
    is_winding_ok = bool(data.get("is_winding_consistent", False))
    unit_system = str(data.get("inferred_unit_system") or "millimeters")
    png_path = data.get("orthographic_png_path")

    root_children = ["header_row", "metrics_row", "topology_kv"]
    components: list[dict[str, Any]] = [
        {
            "id": "root",
            "component": "Card",
            "children": root_children,
            "props": {"elevation": "raised", "tone": "success"},
        },
        {
            "id": "header_row",
            "component": "Row",
            "children": ["title_text", "status_badge"],
            "props": {"justify": "space-between", "align": "center"},
        },
        {
            "id": "title_text",
            "component": "Text",
            "props": {
                "variant": "heading",
                "text": f"CAD Pre-Flight Metrology — {data.get('part_id', 'Unknown Part')}",
            },
        },
        {
            "id": "status_badge",
            "component": "Badge",
            "props": {"tone": "success", "label": "PASSED 1:1 MM PRE-FLIGHT"},
            "dataBinding": "/status",
        },
        {
            "id": "metrics_row",
            "component": "Row",
            "children": ["volume_tile", "area_tile", "flange_tile"],
            "props": {"gap": "md"},
        },
        {
            "id": "volume_tile",
            "component": "MetricTile",
            "props": {
                "label": "Mesh Volume",
                "value": _fmt_num(data.get("volume_mm3"), 2, " mm³"),
            },
            "dataBinding": "/metrics/volume_mm3",
        },
        {
            "id": "area_tile",
            "component": "MetricTile",
            "props": {
                "label": "Surface Area",
                "value": _fmt_num(data.get("surface_area_mm2"), 2, " mm²"),
            },
            "dataBinding": "/metrics/surface_area_mm2",
        },
        {
            "id": "flange_tile",
            "component": "MetricTile",
            "props": {
                "label": "Est. Flange Thickness",
                "value": _fmt_num(data.get("estimated_flange_thickness_mm"), 2, " mm"),
            },
            "dataBinding": "/metrics/estimated_flange_thickness_mm",
        },
        {
            "id": "topology_kv",
            "component": "KeyValueList",
            "props": {
                "items": [
                    {"label": "STL Asset", "value": str(data.get("stl_path") or "N/A")},
                    {"label": "Inferred Unit System", "value": unit_system},
                    {"label": "Bounding Box (XYZ)", "value": _fmt_xyz(extents, "mm")},
                    {
                        "label": "Manifold Watertight",
                        "value": "Yes" if is_watertight else "No",
                    },
                    {
                        "label": "Winding Consistent",
                        "value": "Yes" if is_winding_ok else "No",
                    },
                    {
                        "label": "Open / Non-Manifold Edges",
                        "value": (
                            f"{data.get('open_boundary_edge_count', 0)} / "
                            f"{data.get('non_manifold_edge_count', 0)}"
                        ),
                    },
                    {
                        "label": "Vertices / Faces",
                        "value": (
                            f"{data.get('vertex_count', 'N/A')} / "
                            f"{data.get('face_count', 'N/A')}"
                        ),
                    },
                ]
            },
            "dataBinding": "/topology",
        },
    ]

    if isinstance(png_path, str) and png_path.strip():
        root_children.append("ortho_preview")
        components.append(
            {
                "id": "ortho_preview",
                "component": "Image",
                "props": {
                    "src": png_path,
                    "alt": f"4-View Orthographic Pre-Flight Projection ({data.get('part_id', 'CAD')})",
                },
                "dataBinding": "/orthographic_png_path",
            }
        )

    data_model: dict[str, Any] = {
        "tool_name": "inspect_stl_geometry",
        "status": str(data.get("status") or "passed_preflight"),
        "part_id": str(data.get("part_id") or ""),
        "stl_path": str(data.get("stl_path") or ""),
        "orthographic_png_path": png_path,
        "metrics": {
            "volume_mm3": data.get("volume_mm3"),
            "surface_area_mm2": data.get("surface_area_mm2"),
            "estimated_flange_thickness_mm": data.get("estimated_flange_thickness_mm"),
        },
        "topology": {
            "inferred_unit_system": unit_system,
            "is_watertight": is_watertight,
            "is_winding_consistent": is_winding_ok,
            "open_boundary_edge_count": data.get("open_boundary_edge_count", 0),
            "non_manifold_edge_count": data.get("non_manifold_edge_count", 0),
            "bounding_box_xyz_mm": list(extents) if isinstance(extents, (list, tuple)) else None,
        },
    }
    return components, data_model


def _build_repair_surface(
    data: dict[str, Any],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    png_path = data.get("orthographic_png_path")
    root_children = ["header_row", "metrics_row", "delta_table"]
    components: list[dict[str, Any]] = [
        {
            "id": "root",
            "component": "Card",
            "children": root_children,
            "props": {"elevation": "raised", "tone": "info"},
        },
        {
            "id": "header_row",
            "component": "Row",
            "children": ["title_text", "status_badge"],
            "props": {"justify": "space-between", "align": "center"},
        },
        {
            "id": "title_text",
            "component": "Text",
            "props": {"variant": "heading", "text": "Deterministic STL Repair & 1:1 mm Scaling"},
        },
        {
            "id": "status_badge",
            "component": "Badge",
            "props": {"tone": "success", "label": "REPAIRED & NORMALIZED"},
            "dataBinding": "/status",
        },
        {
            "id": "metrics_row",
            "component": "Row",
            "children": ["scale_tile", "volume_tile", "flange_tile"],
            "props": {"gap": "md"},
        },
        {
            "id": "scale_tile",
            "component": "MetricTile",
            "props": {
                "label": "Applied Scale Factor",
                "value": _fmt_num(data.get("applied_scale_factor"), 2, "x"),
            },
            "dataBinding": "/applied_scale_factor",
        },
        {
            "id": "volume_tile",
            "component": "MetricTile",
            "props": {
                "label": "Repaired Volume",
                "value": _fmt_num(data.get("repaired_volume_mm3"), 2, " mm³"),
            },
            "dataBinding": "/repaired_volume_mm3",
        },
        {
            "id": "flange_tile",
            "component": "MetricTile",
            "props": {
                "label": "Effective Flange Thickness",
                "value": _fmt_num(data.get("effective_flange_thickness_mm"), 2, " mm"),
            },
            "dataBinding": "/effective_flange_thickness_mm",
        },
        {
            "id": "delta_table",
            "component": "DataTable",
            "props": {
                "columns": ["Metric", "Before Repair", "After Repair (1:1 mm)"],
                "rows": [
                    [
                        "Manifold Watertight",
                        "Yes" if data.get("before_watertight") else "No",
                        "Yes" if data.get("after_watertight") else "No",
                    ],
                    [
                        "Winding Consistent",
                        "Yes" if data.get("before_winding_consistent") else "No",
                        "Yes" if data.get("after_winding_consistent") else "No",
                    ],
                    [
                        "Bounding Box Extents",
                        _fmt_xyz(data.get("before_extents_raw"), "raw"),
                        _fmt_xyz(data.get("after_extents_mm"), "mm"),
                    ],
                    [
                        "STL File Path",
                        str(data.get("source_stl_path") or "N/A"),
                        str(data.get("repaired_stl_path") or "N/A"),
                    ],
                ],
            },
            "dataBinding": "/deltas",
        },
    ]

    if isinstance(png_path, str) and png_path.strip():
        root_children.append("ortho_preview")
        components.append(
            {
                "id": "ortho_preview",
                "component": "Image",
                "props": {
                    "src": png_path,
                    "alt": "4-View Orthographic Projection of Repaired 1:1 mm STL",
                },
                "dataBinding": "/orthographic_png_path",
            }
        )

    data_model: dict[str, Any] = {
        "tool_name": "repair_and_scale_stl",
        "status": str(data.get("status") or "repaired_and_normalized"),
        "source_stl_path": str(data.get("source_stl_path") or ""),
        "repaired_stl_path": str(data.get("repaired_stl_path") or ""),
        "applied_scale_factor": data.get("applied_scale_factor"),
        "flange_reinforcement_factor": data.get("flange_reinforcement_factor"),
        "repaired_volume_mm3": data.get("repaired_volume_mm3"),
        "effective_flange_thickness_mm": data.get("effective_flange_thickness_mm"),
        "orthographic_png_path": png_path,
        "deltas": {
            "before_watertight": data.get("before_watertight"),
            "after_watertight": data.get("after_watertight"),
            "before_winding_consistent": data.get("before_winding_consistent"),
            "after_winding_consistent": data.get("after_winding_consistent"),
        },
    }
    return components, data_model


def _build_reinforce_surface(
    data: dict[str, Any],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    png_path = data.get("orthographic_png_path")
    root_children = ["header_row", "metrics_row", "reinforcement_table"]
    components: list[dict[str, Any]] = [
        {
            "id": "root",
            "component": "Card",
            "children": root_children,
            "props": {"elevation": "raised", "tone": "info"},
        },
        {
            "id": "header_row",
            "component": "Row",
            "children": ["title_text", "status_badge"],
            "props": {"justify": "space-between", "align": "center"},
        },
        {
            "id": "title_text",
            "component": "Text",
            "props": {"variant": "heading", "text": "DFM Flange Wall Reinforcement"},
        },
        {
            "id": "status_badge",
            "component": "Badge",
            "props": {"tone": "success", "label": "FLANGE REINFORCED"},
            "dataBinding": "/status",
        },
        {
            "id": "metrics_row",
            "component": "Row",
            "children": ["factor_tile", "thickness_tile", "volume_tile"],
            "props": {"gap": "md"},
        },
        {
            "id": "factor_tile",
            "component": "MetricTile",
            "props": {
                "label": "Thickening Multiplier",
                "value": _fmt_num(data.get("flange_reinforcement_factor"), 2, "x"),
            },
            "dataBinding": "/flange_reinforcement_factor",
        },
        {
            "id": "thickness_tile",
            "component": "MetricTile",
            "props": {
                "label": "New Flange Thickness",
                "value": _fmt_num(data.get("effective_flange_thickness_mm"), 2, " mm"),
            },
            "dataBinding": "/effective_flange_thickness_mm",
        },
        {
            "id": "volume_tile",
            "component": "MetricTile",
            "props": {
                "label": "Reinforced Volume",
                "value": _fmt_num(data.get("repaired_volume_mm3"), 2, " mm³"),
            },
            "dataBinding": "/repaired_volume_mm3",
        },
        {
            "id": "reinforcement_table",
            "component": "DataTable",
            "props": {
                "columns": ["Structural Parameter", "Before", "After Reinforcement"],
                "rows": [
                    [
                        "Flange Thickness",
                        _fmt_num(data.get("before_flange_thickness_mm"), 2, " mm"),
                        _fmt_num(data.get("effective_flange_thickness_mm"), 2, " mm"),
                    ],
                    [
                        "Mesh Volume",
                        _fmt_num(data.get("before_volume_mm3"), 2, " mm³"),
                        _fmt_num(data.get("repaired_volume_mm3"), 2, " mm³"),
                    ],
                    [
                        "Bounding Box Extents",
                        _fmt_xyz(data.get("before_extents_mm"), "mm"),
                        _fmt_xyz(data.get("after_extents_mm"), "mm"),
                    ],
                    [
                        "Output STL",
                        str(data.get("source_stl_path") or "N/A"),
                        str(
                            data.get("reinforced_stl_path")
                            or data.get("repaired_stl_path")
                            or "N/A"
                        ),
                    ],
                ],
            },
            "dataBinding": "/deltas",
        },
    ]

    if isinstance(png_path, str) and png_path.strip():
        root_children.append("ortho_preview")
        components.append(
            {
                "id": "ortho_preview",
                "component": "Image",
                "props": {
                    "src": png_path,
                    "alt": "4-View Orthographic Projection of Flange-Reinforced STL",
                },
                "dataBinding": "/orthographic_png_path",
            }
        )

    data_model: dict[str, Any] = {
        "tool_name": "reinforce_stl_flange",
        "status": str(data.get("status") or "flange_reinforced"),
        "source_stl_path": str(data.get("source_stl_path") or ""),
        "reinforced_stl_path": str(
            data.get("reinforced_stl_path") or data.get("repaired_stl_path") or ""
        ),
        "flange_reinforcement_factor": data.get("flange_reinforcement_factor"),
        "effective_flange_thickness_mm": data.get("effective_flange_thickness_mm"),
        "repaired_volume_mm3": data.get("repaired_volume_mm3"),
        "orthographic_png_path": png_path,
        "deltas": {
            "before_flange_thickness_mm": data.get("before_flange_thickness_mm"),
            "after_flange_thickness_mm": data.get("effective_flange_thickness_mm"),
            "before_volume_mm3": data.get("before_volume_mm3"),
            "after_volume_mm3": data.get("repaired_volume_mm3"),
        },
    }
    return components, data_model


def _build_material_triage_surface(
    data: dict[str, Any],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    recommended_id = data.get("recommended_material_id")
    qualified_ids = data.get("qualified_material_ids")
    if not isinstance(qualified_ids, list):
        qualified_ids = []
    candidates = data.get("candidates")
    if not isinstance(candidates, list):
        candidates = []

    table_rows: list[list[str]] = []
    for cand in candidates:
        if not isinstance(cand, dict):
            continue
        disq = cand.get("disqualification_reasons")
        reason_str = ", ".join(str(r) for r in disq) if isinstance(disq, list) and disq else "Qualified"
        table_rows.append(
            [
                str(cand.get("material_id") or "N/A"),
                str(cand.get("material_name") or "N/A"),
                _fmt_num(cand.get("computed_mass_g"), 2, " g"),
                _fmt_num(cand.get("peak_bending_stress_mpa"), 2, " MPa"),
                _fmt_num(cand.get("derated_yield_strength_mpa"), 2, " MPa"),
                _fmt_num(cand.get("computed_safety_factor"), 2, "x"),
                "PASS" if cand.get("overall_qualified") else f"FAIL ({reason_str})",
            ]
        )

    badge_tone = "success" if recommended_id else "warning"
    badge_label = f"RECOMMENDED: {recommended_id}" if recommended_id else "NO QUALIFIED MATERIAL"

    components: list[dict[str, Any]] = [
        {
            "id": "root",
            "component": "Card",
            "children": ["header_row", "boundary_row", "candidates_table"],
            "props": {"elevation": "raised", "tone": badge_tone},
        },
        {
            "id": "header_row",
            "component": "Row",
            "children": ["title_text", "recommended_badge"],
            "props": {"justify": "space-between", "align": "center"},
        },
        {
            "id": "title_text",
            "component": "Text",
            "props": {
                "variant": "heading",
                "text": "Thermo-Mechanical Material & Safety Factor Triage",
            },
        },
        {
            "id": "recommended_badge",
            "component": "Badge",
            "props": {"tone": badge_tone, "label": badge_label},
            "dataBinding": "/recommended_material_id",
        },
        {
            "id": "boundary_row",
            "component": "Row",
            "children": ["load_tile", "temp_tile", "mass_tile", "sf_tile"],
            "props": {"gap": "sm"},
        },
        {
            "id": "load_tile",
            "component": "MetricTile",
            "props": {
                "label": "Applied Load",
                "value": _fmt_num(data.get("applied_load_n"), 1, " N"),
            },
            "dataBinding": "/boundary_conditions/applied_load_n",
        },
        {
            "id": "temp_tile",
            "component": "MetricTile",
            "props": {
                "label": "Operating Temp",
                "value": _fmt_num(data.get("operating_temp_c"), 1, " °C"),
            },
            "dataBinding": "/boundary_conditions/operating_temp_c",
        },
        {
            "id": "mass_tile",
            "component": "MetricTile",
            "props": {
                "label": "Max Mass Budget",
                "value": _fmt_num(data.get("max_mass_budget_g"), 1, " g"),
            },
            "dataBinding": "/boundary_conditions/max_mass_budget_g",
        },
        {
            "id": "sf_tile",
            "component": "MetricTile",
            "props": {
                "label": "Min Safety Factor",
                "value": _fmt_num(data.get("minimum_safety_factor"), 2, "x"),
            },
            "dataBinding": "/boundary_conditions/minimum_safety_factor",
        },
        {
            "id": "candidates_table",
            "component": "DataTable",
            "props": {
                "columns": [
                    "Material ID",
                    "Alloy / Polymer",
                    "Mass",
                    "Bending Stress",
                    "Derated Yield",
                    "Safety Factor",
                    "Qualification",
                ],
                "rows": table_rows,
            },
            "dataBinding": "/candidates",
        },
    ]

    data_model: dict[str, Any] = {
        "tool_name": "evaluate_material_and_safety_factor",
        "status": str(data.get("status") or "physics_evaluated"),
        "stl_path": str(data.get("stl_path") or ""),
        "recommended_material_id": recommended_id,
        "qualified_material_ids": [str(mid) for mid in qualified_ids],
        "boundary_conditions": {
            "applied_load_n": data.get("applied_load_n"),
            "operating_temp_c": data.get("operating_temp_c"),
            "max_mass_budget_g": data.get("max_mass_budget_g"),
            "minimum_safety_factor": data.get("minimum_safety_factor"),
            "flange_thickness_mm": data.get("flange_thickness_mm"),
        },
        "candidates": candidates,
    }
    return components, data_model


def _build_ecn_release_surface(
    data: dict[str, Any],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    ecn_id = str(data.get("ecn_id") or "PENDING")
    part_id = str(data.get("part_id") or "N/A")
    target_rev = str(data.get("target_revision") or "Rev_B")
    material_id = str(data.get("selected_material_id") or "N/A")
    sha256_digest = str(data.get("sha256_stl_digest") or "N/A")

    components: list[dict[str, Any]] = [
        {
            "id": "root",
            "component": "Card",
            "children": ["header_row", "metrics_row", "provenance_kv"],
            "props": {"elevation": "raised", "tone": "success"},
        },
        {
            "id": "header_row",
            "component": "Row",
            "children": ["title_text", "status_badge"],
            "props": {"justify": "space-between", "align": "center"},
        },
        {
            "id": "title_text",
            "component": "Text",
            "props": {
                "variant": "heading",
                "text": f"ECN Release Certificate — {part_id} ({target_rev})",
            },
        },
        {
            "id": "status_badge",
            "component": "Badge",
            "props": {"tone": "success", "label": f"RELEASED: {ecn_id}"},
            "dataBinding": "/ecn_id",
        },
        {
            "id": "metrics_row",
            "component": "Row",
            "children": ["material_tile", "sf_tile", "mass_tile"],
            "props": {"gap": "md"},
        },
        {
            "id": "material_tile",
            "component": "MetricTile",
            "props": {"label": "Approved Material", "value": material_id},
            "dataBinding": "/selected_material_id",
        },
        {
            "id": "sf_tile",
            "component": "MetricTile",
            "props": {
                "label": "Verified Safety Factor",
                "value": _fmt_num(data.get("verified_safety_factor"), 2, "x"),
            },
            "dataBinding": "/verified_safety_factor",
        },
        {
            "id": "mass_tile",
            "component": "MetricTile",
            "props": {
                "label": "Verified Mass",
                "value": _fmt_num(data.get("verified_mass_g"), 2, " g"),
            },
            "dataBinding": "/verified_mass_g",
        },
        {
            "id": "provenance_kv",
            "component": "KeyValueList",
            "props": {
                "items": [
                    {"label": "ECN Identifier", "value": ecn_id},
                    {"label": "Part ID / Revision", "value": f"{part_id} / {target_rev}"},
                    {
                        "label": "Exported STL Artifact",
                        "value": str(data.get("exported_stl_path") or "N/A"),
                    },
                    {
                        "label": "Exported ECN Manifest",
                        "value": str(data.get("exported_ecn_json_path") or "N/A"),
                    },
                    {"label": "STL SHA-256 Digest", "value": sha256_digest},
                ]
            },
            "dataBinding": "/provenance",
        },
    ]

    data_model: dict[str, Any] = {
        "tool_name": "export_approved_ecn_revision",
        "status": str(data.get("status") or "ecn_released"),
        "ecn_id": ecn_id,
        "part_id": part_id,
        "target_revision": target_rev,
        "selected_material_id": material_id,
        "verified_safety_factor": data.get("verified_safety_factor"),
        "verified_mass_g": data.get("verified_mass_g"),
        "provenance": {
            "exported_stl_path": str(data.get("exported_stl_path") or ""),
            "exported_ecn_json_path": str(data.get("exported_ecn_json_path") or ""),
            "sha256_stl_digest": sha256_digest,
        },
    }
    return components, data_model


def build_a2ui_v09_hybrid_response(
    tool_name: str,
    tool_result: dict[str, Any],
) -> dict[str, Any]:
    """Deterministically build and JSON-Schema-validate an A2UI v0.9 Hybrid Output envelope.

    Supports all five MeshGuard NPD engineering tools (`inspect_stl_geometry`,
    `repair_and_scale_stl`, `reinforce_stl_flange`, `evaluate_material_and_safety_factor`,
    and `export_approved_ecn_revision`) across both nominal and GuidedErrorResponse states.
    """
    cleaned_tool = str(tool_name).strip()
    if cleaned_tool not in SUPPORTED_A2UI_TOOLS:
        raise ValueError(
            f"Unsupported A2UI tool_name '{tool_name}'. Expected one of: "
            f"{sorted(SUPPORTED_A2UI_TOOLS)}."
        )
    if not isinstance(tool_result, dict):
        raise ValueError("tool_result must be a JSON object dictionary.")

    redactor = get_pii_redactor()
    scrubbed_raw = redactor.redact_payload(copy.deepcopy(tool_result))
    scrubbed_data: dict[str, Any] = json.loads(json.dumps(scrubbed_raw, default=str))
    surface_id = _SURFACE_IDS[cleaned_tool]
    status_val = str(scrubbed_data.get("status") or "").strip().lower()

    if status_val in _ERROR_STATUSES:
        components, data_model = _build_error_surface(
            cleaned_tool,
            surface_id,
            scrubbed_data,
        )
    elif cleaned_tool == "inspect_stl_geometry":
        components, data_model = _build_inspect_surface(scrubbed_data)
    elif cleaned_tool == "repair_and_scale_stl":
        components, data_model = _build_repair_surface(scrubbed_data)
    elif cleaned_tool == "reinforce_stl_flange":
        components, data_model = _build_reinforce_surface(scrubbed_data)
    elif cleaned_tool == "evaluate_material_and_safety_factor":
        components, data_model = _build_material_triage_surface(scrubbed_data)
    else:
        components, data_model = _build_ecn_release_surface(scrubbed_data)

    envelope: dict[str, Any] = {
        "data": scrubbed_data,
        "ui_available": True,
        "ui": {
            "version": A2UI_V09_VERSION,
            "surfaceId": surface_id,
            "catalogId": A2UI_V09_CATALOG_ID,
            "updateComponents": components,
            "updateDataModel": data_model,
        },
    }

    jsonschema.validate(instance=envelope, schema=A2UI_V09_JSON_SCHEMA)
    return envelope


def _load_agent_card_payload(request: Request) -> dict[str, Any]:
    """Load `src/meshguard/agent.json` and dynamically inject the active request base URL."""
    card_path = Path(__file__).resolve().parent.parent / "agent.json"
    if not card_path.is_file():
        raise HTTPException(
            status_code=500,
            detail="A2A Agent Card file 'src/meshguard/agent.json' is missing.",
        )
    raw_card = json.loads(card_path.read_text(encoding="utf-8"))
    if not isinstance(raw_card, dict):
        raise HTTPException(status_code=500, detail="Malformed A2A Agent Card JSON.")

    base_url = str(request.base_url).rstrip("/")
    if base_url:
        raw_card["url"] = f"{base_url}/a2a/meshguard"
    return raw_card


protocols_router = APIRouter(
    tags=["MeshGuard Open Protocols (MCP / A2A / A2UI)"],
)
router = protocols_router


@protocols_router.get("/.well-known/agent.json")
async def serve_a2a_agent_card(request: Request) -> JSONResponse:
    """Serve the formal A2A v0.3 Agent Card for MeshGuard NPD Coordinator."""
    card = _load_agent_card_payload(request)
    log_structured_event(
        event_type="a2a_agent_card_served",
        message="Served A2A v0.3 Agent Card at /.well-known/agent.json.",
        agent_name="meshguard_protocols_router",
        payload={"agent_name": card.get("name"), "url": card.get("url")},
    )
    return JSONResponse(content=card, media_type="application/json")


@protocols_router.post("/mcp", response_model=None)
async def handle_mcp_streamable_http(request: Request) -> Response:
    """Streamable HTTP MCP `2025-06-18` JSON-RPC 2.0 endpoint for CAD & physics tools."""
    try:
        raw_body = await request.body()
        payload = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        log_structured_event(
            event_type="mcp_http_parse_error",
            message=f"Rejected malformed JSON payload on POST /mcp: {exc}",
            agent_name="meshguard_protocols_router",
            level=logging.WARNING,
        )
        return JSONResponse(
            status_code=400,
            content={
                "jsonrpc": "2.0",
                "id": None,
                "error": {
                    "code": -32700,
                    "message": "Parse error: request body must be valid JSON-RPC 2.0 JSON.",
                },
            },
            headers={"MCP-Protocol-Version": MCP_PROTOCOL_VERSION},
        )

    human_confirmed = (
        request.headers.get("x-meshguard-human-confirmed", "").strip().lower() == "true"
    )
    mcp_server = get_cad_physics_mcp_server()
    rpc_response = await mcp_server.handle_jsonrpc_request(
        payload,
        human_confirmed=human_confirmed,
    )
    if rpc_response is None:
        return Response(
            status_code=202,
            headers={"MCP-Protocol-Version": MCP_PROTOCOL_VERSION},
        )
    return JSONResponse(
        status_code=200,
        content=rpc_response,
        headers={"MCP-Protocol-Version": MCP_PROTOCOL_VERSION},
    )


@protocols_router.post("/api/studio/a2ui/render")
async def render_a2ui_surface(body: A2uiRenderRequest) -> JSONResponse:
    """Render a deterministic, JSON-Schema-validated A2UI v0.9 Hybrid Output surface."""
    try:
        hybrid_payload = build_a2ui_v09_hybrid_response(
            body.tool_name,
            body.tool_result,
        )
    except (ValueError, jsonschema.ValidationError) as exc:
        log_structured_event(
            event_type="a2ui_render_validation_error",
            message=f"Failed to render A2UI v0.9 surface for '{body.tool_name}': {exc}",
            agent_name="meshguard_protocols_router",
            level=logging.WARNING,
            payload={"tool_name": body.tool_name},
        )
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    log_structured_event(
        event_type="a2ui_surface_rendered",
        message=f"Rendered A2UI v0.9 surface '{hybrid_payload['ui']['surfaceId']}'.",
        agent_name="meshguard_protocols_router",
        payload={
            "tool_name": body.tool_name,
            "surface_id": hybrid_payload["ui"]["surfaceId"],
            "component_count": len(hybrid_payload["ui"]["updateComponents"]),
        },
    )
    return JSONResponse(content=hybrid_payload, media_type="application/json")


__all__ = [
    "A2UI_V09_CATALOG_ID",
    "A2UI_V09_JSON_SCHEMA",
    "A2UI_V09_VERSION",
    "SUPPORTED_A2UI_TOOLS",
    "A2uiRenderRequest",
    "A2uiToolNameLiteral",
    "build_a2ui_v09_hybrid_response",
    "protocols_router",
    "router",
]
