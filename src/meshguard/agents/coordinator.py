"""Root MeshGuard NPD Coordinator Multi-Agent Hierarchy.

Multi-Agent Orchestration, Proactive Memory & Async Consolidation:
- Orchestrates three specialized domain sub-agents (`geometry_vision_inspector`,
  `materials_physics_strategist`, `governed_revision_publisher`).
- Routed via `get_coordinator_model()` / `get_coordinator_planner()` (falling back safely to
  `get_vision_model()` / `get_vision_planner()` when unavailable).
- Equips `meshguard_coordinator` with ADK `PreloadMemoryTool()` for proactive cross-session
  DFM memory injection alongside active `recall_part_dfm_history`.
- Wires `after_agent_callback=after_agent_consolidation_callback` to dispatch non-blocking
  background DFM lesson extraction and relational knowledge fabric persistence.
"""

from __future__ import annotations

from typing import Any

from google.adk.agents import LlmAgent
from google.adk.tools.preload_memory_tool import PreloadMemoryTool

from meshguard.agents.geometry_vision_inspector import (
    build_geometry_vision_inspector,
)
from meshguard.agents.governed_revision_publisher import (
    build_governed_revision_publisher,
)
from meshguard.agents.materials_physics_strategist import (
    build_materials_physics_strategist,
)
from meshguard.config import model_router
from meshguard.memory.async_consolidation import after_agent_consolidation_callback
from meshguard.memory.knowledge_fabric import recall_part_dfm_history
from meshguard.prompts.constitution import COORDINATOR_CONSTITUTION
from meshguard.skills_loader import build_meshguard_skill_toolset

_cached_meshguard_coordinator: LlmAgent | None = None


def build_meshguard_coordinator() -> LlmAgent:
    """Construct the top-level `meshguard_coordinator` ADK `LlmAgent` hierarchy."""
    coordinator_model_fn = getattr(
        model_router,
        "get_coordinator_model",
        model_router.get_vision_model,
    )
    coordinator_planner_fn = getattr(
        model_router,
        "get_coordinator_planner",
        model_router.get_vision_planner,
    )
    return LlmAgent(
        name="meshguard_coordinator",
        model=coordinator_model_fn(),
        planner=coordinator_planner_fn(),
        description=(
            "Principal Automotive NPD 3D CAD Pre-Flight, Multimodal DFM Gatekeeper, and "
            "Physics-Grounded Material Triage Coordinator."
        ),
        instruction=COORDINATOR_CONSTITUTION,
        tools=[
            PreloadMemoryTool(),
            recall_part_dfm_history,
            build_meshguard_skill_toolset(),
        ],
        sub_agents=[
            build_geometry_vision_inspector(),
            build_materials_physics_strategist(),
            build_governed_revision_publisher(),
        ],
        after_agent_callback=after_agent_consolidation_callback,
    )


def __getattr__(name: str) -> Any:
    global _cached_meshguard_coordinator
    if name == "meshguard_coordinator":
        if _cached_meshguard_coordinator is None:
            _cached_meshguard_coordinator = build_meshguard_coordinator()
        return _cached_meshguard_coordinator
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))


__all__ = [
    "build_meshguard_coordinator",
    "meshguard_coordinator",
]
