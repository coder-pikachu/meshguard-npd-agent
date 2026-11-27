"""Governed MCP 2025-06-18 CAD Physics & Pre-Flight Server (Streamable HTTP + stdio).

Exposes MeshGuard NPD's six deterministic automotive engineering tools over Model Context
Protocol (MCP `2025-06-18`) JSON-RPC 2.0:
- `inspect_stl_geometry`
- `repair_and_scale_stl`
- `reinforce_stl_flange`
- `evaluate_material_and_safety_factor`
- `export_approved_ecn_revision` (HITL confirmation-gated)
- `recall_part_dfm_history`

Workspace Invariants:
- Zero `print()` statements anywhere in `src/meshguard/` (stdio framing uses `sys.stdout.write`).
- All runtime telemetry emits single-line structured JSON to `stderr` via `log_structured_event`,
  keeping `stdout` 100% pure for `stdio` JSON-RPC 2.0 frames.
- Every tool response is path-normalized and scrubbed via `PIIRedactor` prior to serialization.
"""

from __future__ import annotations

import asyncio
import copy
import importlib.util
import inspect
import json
import logging
import sys
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal, TextIO

from google.adk.tools import FunctionTool
from pydantic import BaseModel, ConfigDict, Field

from meshguard.memory.knowledge_fabric import recall_part_dfm_history
from meshguard.observability.logging import log_structured_event
from meshguard.schemas.domain import (
    EvaluateMaterialOutput,
    ExportApprovedEcnOutput,
    InspectStlOutput,
    ReinforceStlFlangeOutput,
    RepairAndScaleStlOutput,
)
from meshguard.schemas.errors import GuidedErrorResponse
from meshguard.security.pii_redactor import PIIRedactor, get_pii_redactor
from meshguard.tools.evaluate_material_safety import evaluate_material_and_safety_factor
from meshguard.tools.export_approved_ecn import export_approved_ecn_revision
from meshguard.tools.inspect_stl_geometry import (
    inspect_stl_geometry,
    sanitize_tool_result_for_llm,
)
from meshguard.tools.reinforce_stl_flange import reinforce_stl_flange
from meshguard.tools.repair_and_scale_stl import repair_and_scale_stl

MCP_PROTOCOL_VERSION: str = "2025-06-18"
MCP_SERVER_NAME: str = "meshguard-npd-mcp"
MCP_SERVER_VERSION: str = "1.0.0"

_JSONRPC_PARSE_ERROR = -32700
_JSONRPC_INVALID_REQUEST = -32600
_JSONRPC_METHOD_NOT_FOUND = -32601
_JSONRPC_INVALID_PARAMS = -32602
_JSONRPC_INTERNAL_ERROR = -32603

_ERROR_STATUSES: frozenset[str] = frozenset(
    {"recoverable_error", "policy_blocked", "error"}
)


