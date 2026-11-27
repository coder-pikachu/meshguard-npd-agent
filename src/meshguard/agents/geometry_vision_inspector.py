"""Geometry & Multimodal Orthographic Vision Inspector Sub-Agent.

Multi-Agent Separation of Concerns & Multimodal Visual Inspection:
- Dedicated specialist `LlmAgent` routed to `get_vision_model()` (`gemini-4-hydrogen`, `ThinkingLevel.LOW`).
- Equipped with deterministic mesh metrology (`inspect_stl_geometry`), isotropic unit-scaling /
  manifold hole-healing (`repair_and_scale_stl`), targeted flange thickening (`reinforce_stl_flange`
  when available), cross-session part lineage recall (`recall_part_dfm_history`), and ADK
  `LoadArtifactsTool()` for retrieving stored orthographic inspection sheets.
- Wires `attach_orthographic_views_callback` (`before_model_callback`) to inject real `image/png`
  bytes of the latest 4-view orthographic CAD sheet directly into `LlmRequest.contents`.
"""

from __future__ import annotations

import asyncio
import functools
import inspect
import logging
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from google.adk.agents import LlmAgent
from google.adk.agents.callback_context import CallbackContext
from google.adk.models import LlmRequest, LlmResponse
from google.adk.tools.base_tool import BaseTool
from google.adk.tools.load_artifacts_tool import LoadArtifactsTool
from google.genai import types

from meshguard import tools as meshguard_tools
from meshguard.config.model_router import get_vision_model, get_vision_planner
from meshguard.config.settings import get_settings
from meshguard.memory.knowledge_fabric import recall_part_dfm_history
from meshguard.observability.logging import log_structured_event
from meshguard.prompts.constitution import GEOMETRY_INSPECTOR_CONSTITUTION
from meshguard.schemas.state_keys import (
    GEOMETRY_INSPECTOR_SUMMARY,
    LATEST_GEOMETRY_REPORT,
    LATEST_ORTHOGRAPHIC_ARTIFACT,
)
from meshguard.skills_loader import build_meshguard_skill_toolset
from meshguard.tools.inspect_stl_geometry import inspect_stl_geometry
from meshguard.tools.repair_and_scale_stl import repair_and_scale_stl

_TEMP_LAST_ATTACHED_ORTHO_KEY: str = "temp:last_attached_ortho_artifact"
_cached_geometry_vision_inspector: LlmAgent | None = None


def _alias_adk_tool(candidate: Any, canonical_name: str) -> Any:
    """Ensure an ADK tool callable advertises its canonical tool name (`*_adk` -> canonical)."""
    if isinstance(candidate, BaseTool):
        return candidate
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


def _extract_ortho_artifact_ref(state: Mapping[str, Any]) -> tuple[str | None, str | None]:
    """Extract `(artifact_name, raw_png_path)` from session state without mutating state."""
    raw_artifact = state.get(LATEST_ORTHOGRAPHIC_ARTIFACT)
    raw_geo = state.get(LATEST_GEOMETRY_REPORT)

    geo_png_path: str | None = None
    if isinstance(raw_geo, Mapping):
        direct_path = raw_geo.get("orthographic_png_path")
        if isinstance(direct_path, str) and direct_path.strip():
            geo_png_path = direct_path.strip()
        else:
            partial = raw_geo.get("partial_metrics")
            if isinstance(partial, Mapping):
                partial_path = partial.get("orthographic_png_path")
                if isinstance(partial_path, str) and partial_path.strip():
                    geo_png_path = partial_path.strip()

    artifact_name: str | None = None
    raw_png_path: str | None = geo_png_path

    if isinstance(raw_artifact, str) and raw_artifact.strip():
        cleaned = raw_artifact.strip()
        if "\x00" not in cleaned:
            artifact_name = Path(cleaned).name
            if not raw_png_path:
                raw_png_path = cleaned
    elif isinstance(raw_artifact, Mapping):
        name_val = (
            raw_artifact.get("artifact_name")
            or raw_artifact.get("filename")
            or raw_artifact.get("name")
        )
        path_val = (
            raw_artifact.get("orthographic_png_path")
            or raw_artifact.get("png_path")
            or raw_artifact.get("path")
        )
        if isinstance(path_val, str) and path_val.strip() and "\x00" not in path_val:
            raw_png_path = path_val.strip()
        if isinstance(name_val, str) and name_val.strip() and "\x00" not in name_val:
            artifact_name = Path(name_val.strip()).name
        elif raw_png_path:
            artifact_name = Path(raw_png_path).name

    if not artifact_name and raw_png_path and "\x00" not in raw_png_path:
        artifact_name = Path(raw_png_path).name

    if artifact_name in ("", ".", ".."):
        return None, None
    return artifact_name, raw_png_path


