"""MeshGuard NPD — Enterprise Automotive 3D CAD Pre-Flight & Physics Triage Agent."""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from meshguard import agent
    from meshguard.agent import (
        app,
        create_meshguard_app,
        create_meshguard_runner,
        root_agent,
    )

__version__ = "1.0.0"

__all__ = [
    "__version__",
    "agent",
    "app",
    "create_meshguard_app",
    "create_meshguard_runner",
    "root_agent",
]


def __getattr__(name: str) -> Any:
    if name == "agent":
        return importlib.import_module("meshguard.agent")
    if name in ("app", "create_meshguard_app", "create_meshguard_runner", "root_agent"):
        _agent_mod = importlib.import_module("meshguard.agent")
        return getattr(_agent_mod, name)
    raise AttributeError(f"module 'meshguard' has no attribute {name!r}")
