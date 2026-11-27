"""MeshGuard NPD multi-agent hierarchy exports (lazy PEP 562 singletons)."""

from __future__ import annotations

import importlib
from typing import Any

from meshguard.agents.coordinator import build_meshguard_coordinator
from meshguard.agents.geometry_vision_inspector import (
    attach_orthographic_views_callback,
    build_geometry_vision_inspector,
)
from meshguard.agents.governed_revision_publisher import (
    build_ecn_export_hitl_tool,
    build_governed_revision_publisher,
    build_hitl_approval_summary,
    prepare_hitl_ecn_brief,
)
from meshguard.agents.materials_physics_strategist import (
    build_materials_physics_strategist,
)

# Remove submodule attributes shadowed by lazy agent exports so PEP 562 __getattr__
# resolves `from meshguard.agents import <agent_name>` to the LlmAgent singleton without
# eagerly instantiating models during package import (submodules remain in sys.modules).
for _shadowed in (
    "geometry_vision_inspector",
    "governed_revision_publisher",
    "materials_physics_strategist",
):
    globals().pop(_shadowed, None)
del _shadowed

_LAZY_EXPORTS: dict[str, tuple[str, str]] = {
    "ecn_export_hitl_tool": (
        "meshguard.agents.governed_revision_publisher",
        "ecn_export_hitl_tool",
    ),
    "geometry_vision_inspector": (
        "meshguard.agents.geometry_vision_inspector",
        "geometry_vision_inspector",
    ),
    "governed_revision_publisher": (
        "meshguard.agents.governed_revision_publisher",
        "governed_revision_publisher",
    ),
    "materials_physics_strategist": (
        "meshguard.agents.materials_physics_strategist",
        "materials_physics_strategist",
    ),
    "meshguard_coordinator": (
        "meshguard.agents.coordinator",
        "meshguard_coordinator",
    ),
}


def __getattr__(name: str) -> Any:
    target = _LAZY_EXPORTS.get(name)
    if target is not None:
        module_name, attr_name = target
        module = importlib.import_module(module_name)
        return getattr(module, attr_name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))


__all__ = [
    "attach_orthographic_views_callback",
    "build_ecn_export_hitl_tool",
    "build_geometry_vision_inspector",
    "build_governed_revision_publisher",
    "build_hitl_approval_summary",
    "build_materials_physics_strategist",
    "build_meshguard_coordinator",
    "ecn_export_hitl_tool",
    "geometry_vision_inspector",
    "governed_revision_publisher",
    "materials_physics_strategist",
    "meshguard_coordinator",
    "prepare_hitl_ecn_brief",
]