def _resolve_governed_png_path(raw_path: str | None, artifact_name: str) -> Path | None:
    """Resolve an orthographic PNG strictly within `resolved_outputs_dir` or `resolved_assets_dir`."""
    settings = get_settings()
    outputs_dir = settings.resolved_outputs_dir.resolve()
    assets_dir = settings.resolved_assets_dir.resolve()

    candidates: list[Path] = []
    if isinstance(raw_path, str) and raw_path.strip() and "\x00" not in raw_path:
        raw_obj = Path(raw_path.strip())
        if ".." not in raw_obj.parts:
            if raw_obj.is_absolute():
                candidates.append(raw_obj.resolve())
            elif raw_obj.parts:
                if raw_obj.parts[0] == "outputs" and len(raw_obj.parts) >= 2:
                    candidates.append((outputs_dir / Path(*raw_obj.parts[1:])).resolve())
                elif raw_obj.parts[0] == "assets" and len(raw_obj.parts) >= 2:
                    candidates.append((assets_dir / Path(*raw_obj.parts[1:])).resolve())
                elif len(raw_obj.parts) == 1:
                    candidates.append((outputs_dir / raw_obj).resolve())
                    candidates.append((assets_dir / raw_obj).resolve())

    if (
        artifact_name
        and "\x00" not in artifact_name
        and "/" not in artifact_name
        and "\\" not in artifact_name
        and artifact_name not in (".", "..")
    ):
        candidates.append((outputs_dir / artifact_name).resolve())
        candidates.append((assets_dir / artifact_name).resolve())

    seen: set[Path] = set()
    for resolved in candidates:
        if resolved in seen:
            continue
        seen.add(resolved)
        if not (resolved.is_relative_to(outputs_dir) or resolved.is_relative_to(assets_dir)):
            continue
        if resolved.suffix.lower() != ".png":
            continue
        if resolved.is_file():
            return resolved
    return None