class RecallPartHistoryOutput(BaseModel):
    """Strict output contract for MCP `outputSchema` of `recall_part_dfm_history`."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["history_retrieved"] = "history_retrieved"
    part_id: str
    material_filter: str | None = None
    query: str | None = None
    retrieval_mode: str
    exists: bool
    revision_count: int = Field(ge=0)
    revisions: list[dict[str, Any]] = Field(default_factory=list)
    matching_dfm_lessons: list[dict[str, Any]] = Field(default_factory=list)
    vertex_memory_matches: list[dict[str, Any]] = Field(default_factory=list)


@dataclass(frozen=True)
class _McpToolSpec:
    """Internal binding metadata for a governed MeshGuard MCP tool."""

    name: str
    func: Callable[..., dict[str, Any]]
    output_model: type[BaseModel]
    annotations: dict[str, bool]
    requires_human_confirmation: bool = False


_READ_ONLY_ANNOTATIONS: dict[str, bool] = {
    "readOnlyHint": True,
    "destructiveHint": False,
    "idempotentHint": True,
    "openWorldHint": False,
}

_MUTATING_NON_DESTRUCTIVE_ANNOTATIONS: dict[str, bool] = {
    "readOnlyHint": False,
    "destructiveHint": False,
    "idempotentHint": False,
    "openWorldHint": False,
}

_DESTRUCTIVE_HITL_ANNOTATIONS: dict[str, bool] = {
    "readOnlyHint": False,
    "destructiveHint": True,
    "idempotentHint": True,
    "openWorldHint": False,
    "requiresHumanConfirmation": True,
}

_GOVERNED_TOOL_SPECS: tuple[_McpToolSpec, ...] = (
    _McpToolSpec(
        name="inspect_stl_geometry",
        func=inspect_stl_geometry,
        output_model=InspectStlOutput,
        annotations=dict(_READ_ONLY_ANNOTATIONS),
    ),
    _McpToolSpec(
        name="repair_and_scale_stl",
        func=repair_and_scale_stl,
        output_model=RepairAndScaleStlOutput,
        annotations=dict(_MUTATING_NON_DESTRUCTIVE_ANNOTATIONS),
    ),
    _McpToolSpec(
        name="reinforce_stl_flange",
        func=reinforce_stl_flange,
        output_model=ReinforceStlFlangeOutput,
        annotations=dict(_MUTATING_NON_DESTRUCTIVE_ANNOTATIONS),
    ),
    _McpToolSpec(
        name="evaluate_material_and_safety_factor",
        func=evaluate_material_and_safety_factor,
        output_model=EvaluateMaterialOutput,
        annotations=dict(_READ_ONLY_ANNOTATIONS),
    ),
    _McpToolSpec(
        name="export_approved_ecn_revision",
        func=export_approved_ecn_revision,
        output_model=ExportApprovedEcnOutput,
        annotations=dict(_DESTRUCTIVE_HITL_ANNOTATIONS),
        requires_human_confirmation=True,
    ),
    _McpToolSpec(
        name="recall_part_dfm_history",
        func=recall_part_dfm_history,
        output_model=RecallPartHistoryOutput,
        annotations=dict(_READ_ONLY_ANNOTATIONS),
    ),
)


def _jsonrpc_error(
    req_id: Any,
    code: int,
    message: str,
    data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Construct a standards-compliant JSON-RPC 2.0 error envelope."""
    error_obj: dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        error_obj["data"] = data
    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": error_obj,
    }


def _extract_adk_tool_schema(func: Callable[..., Any]) -> tuple[str, dict[str, Any]]:
    """Extract canonical description and Pydantic `inputSchema` from ADK `FunctionTool`."""
    declaration = FunctionTool(func)._get_declaration()
    description = ""
    raw_schema: dict[str, Any] = {"type": "object", "properties": {}}
    if declaration is not None:
        description = (declaration.description or "").strip()
        if isinstance(declaration.parameters_json_schema, dict):
            raw_schema = copy.deepcopy(declaration.parameters_json_schema)
    if not description:
        description = (inspect.getdoc(func) or f"Governed MeshGuard tool '{func.__name__}'.").strip()
    raw_schema.setdefault("type", "object")
    raw_schema.setdefault("properties", {})
    raw_schema.setdefault("additionalProperties", False)
    return description, raw_schema


