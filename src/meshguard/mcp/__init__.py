"""MeshGuard NPD Open Protocol MCP Package (Governed Server & Pinned Client Factory)."""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from meshguard.mcp.cad_physics_server import (
        MCP_PROTOCOL_VERSION,
        MCP_SERVER_NAME,
        MCP_SERVER_VERSION,
        CadPhysicsMcpServer,
        RecallPartHistoryOutput,
        create_official_mcp_server,
        get_cad_physics_mcp_server,
    )
    from meshguard.mcp.client_factory import (
        DEFAULT_LOCAL_TRUSTED_TOOL_NAMES,
        build_governed_mcp_toolset,
        compute_tool_schema_sha256,
        fetch_and_verify_remote_mcp_tools,
        verify_mcp_tool_pinning,
    )

_LAZY_EXPORTS: dict[str, str] = {
    "MCP_PROTOCOL_VERSION": "meshguard.mcp.cad_physics_server",
    "MCP_SERVER_NAME": "meshguard.mcp.cad_physics_server",
    "MCP_SERVER_VERSION": "meshguard.mcp.cad_physics_server",
    "CadPhysicsMcpServer": "meshguard.mcp.cad_physics_server",
    "RecallPartHistoryOutput": "meshguard.mcp.cad_physics_server",
    "create_official_mcp_server": "meshguard.mcp.cad_physics_server",
    "get_cad_physics_mcp_server": "meshguard.mcp.cad_physics_server",
    "DEFAULT_LOCAL_TRUSTED_TOOL_NAMES": "meshguard.mcp.client_factory",
    "build_governed_mcp_toolset": "meshguard.mcp.client_factory",
    "compute_tool_schema_sha256": "meshguard.mcp.client_factory",
    "fetch_and_verify_remote_mcp_tools": "meshguard.mcp.client_factory",
    "verify_mcp_tool_pinning": "meshguard.mcp.client_factory",
}


def __getattr__(name: str) -> Any:
    module_name = _LAZY_EXPORTS.get(name)
    if module_name is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module = importlib.import_module(module_name)
    value = getattr(module, name)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))


__all__ = [
    "DEFAULT_LOCAL_TRUSTED_TOOL_NAMES",
    "MCP_PROTOCOL_VERSION",
    "MCP_SERVER_NAME",
    "MCP_SERVER_VERSION",
    "CadPhysicsMcpServer",
    "RecallPartHistoryOutput",
    "build_governed_mcp_toolset",
    "compute_tool_schema_sha256",
    "create_official_mcp_server",
    "fetch_and_verify_remote_mcp_tools",
    "get_cad_physics_mcp_server",
    "verify_mcp_tool_pinning",
]
