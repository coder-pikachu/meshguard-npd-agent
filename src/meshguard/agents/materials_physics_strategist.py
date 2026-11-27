"""Materials & Thermo-Mechanical Physics Strategist Sub-Agent.

Multi-Agent Specialization, Proactive Memory & Deep Reasoning Tier:
- Dedicated specialist `LlmAgent` routed to `get_reasoning_model()` (`gemini-4-neon`, `ThinkingLevel.MEDIUM`).
- Equipped with deterministic cantilever bending stress, thermal yield derating, mass budget, and
  DFM wall-thickness qualification (`evaluate_material_and_safety_factor`), active cross-session
  part history recall (`recall_part_dfm_history`), and proactive ADK `PreloadMemoryTool()`.
"""

from __future__ import annotations

import functools
import inspect
from typing import Any

from google.adk.agents import LlmAgent
from google.adk.tools.base_tool import BaseTool
from google.adk.tools.preload_memory_tool import PreloadMemoryTool

from meshguard import tools as meshguard_tools
from meshguard.config.model_router import get_reasoning_model, get_reasoning_planner
from meshguard.memory.knowledge_fabric import recall_part_dfm_history
from meshguard.prompts.constitution import MATERIALS_STRATEGIST_CONSTITUTION
from meshguard.schemas.state_keys import MATERIALS_STRATEGIST_SUMMARY
from meshguard.skills_loader import build_meshguard_skill_toolset
from meshguard.tools.evaluate_material_safety import evaluate_material_and_safety_factor

_cached_materials_physics_strategist: LlmAgent | None = None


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


def _resolve_physics_tools() -> list[Any]:
    evaluate_tool = _alias_adk_tool(
        getattr(
            meshguard_tools,
            "evaluate_material_and_safety_factor_adk",
            evaluate_material_and_safety_factor,
        ),
        "evaluate_material_and_safety_factor",
    )
    return [
        evaluate_tool,
        recall_part_dfm_history,
        PreloadMemoryTool(),
        build_meshguard_skill_toolset(
            ["qualifying-automotive-polymers", "qualifying-automotive-metals"]
        ),
    ]


def build_materials_physics_strategist() -> LlmAgent:
    """Construct the deep-reasoning `materials_physics_strategist` specialist `LlmAgent`."""
    return LlmAgent(
        name="materials_physics_strategist",
        model=get_reasoning_model(),
        planner=get_reasoning_planner(),
        description=(
            "Principal automotive structural mechanics and DFM material qualification strategist "
            "that evaluates cantilever bending stress, thermal derating, mass budget, and yield "
            "safety factors across wrought/cast alloys and glass-filled polymers."
        ),
        instruction=MATERIALS_STRATEGIST_CONSTITUTION,
        tools=_resolve_physics_tools(),
        output_key=MATERIALS_STRATEGIST_SUMMARY,
    )


def __getattr__(name: str) -> Any:
    global _cached_materials_physics_strategist
    if name == "materials_physics_strategist":
        if _cached_materials_physics_strategist is None:
            _cached_materials_physics_strategist = build_materials_physics_strategist()
        return _cached_materials_physics_strategist
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))


__all__ = [
    "build_materials_physics_strategist",
    "materials_physics_strategist",
]