class CadPhysicsMcpServer:
    """MCP `2025-06-18` JSON-RPC 2.0 server for MeshGuard NPD CAD & physics tools.

    Supports both Streamable HTTP (`POST /mcp` via `handle_jsonrpc_request`) and
    line-delimited `stdio` transport (`run_stdio_loop`).
    """

    def __init__(self, *, redactor: PIIRedactor | None = None) -> None:
        self._redactor = redactor or get_pii_redactor()
        self._specs: dict[str, _McpToolSpec] = {spec.name: spec for spec in _GOVERNED_TOOL_SPECS}
        self._tool_definitions: list[dict[str, Any]] = self._compile_tool_definitions()

    def _compile_tool_definitions(self) -> list[dict[str, Any]]:
        """Compile deterministic `tools/list` metadata with strict input/output JSON schemas."""
        definitions: list[dict[str, Any]] = []
        for spec in _GOVERNED_TOOL_SPECS:
            description, input_schema = _extract_adk_tool_schema(spec.func)
            output_schema = spec.output_model.model_json_schema()
            definitions.append(
                {
                    "name": spec.name,
                    "description": description,
                    "inputSchema": input_schema,
                    "outputSchema": output_schema,
                    "annotations": dict(spec.annotations),
                }
            )
        return definitions

    def list_tools(self) -> list[dict[str, Any]]:
        """Return deep copies of all 6 governed MCP tool definitions."""
        return copy.deepcopy(self._tool_definitions)

    def get_tool_definitions_map(self) -> dict[str, dict[str, Any]]:
        """Return mapping from canonical tool name to MCP tool definition."""
        return {tool["name"]: tool for tool in self.list_tools()}

    def _format_tool_call_result(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Path-normalize, PII-scrub, and wrap a tool payload as MCP `tools/call` output."""
        normalized = sanitize_tool_result_for_llm(payload)
        scrubbed = self._redactor.redact_payload(normalized)
        if not isinstance(scrubbed, dict):
            scrubbed = {"status": "error", "raw_result": scrubbed}
        serialized = json.dumps(scrubbed, default=str)
        json_native: dict[str, Any] = json.loads(serialized)
        status_val = str(json_native.get("status") or "").strip().lower()
        is_error = status_val in _ERROR_STATUSES
        return {
            "content": [
                {
                    "type": "text",
                    "text": serialized,
                }
            ],
            "structuredContent": json_native,
            "isError": is_error,
        }

    async def call_tool(
        self,
        name: str,
        arguments: dict[str, Any],
        *,
        human_confirmed: bool = False,
    ) -> dict[str, Any]:
        """Execute a governed MeshGuard tool with HITL gating and PII redaction."""
        spec = self._specs[name]

        # Enforce mandatory HITL approval gate for irreversible ECN release
        if spec.requires_human_confirmation and not human_confirmed:
            blocked_payload = GuidedErrorResponse(
                status="policy_blocked",
                error_code="HITL_CONFIRMATION_REQUIRED",
                secondary_error_codes=[],
                diagnosis=(
                    "Irreversible automotive ECN release via `export_approved_ecn_revision` "
                    "requires explicit Human-in-the-Loop (HITL) engineer confirmation. "
                    "Resubmit with `X-MeshGuard-Human-Confirmed: true` header or "
                    "`human_confirmed=True` after human engineering sign-off."
                ),
                recommended_next_tool="escalate_to_human_engineer",
                suggested_parameters={
                    "tool_name": spec.name,
                    "required_header": "X-MeshGuard-Human-Confirmed: true",
                    "part_id": str(arguments.get("part_id") or ""),
                    "target_revision": str(arguments.get("target_revision") or "Rev_B"),
                },
                partial_metrics={"requires_human_confirmation": True},
            ).model_dump()
            log_structured_event(
                event_type="mcp_hitl_confirmation_blocked",
                message=(
                    f"Blocked unconfirmed MCP call to destructive tool '{spec.name}' "
                    "(HITL_CONFIRMATION_REQUIRED)."
                ),
                agent_name="meshguard_mcp_server",
                level=logging.WARNING,
                payload={
                    "tool_name": spec.name,
                    "error_code": "HITL_CONFIRMATION_REQUIRED",
                    "part_id": str(arguments.get("part_id") or ""),
                },
            )
            return self._format_tool_call_result(blocked_payload)

        # Reject internal ADK parameters (`tool_context`) or unexpected keys cleanly
        sig = inspect.signature(spec.func)
        allowed_param_names = {
            param_name
            for param_name in sig.parameters
            if param_name != "tool_context"
        }
        unexpected_keys = sorted(set(arguments.keys()) - allowed_param_names)
        missing_required = sorted(
            param_name
            for param_name, param in sig.parameters.items()
            if param_name != "tool_context"
            and param.default is inspect.Parameter.empty
            and param_name not in arguments
        )
        if unexpected_keys or missing_required:
            details: list[str] = []
            if missing_required:
                details.append(f"missing required parameter(s): {', '.join(missing_required)}")
            if unexpected_keys:
                details.append(f"unexpected parameter(s): {', '.join(unexpected_keys)}")
            arg_error = GuidedErrorResponse(
                status="recoverable_error",
                error_code="INVALID_TOOL_ARGUMENTS",
                secondary_error_codes=[],
                diagnosis=(
                    f"Invalid MCP call arguments for '{spec.name}': {'; '.join(details)}."
                ),
                recommended_next_tool=spec.name,
                suggested_parameters={
                    "expected_parameters": sorted(allowed_param_names),
                },
                partial_metrics={
                    "missing_required": missing_required,
                    "unexpected_keys": unexpected_keys,
                },
            ).model_dump()
            log_structured_event(
                event_type="mcp_tool_invalid_arguments",
                message=f"Rejected invalid MCP arguments for tool '{spec.name}'.",
                agent_name="meshguard_mcp_server",
                level=logging.WARNING,
                payload={
                    "tool_name": spec.name,
                    "missing_required": missing_required,
                    "unexpected_keys": unexpected_keys,
                },
            )
            return self._format_tool_call_result(arg_error)

        try:
            raw_result = await asyncio.to_thread(spec.func, **arguments)
        except Exception as exc:
            log_structured_event(
                event_type="mcp_tool_execution_error",
                message=f"Unhandled error executing MCP tool '{spec.name}': {exc}",
                agent_name="meshguard_mcp_server",
                level=logging.ERROR,
                payload={
                    "tool_name": spec.name,
                    "error_type": type(exc).__name__,
                },
            )
            error_payload: dict[str, Any] = {
                "status": "error",
                "error_code": "MCP_TOOL_EXECUTION_ERROR",
                "diagnosis": (
                    f"Deterministic execution of '{spec.name}' encountered an internal "
                    f"{type(exc).__name__} error. Verify inputs and retry or escalate."
                ),
                "recommended_next_tool": "escalate_to_human_engineer",
                "suggested_parameters": {},
            }
            return self._format_tool_call_result(error_payload)

        formatted = self._format_tool_call_result(raw_result)
        structured = formatted["structuredContent"]
        log_structured_event(
            event_type="mcp_tool_called",
            message=f"Executed MCP tool '{spec.name}' (isError={formatted['isError']}).",
            agent_name="meshguard_mcp_server",
            level=logging.WARNING if formatted["isError"] else logging.INFO,
            payload={
                "tool_name": spec.name,
                "status": structured.get("status"),
                "error_code": structured.get("error_code"),
                "is_error": formatted["isError"],
                "human_confirmed": human_confirmed,
            },
        )
        return formatted

    async def handle_jsonrpc_request(
        self,
        payload: dict[str, Any],
        *,
        human_confirmed: bool = False,
    ) -> dict[str, Any] | None:
        """Process a single MCP `2025-06-18` JSON-RPC 2.0 request envelope.

        Returns `None` for valid JSON-RPC notifications (requests omitting `"id"`).
        """
        if not isinstance(payload, dict):
            return _jsonrpc_error(None, _JSONRPC_INVALID_REQUEST, "JSON-RPC payload must be an object.")

        has_id = "id" in payload
        req_id = payload.get("id")
        if payload.get("jsonrpc") != "2.0" or not isinstance(payload.get("method"), str):
            return _jsonrpc_error(
                req_id,
                _JSONRPC_INVALID_REQUEST,
                "Invalid Request: expected jsonrpc='2.0' and string 'method'.",
            )

        method = payload["method"].strip()
        params = payload.get("params")

        if method == "initialize":
            result = {
                "protocolVersion": MCP_PROTOCOL_VERSION,
                "serverInfo": {
                    "name": MCP_SERVER_NAME,
                    "version": MCP_SERVER_VERSION,
                },
                "capabilities": {
                    "tools": {
                        "listChanged": False,
                    }
                },
            }
            log_structured_event(
                event_type="mcp_session_initialized",
                message=f"Handled MCP initialize request (protocolVersion={MCP_PROTOCOL_VERSION}).",
                agent_name="meshguard_mcp_server",
                payload={"protocol_version": MCP_PROTOCOL_VERSION},
            )
            return {"jsonrpc": "2.0", "id": req_id, "result": result}

        if method == "notifications/initialized" or (method.startswith("notifications/") and not has_id):
            log_structured_event(
                event_type="mcp_notification_received",
                message=f"Received MCP notification '{method}'.",
                agent_name="meshguard_mcp_server",
                payload={"method": method},
            )
            if not has_id:
                return None
            return {"jsonrpc": "2.0", "id": req_id, "result": {}}

        if method == "ping":
            return {"jsonrpc": "2.0", "id": req_id, "result": {}}

        if method == "tools/list":
            tools = self.list_tools()
            log_structured_event(
                event_type="mcp_tools_listed",
                message=f"Returned {len(tools)} governed MCP tool definitions.",
                agent_name="meshguard_mcp_server",
                payload={"tool_count": len(tools)},
            )
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"tools": tools},
            }

        if method == "tools/call":
            if not isinstance(params, dict):
                return _jsonrpc_error(
                    req_id,
                    _JSONRPC_INVALID_PARAMS,
                    "Invalid params: 'tools/call' requires an object 'params' with 'name' and 'arguments'.",
                )
            tool_name = params.get("name")
            if not isinstance(tool_name, str) or tool_name not in self._specs:
                log_structured_event(
                    event_type="mcp_unknown_tool_requested",
                    message=f"Rejected MCP tools/call for unknown tool '{tool_name}'.",
                    agent_name="meshguard_mcp_server",
                    level=logging.WARNING,
                    payload={"tool_name": str(tool_name)},
                )
                return _jsonrpc_error(
                    req_id,
                    _JSONRPC_INVALID_PARAMS,
                    f"Unknown governed MCP tool: '{tool_name}'.",
                    data={"available_tools": sorted(self._specs.keys())},
                )
            raw_arguments = params.get("arguments")
            if raw_arguments is None:
                arguments: dict[str, Any] = {}
            elif isinstance(raw_arguments, dict):
                arguments = raw_arguments
            else:
                return _jsonrpc_error(
                    req_id,
                    _JSONRPC_INVALID_PARAMS,
                    "Invalid params: 'arguments' must be a JSON object.",
                )

            meta = params.get("_meta")
            effective_human_confirmed = bool(
                human_confirmed is True
                or params.get("human_confirmed") is True
                or (isinstance(meta, dict) and meta.get("human_confirmed") is True)
            )
            tool_result = await self.call_tool(
                tool_name,
                arguments,
                human_confirmed=effective_human_confirmed,
            )
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": tool_result,
            }

        return _jsonrpc_error(
            req_id,
            _JSONRPC_METHOD_NOT_FOUND,
            f"Method not found: '{method}'.",
        )

    def run_stdio_loop(
        self,
        *,
        stdin: TextIO | None = None,
        stdout: TextIO | None = None,
    ) -> None:
        """Run line-delimited JSON-RPC 2.0 `stdio` transport without touching `print()`.

        All structured diagnostics go to `stderr` via `log_structured_event`; only pure
        JSON-RPC 2.0 response frames are written to `stdout`.
        """
        in_stream = stdin or sys.stdin
        out_stream = stdout or sys.stdout

        log_structured_event(
            event_type="mcp_stdio_loop_started",
            message=f"Starting MeshGuard MCP stdio server ({MCP_PROTOCOL_VERSION}).",
            agent_name="meshguard_mcp_server",
            payload={
                "server_name": MCP_SERVER_NAME,
                "protocol_version": MCP_PROTOCOL_VERSION,
                "tool_count": len(self._specs),
            },
        )

        loop = asyncio.new_event_loop()
        try:
            for raw_line in in_stream:
                line = raw_line.strip()
                if not line:
                    continue
                try:
                    parsed = json.loads(line)
                except json.JSONDecodeError as exc:
                    parse_err = _jsonrpc_error(
                        None,
                        _JSONRPC_PARSE_ERROR,
                        f"Parse error: malformed JSON-RPC frame ({exc.msg}).",
                    )
                    out_stream.write(json.dumps(parse_err, separators=(",", ":")) + "\n")
                    out_stream.flush()
                    continue

                response = loop.run_until_complete(self.handle_jsonrpc_request(parsed))
                if response is not None:
                    out_stream.write(
                        json.dumps(response, separators=(",", ":"), default=str) + "\n"
                    )
                    out_stream.flush()
        finally:
            loop.close()
            log_structured_event(
                event_type="mcp_stdio_loop_stopped",
                message="Stopped MeshGuard MCP stdio server loop.",
                agent_name="meshguard_mcp_server",
            )


def create_official_mcp_server(
    cad_server: CadPhysicsMcpServer | None = None,
) -> Any | None:
    """Bridge `CadPhysicsMcpServer` onto the optional `mcp` Python SDK when installed.

    Returns an `mcp.server.lowlevel.Server` instance in CI/Docker environments where
    `mcp>=1.24.0` is installed, or logs a structured warning and returns `None` locally.
    """
    if importlib.util.find_spec("mcp") is None:
        log_structured_event(
            event_type="mcp_sdk_bridge_unavailable",
            message=(
                "Optional 'mcp' Python SDK is not installed; using native "
                "CadPhysicsMcpServer JSON-RPC 2.0 handler."
            ),
            agent_name="meshguard_mcp_server",
            level=logging.WARNING,
            payload={"protocol_version": MCP_PROTOCOL_VERSION},
        )
        return None

    from mcp import types as mcp_types
    from mcp.server.lowlevel import Server

    backing_server = cad_server or get_cad_physics_mcp_server()
    sdk_server = Server(MCP_SERVER_NAME)

    @sdk_server.list_tools()  # type: ignore[untyped-decorator]
    async def _list_tools() -> list[Any]:
        tools_out: list[Any] = []
        for tool_def in backing_server.list_tools():
            tool_kwargs: dict[str, Any] = {
                "name": tool_def["name"],
                "description": tool_def["description"],
                "inputSchema": tool_def["inputSchema"],
            }
            if hasattr(mcp_types.Tool, "model_fields"):
                if "outputSchema" in mcp_types.Tool.model_fields:
                    tool_kwargs["outputSchema"] = tool_def["outputSchema"]
                if "annotations" in mcp_types.Tool.model_fields:
                    tool_kwargs["annotations"] = tool_def["annotations"]
            tools_out.append(mcp_types.Tool(**tool_kwargs))
        return tools_out

    @sdk_server.call_tool()  # type: ignore[untyped-decorator]
    async def _call_tool(name: str, arguments: dict[str, Any] | None) -> Any:
        call_res = await backing_server.call_tool(
            name=name,
            arguments=dict(arguments or {}),
            human_confirmed=False,
        )
        text_blocks = [
            mcp_types.TextContent(type="text", text=item["text"])
            for item in call_res["content"]
        ]
        if hasattr(mcp_types, "CallToolResult"):
            result_kwargs: dict[str, Any] = {
                "content": text_blocks,
                "isError": bool(call_res["isError"]),
            }
            if (
                hasattr(mcp_types.CallToolResult, "model_fields")
                and "structuredContent" in mcp_types.CallToolResult.model_fields
            ):
                result_kwargs["structuredContent"] = call_res["structuredContent"]
            return mcp_types.CallToolResult(**result_kwargs)
        return text_blocks

    log_structured_event(
        event_type="mcp_sdk_bridge_initialized",
        message="Initialized optional official MCP Python SDK Server bridge.",
        agent_name="meshguard_mcp_server",
        payload={"server_name": MCP_SERVER_NAME, "protocol_version": MCP_PROTOCOL_VERSION},
    )
    return sdk_server


_default_mcp_server: CadPhysicsMcpServer | None = None


def get_cad_physics_mcp_server() -> CadPhysicsMcpServer:
    """Return shared singleton `CadPhysicsMcpServer` instance."""
    global _default_mcp_server
    if _default_mcp_server is None:
        _default_mcp_server = CadPhysicsMcpServer()
    return _default_mcp_server


__all__ = [
    "MCP_PROTOCOL_VERSION",
    "MCP_SERVER_NAME",
    "MCP_SERVER_VERSION",
    "CadPhysicsMcpServer",
    "RecallPartHistoryOutput",
    "create_official_mcp_server",
    "get_cad_physics_mcp_server",
]


if __name__ == "__main__":
    get_cad_physics_mcp_server().run_stdio_loop()