async def attach_orthographic_views_callback(
    *,
    callback_context: CallbackContext,
    llm_request: LlmRequest,
) -> LlmResponse | None:
    """Inject the latest 4-view orthographic CAD PNG bytes into `llm_request.contents` once per sheet."""
    state = getattr(callback_context, "state", None)
    if state is None or not callable(getattr(state, "get", None)):
        return None

    artifact_name, raw_png_path = _extract_ortho_artifact_ref(state)
    if not artifact_name:
        return None

    if state.get(_TEMP_LAST_ATTACHED_ORTHO_KEY) == artifact_name:
        return None

    png_bytes: bytes | None = None
    load_source = ""

    load_artifact_fn = getattr(callback_context, "load_artifact", None)
    if callable(load_artifact_fn):
        try:
            maybe_part = load_artifact_fn(artifact_name)
            part = await maybe_part if inspect.isawaitable(maybe_part) else maybe_part
            inline_data = getattr(part, "inline_data", None) if part is not None else None
            data = getattr(inline_data, "data", None) if inline_data is not None else None
            if isinstance(data, (bytes, bytearray)) and len(data) > 0:
                png_bytes = bytes(data)
                load_source = "artifact_service"
        except Exception as exc:
            log_structured_event(
                event_type="multimodal_orthographic_artifact_fallback",
                message=(
                    f"Falling back to governed PNG disk read for '{artifact_name}' "
                    f"after artifact_service miss: {exc}"
                ),
                agent_name="geometry_vision_inspector",
                level=logging.DEBUG,
                payload={"artifact_name": artifact_name},
            )

    if png_bytes is None:
        governed_png = _resolve_governed_png_path(raw_png_path, artifact_name)
        if governed_png is None:
            return None
        try:
            disk_bytes = await asyncio.to_thread(governed_png.read_bytes)
        except OSError as exc:
            log_structured_event(
                event_type="multimodal_orthographic_read_error",
                message=f"Unable to read governed orthographic PNG '{artifact_name}': {exc}",
                agent_name="geometry_vision_inspector",
                level=logging.WARNING,
                payload={"artifact_name": artifact_name},
            )
            return None
        if not disk_bytes:
            return None
        png_bytes = disk_bytes
        load_source = "governed_filesystem"

    if llm_request.contents is None:
        llm_request.contents = []
    llm_request.contents.append(
        types.Content(
            role="user",
            parts=[
                types.Part.from_text(
                    text=f"[4-View Orthographic CAD Inspection Sheet: {artifact_name}]"
                ),
                types.Part.from_bytes(data=png_bytes, mime_type="image/png"),
            ],
        )
    )

    try:
        state[_TEMP_LAST_ATTACHED_ORTHO_KEY] = artifact_name  # type: ignore[index]
    except Exception:
        pass

    log_structured_event(
        event_type="multimodal_orthographic_view_attached",
        message=(
            f"Attached 4-view orthographic PNG '{artifact_name}' "
            f"({len(png_bytes)} bytes) via {load_source}."
        ),
        agent_name="geometry_vision_inspector",
        payload={
            "artifact_name": artifact_name,
            "byte_size": len(png_bytes),
            "mime_type": "image/png",
            "source": load_source,
        },
    )
    return None


def _resolve_geometry_tools() -> list[Any]:
    inspect_tool = _alias_adk_tool(
        getattr(meshguard_tools, "inspect_stl_geometry_adk", inspect_stl_geometry),
        "inspect_stl_geometry",
    )
    repair_tool = _alias_adk_tool(
        getattr(meshguard_tools, "repair_and_scale_stl_adk", repair_and_scale_stl),
        "repair_and_scale_stl",
    )
    tools: list[Any] = [inspect_tool, repair_tool]

    reinforce_candidate = getattr(
        meshguard_tools,
        "reinforce_stl_flange_adk",
        getattr(meshguard_tools, "reinforce_stl_flange", None),
    )
    if reinforce_candidate is not None and (
        callable(reinforce_candidate) or isinstance(reinforce_candidate, BaseTool)
    ):
        tools.append(_alias_adk_tool(reinforce_candidate, "reinforce_stl_flange"))

    tools.extend(
        [
            recall_part_dfm_history,
            LoadArtifactsTool(),
            build_meshguard_skill_toolset(
                ["inspecting-stl-topology", "healing-non-manifold-meshes"]
            ),
        ]
    )
    return tools


def build_geometry_vision_inspector() -> LlmAgent:
    """Construct the multimodal `geometry_vision_inspector` specialist `LlmAgent`."""
    return LlmAgent(
        name="geometry_vision_inspector",
        model=get_vision_model(),
        planner=get_vision_planner(),
        description=(
            "Specialist CAD metrology and multimodal 4-view orthographic vision inspector that "
            "audits STL watertightness, detects 25.4x inch-to-millimeter unit anomalies, "
            "deterministically heals/scales/reinforces defective meshes into 1:1 mm coordinates, "
            "and inspects rendered 4-view PNG projections."
        ),
        instruction=GEOMETRY_INSPECTOR_CONSTITUTION,
        tools=_resolve_geometry_tools(),
        before_model_callback=attach_orthographic_views_callback,
        output_key=GEOMETRY_INSPECTOR_SUMMARY,
    )


def __getattr__(name: str) -> Any:
    global _cached_geometry_vision_inspector
    if name == "geometry_vision_inspector":
        if _cached_geometry_vision_inspector is None:
            _cached_geometry_vision_inspector = build_geometry_vision_inspector()
        return _cached_geometry_vision_inspector
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))


__all__ = [
    "attach_orthographic_views_callback",
    "build_geometry_vision_inspector",
    "geometry_vision_inspector",
]
