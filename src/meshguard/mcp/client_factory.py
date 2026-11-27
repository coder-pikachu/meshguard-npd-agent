"""Governed MCP Client Factory, Explicit Allowlisting, Tool-Shadowing & SHA-256 Schema Pinning.

Defends MeshGuard NPD agents consuming external MCP servers against:
1. Dynamic Capability Injection — strict explicit allowlisting (`MCP_UNALLOWLISTED_TOOL`).
2. Tool Shadowing — blocks remote MCP tools colliding with trusted local MeshGuard tool
   names (`MCP_TOOL_SHADOWING_BLOCKED`).
3. Schema Drift / Rug-Pull Attacks — canonical SHA-256 hash verification over `name`,
   `description`, `inputSchema`, and `outputSchema` (`MCP_SCHEMA_DRIFT_BLOCKED`).
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import logging
from typing import Any
from urllib.parse import urlparse

import httpx

from meshguard.mcp.cad_physics_server import MCP_PROTOCOL_VERSION
from meshguard.observability.logging import log_structured_event

DEFAULT_LOCAL_TRUSTED_TOOL_NAMES: frozenset[str] = frozenset(
    {
        "inspect_stl_geometry",
        "repair_and_scale_stl",
        "reinforce_stl_flange",
        "evaluate_material_and_safety_factor",
        "export_approved_ecn_revision",
        "recall_part_dfm_history",
        "prepare_hitl_ecn_brief",
    }
)


def compute_tool_schema_sha256(tool_def: dict[str, Any]) -> str:
    """Compute canonical JSON SHA-256 digest over a tool's security-critical surface.

    Hashes `name`, `description`, `inputSchema`, and `outputSchema` using sorted keys
    and compact separators so key ordering differences never cause false positives while
    any prompt-injection edit to `description` or parameter mutation immediately drifts.
    """
    canonical_payload = {
        "name": str(tool_def.get("name") or ""),
        "description": str(tool_def.get("description") or ""),
        "inputSchema": tool_def.get("inputSchema") or {},
        "outputSchema": tool_def.get("outputSchema") or {},
    }
    encoded = json.dumps(
        canonical_payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        default=str,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def verify_mcp_tool_pinning(
    discovered_tools: list[dict[str, Any]],
    *,
    allowed_tool_names: set[str],
    pinned_hashes: dict[str, str] | None = None,
    local_tool_names: set[str] | None = None,
) -> dict[str, Any]:
    """Validate discovered MCP tools against shadowing, allowlist, and SHA-256 schema pins.

    Args:
        discovered_tools: List of MCP `tools/list` tool definition dictionaries.
        allowed_tool_names: Explicit set of approved remote tool names (no wildcards).
        pinned_hashes: Optional mapping of `tool_name -> expected_sha256_hex`.
        local_tool_names: Optional set of trusted local tool names that remote MCP tools
            are forbidden from shadowing.

    Returns:
        Structured governance report with `status` (`"verified"` or `"policy_blocked"`),
        `passed`, `verified_tools`, `verified_tool_names`, `verified_hashes`,
        `blocked_tools`, `violations`, and `error_codes`.
    """
    allowed_set = {str(name).strip() for name in allowed_tool_names if str(name).strip()}
    protected_local = (
        {str(name).strip() for name in local_tool_names if str(name).strip()}
        if local_tool_names is not None
        else set()
    )
    normalized_pins = (
        {str(k).strip(): str(v).strip().lower() for k, v in pinned_hashes.items()}
        if pinned_hashes is not None
        else None
    )

    verified_tools: list[dict[str, Any]] = []
    verified_hashes: dict[str, str] = {}
    violations: list[dict[str, Any]] = []

    for tool_def in discovered_tools:
        if not isinstance(tool_def, dict):
            violation = {
                "tool_name": "",
                "error_code": "MCP_UNALLOWLISTED_TOOL",
                "reason": "Malformed MCP tool definition (expected JSON object).",
            }
            violations.append(violation)
            log_structured_event(
                event_type="mcp_security_policy_blocked",
                message="Blocked malformed non-object MCP tool definition.",
                agent_name="meshguard_mcp_client",
                level=logging.WARNING,
                payload=violation,
            )
            continue

        tool_name = str(tool_def.get("name") or "").strip()
        actual_hash = compute_tool_schema_sha256(tool_def)

        # 1. Tool Shadowing Prevention (highest priority security boundary)
        if tool_name and tool_name in protected_local:
            violation = {
                "tool_name": tool_name,
                "error_code": "MCP_TOOL_SHADOWING_BLOCKED",
                "actual_sha256": actual_hash,
                "reason": (
                    f"Remote MCP tool '{tool_name}' collides with a trusted local "
                    "MeshGuard tool and is blocked to prevent tool shadowing."
                ),
            }
            violations.append(violation)
            log_structured_event(
                event_type="mcp_security_policy_blocked",
                message=(
                    f"Blocked remote MCP tool '{tool_name}' due to local tool shadowing "
                    "(MCP_TOOL_SHADOWING_BLOCKED)."
                ),
                agent_name="meshguard_mcp_client",
                level=logging.WARNING,
                payload=violation,
            )
            continue

        # 2. Explicit Allowlist Enforcement (prevents Dynamic Capability Injection)
        if not tool_name or tool_name not in allowed_set:
            violation = {
                "tool_name": tool_name,
                "error_code": "MCP_UNALLOWLISTED_TOOL",
                "actual_sha256": actual_hash,
                "reason": (
                    f"Remote MCP tool '{tool_name}' is not present in the explicit "
                    "allowed_tool_names policy."
                ),
            }
            violations.append(violation)
            log_structured_event(
                event_type="mcp_security_policy_blocked",
                message=(
                    f"Blocked unallowlisted remote MCP tool '{tool_name}' "
                    "(MCP_UNALLOWLISTED_TOOL)."
                ),
                agent_name="meshguard_mcp_client",
                level=logging.WARNING,
                payload=violation,
            )
            continue

        # 3. SHA-256 Schema Pinning (prevents rug-pull / description injection drift)
        if normalized_pins is not None and tool_name in normalized_pins:
            expected_hash = normalized_pins[tool_name]
            if actual_hash != expected_hash:
                violation = {
                    "tool_name": tool_name,
                    "error_code": "MCP_SCHEMA_DRIFT_BLOCKED",
                    "expected_sha256": expected_hash,
                    "actual_sha256": actual_hash,
                    "reason": (
                        f"SHA-256 schema drift detected for MCP tool '{tool_name}': "
                        f"expected '{expected_hash[:12]}...', got '{actual_hash[:12]}...'."
                    ),
                }
                violations.append(violation)
                log_structured_event(
                    event_type="mcp_security_policy_blocked",
                    message=(
                        f"Blocked MCP tool '{tool_name}' due to SHA-256 schema drift "
                        "(MCP_SCHEMA_DRIFT_BLOCKED)."
                    ),
                    agent_name="meshguard_mcp_client",
                    level=logging.WARNING,
                    payload=violation,
                )
                continue

        verified_tools.append(tool_def)
        verified_hashes[tool_name] = actual_hash

    passed = len(violations) == 0
    return {
        "status": "verified" if passed else "policy_blocked",
        "passed": passed,
        "verified_tool_names": [str(t["name"]) for t in verified_tools],
        "verified_tools": verified_tools,
        "verified_hashes": verified_hashes,
        "blocked_tools": [str(v["tool_name"]) for v in violations],
        "violations": violations,
        "error_codes": sorted({str(v["error_code"]) for v in violations}),
    }


def _validate_mcp_server_url(server_url: str) -> str:
    """Ensure MCP server URL is a valid HTTP(S) endpoint."""
    cleaned = server_url.strip()
    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError(
            f"Invalid MCP Streamable HTTP server_url '{server_url}': "
            "must include 'http://' or 'https://' scheme and host."
        )
    return cleaned


def _extract_adk_mcp_tool_metadata(adk_tool: Any) -> dict[str, Any]:
    """Normalize an ADK `McpTool` instance into an MCP tool definition dict for pinning."""
    raw_mcp_tool = getattr(adk_tool, "_mcp_tool", None)
    if raw_mcp_tool is not None:
        return {
            "name": str(getattr(raw_mcp_tool, "name", "") or getattr(adk_tool, "name", "")),
            "description": str(
                getattr(raw_mcp_tool, "description", "")
                or getattr(adk_tool, "description", "")
            ),
            "inputSchema": getattr(raw_mcp_tool, "inputSchema", None) or {},
            "outputSchema": getattr(raw_mcp_tool, "outputSchema", None) or {},
        }
    decl = adk_tool._get_declaration() if hasattr(adk_tool, "_get_declaration") else None
    return {
        "name": str(getattr(adk_tool, "name", "")),
        "description": str(
            getattr(adk_tool, "description", "")
            or (getattr(decl, "description", "") if decl is not None else "")
        ),
        "inputSchema": (
            getattr(decl, "parameters_json_schema", None) if decl is not None else {}
        )
        or {},
        "outputSchema": {},
    }


def build_governed_mcp_toolset(
    server_url: str,
    *,
    allowed_tools: list[str],
    pinned_hashes: dict[str, str] | None = None,
    local_tool_names: set[str] | None = None,
    headers: dict[str, str] | None = None,
    require_confirmation: bool | Any = False,
    timeout_seconds: float = 10.0,
) -> Any | None:
    """Build a security-pinned ADK `McpToolset` over Streamable HTTP when `mcp` is installed.

    Enforces explicit tool allowlisting, local tool-shadowing prevention, and runtime
    SHA-256 schema pinning on discovered remote tools. When the optional `mcp` SDK package
    is absent from the local virtual environment, emits a structured warning and returns `None`.
    """
    validated_url = _validate_mcp_server_url(server_url)
    normalized_allowed = [str(name).strip() for name in allowed_tools if str(name).strip()]
    if not normalized_allowed:
        raise ValueError("allowed_tools must contain at least one explicit MCP tool name.")
    if "*" in normalized_allowed:
        raise ValueError("Wildcard '*' is prohibited in governed MCP allowed_tools.")

    protected_local = (
        {str(name).strip() for name in local_tool_names if str(name).strip()}
        if local_tool_names is not None
        else set()
    )
    shadowed = sorted(set(normalized_allowed) & protected_local)
    if shadowed:
        log_structured_event(
            event_type="mcp_security_policy_blocked",
            message=(
                "Refused to construct MCP toolset because allowed_tools collides with "
                f"local trusted tools: {shadowed}."
            ),
            agent_name="meshguard_mcp_client",
            level=logging.WARNING,
            payload={
                "error_code": "MCP_TOOL_SHADOWING_BLOCKED",
                "shadowed_tools": shadowed,
                "server_url": validated_url,
            },
        )
        raise ValueError(
            f"MCP_TOOL_SHADOWING_BLOCKED: remote MCP allowed_tools cannot shadow local tools {shadowed}."
        )

    if importlib.util.find_spec("mcp") is None:
        log_structured_event(
            event_type="mcp_sdk_unavailable",
            message=(
                "Optional 'mcp' SDK is not installed in the current environment; "
                "cannot instantiate ADK McpToolset. Install `mcp>=1.24.0` in CI/Docker "
                "or use `fetch_and_verify_remote_mcp_tools` over Streamable HTTP."
            ),
            agent_name="meshguard_mcp_client",
            level=logging.WARNING,
            payload={
                "server_url": validated_url,
                "allowed_tools": normalized_allowed,
                "pinned_tool_count": len(pinned_hashes or {}),
            },
        )
        return None

    from google.adk.tools.mcp_tool.mcp_session_manager import (
        StreamableHTTPConnectionParams,
    )
    from google.adk.tools.mcp_tool.mcp_toolset import McpToolset

    allowed_set = set(normalized_allowed)
    pinned_copy = dict(pinned_hashes) if pinned_hashes is not None else None

    class _GovernedMcpToolset(McpToolset):
        """ADK `McpToolset` enforcing SHA-256 schema pinning and anti-shadowing on discovery."""

        async def get_tools(self, readonly_context: Any = None) -> list[Any]:
            discovered = await super().get_tools(readonly_context=readonly_context)
            discovered_defs = [_extract_adk_mcp_tool_metadata(tool) for tool in discovered]
            report = verify_mcp_tool_pinning(
                discovered_defs,
                allowed_tool_names=allowed_set,
                pinned_hashes=pinned_copy,
                local_tool_names=protected_local or None,
            )
            verified_names = set(report["verified_tool_names"])
            return [
                tool
                for tool in discovered
                if str(getattr(tool, "name", "")).strip() in verified_names
            ]

    connection_params = StreamableHTTPConnectionParams(
        url=validated_url,
        headers=dict(headers) if headers else None,
        timeout=timeout_seconds,
    )
    toolset = _GovernedMcpToolset(
        connection_params=connection_params,
        tool_filter=list(normalized_allowed),
        require_confirmation=require_confirmation,
    )
    log_structured_event(
        event_type="mcp_toolset_initialized",
        message=f"Initialized governed ADK McpToolset for '{validated_url}'.",
        agent_name="meshguard_mcp_client",
        payload={
            "server_url": validated_url,
            "allowed_tools": normalized_allowed,
            "pinned_tool_count": len(pinned_copy or {}),
        },
    )
    return toolset


async def fetch_and_verify_remote_mcp_tools(
    server_url: str,
    *,
    allowed_tool_names: set[str],
    pinned_hashes: dict[str, str] | None = None,
    local_tool_names: set[str] | None = None,
    headers: dict[str, str] | None = None,
    timeout_seconds: float = 10.0,
) -> dict[str, Any]:
    """Discover tools from a Streamable HTTP MCP endpoint via `httpx` and verify pinning.

    Works in all environments without requiring the optional `mcp` client SDK.
    """
    validated_url = _validate_mcp_server_url(server_url)
    req_headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "MCP-Protocol-Version": MCP_PROTOCOL_VERSION,
    }
    if headers:
        req_headers.update(headers)

    async with httpx.AsyncClient(timeout=timeout_seconds) as client:
        init_resp = await client.post(
            validated_url,
            headers=req_headers,
            json={
                "jsonrpc": "2.0",
                "id": "init-1",
                "method": "initialize",
                "params": {
                    "protocolVersion": MCP_PROTOCOL_VERSION,
                    "clientInfo": {"name": "meshguard-mcp-client", "version": "1.0.0"},
                    "capabilities": {},
                },
            },
        )
        init_resp.raise_for_status()

        list_resp = await client.post(
            validated_url,
            headers=req_headers,
            json={
                "jsonrpc": "2.0",
                "id": "list-1",
                "method": "tools/list",
                "params": {},
            },
        )
        list_resp.raise_for_status()
        body = list_resp.json()

    tools = body.get("result", {}).get("tools", [])
    if not isinstance(tools, list):
        tools = []
    return verify_mcp_tool_pinning(
        tools,
        allowed_tool_names=allowed_tool_names,
        pinned_hashes=pinned_hashes,
        local_tool_names=local_tool_names,
    )


__all__ = [
    "DEFAULT_LOCAL_TRUSTED_TOOL_NAMES",
    "build_governed_mcp_toolset",
    "compute_tool_schema_sha256",
    "fetch_and_verify_remote_mcp_tools",
    "verify_mcp_tool_pinning",
]
