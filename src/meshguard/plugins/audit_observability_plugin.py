"""Intent-vs-Outcome Audit Logging, OpenTelemetry Distributed Tracing & Metrics Plugin.

Observability Pillars 1, 2 & 3:
- Opens linked OpenTelemetry spans (`agent.<name>`, `llm.<model>`, `tool.<name>`) using
  OpenTelemetry GenAI semantic conventions (`gen_ai.operation.name`, `gen_ai.system`,
  `gen_ai.request.model`, `gen_ai.agent.name`, `gen_ai.tool.name`, `gen_ai.usage.*`)
  and wall-clock timers across every coordinator, specialist sub-agent, LLM call, and
  deterministic CAD/physics tool execution.
- `before_model_callback` / `after_model_callback` / `on_model_error_callback`: Emits
  `llm_intended_call` and `llm_actual_outcome` structured logs, skips partial streaming
  chunks, records input/output/thinking tokens, latency, and calibrated USD cost to OTel
  metrics (`meshguard.observability.metrics`).
- `before_tool_callback`: Emits structured `event_type="tool_intended_action"` recording
  `intended_action = {"agent_name", "tool_name", "validated_args", "expected_physical_effect"}`.
- `after_tool_callback` / `on_tool_error_callback`: Emits structured
  `event_type="tool_actual_outcome"`, sets `StatusCode.ERROR` on error/policy-blocked tool
  outcomes, records OTel tool & guardrail-block metrics, and mirrors verified tool outputs
  into canonical session state keys.
- Prevents cross-task `contextvars` detach crashes via `_safe_detach` and prevents
  unbounded dangling HITL span leaks via `_prune_stale_spans`.
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

from google.adk.agents.base_agent import BaseAgent
from google.adk.agents.callback_context import CallbackContext
from google.adk.models import LlmRequest, LlmResponse
from google.adk.plugins import BasePlugin
from google.adk.tools import ToolContext
from google.adk.tools.base_tool import BaseTool
from google.genai import types
from opentelemetry import context as otel_context
from opentelemetry.trace import Span, Status, StatusCode, set_span_in_context

from meshguard.observability.logging import log_structured_event
from meshguard.observability.metrics import (
    record_guardrail_block,
    record_llm_usage,
    record_tool_execution,
)
from meshguard.observability.tracing import get_tracer
from meshguard.schemas.state_keys import (
    LATEST_ECN_RELEASE,
    LATEST_GEOMETRY_REPORT,
    LATEST_PHYSICS_EVALUATION,
    LATEST_REPAIRED_GEOMETRY,
    LATEST_REPAIR_REPORT,
    TEMP_ECN_ERROR,
    TEMP_GEOMETRY_ERROR,
    TEMP_PHYSICS_ERROR,
    TEMP_REPAIR_ERROR,
)
from meshguard.security.pii_redactor import get_pii_redactor

_DEFAULT_STALE_SPAN_MAX_AGE_SECONDS: float = 300.0
_MAX_TRACKED_SPANS_PER_MAP: int = 2048

_ERROR_TOOL_STATUSES: frozenset[str] = frozenset(
    {
        "policy_blocked",
        "recoverable_error",
        "error",
        "unhandled_exception",
    }
)

_EXPECTED_EFFECT_BY_TOOL: dict[str, str] = {
    "inspect_stl_geometry": (
        "Parse binary/ASCII STL topology, verify 1:1 mm scale & manifold watertightness, "
        "and render 4-view orthographic PNG."
    ),
    "repair_and_scale_stl": (
        "Normalize CAD mesh coordinates to 1:1 mm (25.4x if inches), heal open boundary "
        "holes/normals, and write repaired STL to governed outputs/."
    ),
    "reinforce_stl_flange": (
        "Thicken structural mounting flange/wall geometry in 1:1 mm coordinates for DFM "
        "structural compliance and write reinforced STL to governed outputs/."
    ),
    "evaluate_material_and_safety_factor": (
        "Compute deterministic cantilever bending stress (MPa), thermal yield derating, "
        "component mass (g), and dynamic safety factor across candidate materials."
    ),
    "export_approved_ecn_revision": (
        "Write human-approved Engineering Change Notice (ECN) JSON + SHA-256 verified STL "
        "release package to governed outputs/."
    ),
}

_STATE_KEY_BY_TOOL: dict[str, str] = {
    "inspect_stl_geometry": LATEST_GEOMETRY_REPORT,
    "repair_and_scale_stl": LATEST_REPAIR_REPORT,
    "reinforce_stl_flange": LATEST_REPAIR_REPORT,
    "evaluate_material_and_safety_factor": LATEST_PHYSICS_EVALUATION,
    "export_approved_ecn_revision": LATEST_ECN_RELEASE,
}

_TEMP_ERROR_KEY_BY_TOOL: dict[str, str] = {
    "inspect_stl_geometry": TEMP_GEOMETRY_ERROR,
    "repair_and_scale_stl": TEMP_REPAIR_ERROR,
    "reinforce_stl_flange": TEMP_REPAIR_ERROR,
    "evaluate_material_and_safety_factor": TEMP_PHYSICS_ERROR,
    "export_approved_ecn_revision": TEMP_ECN_ERROR,
}


def _current_async_task() -> asyncio.Task[Any] | None:
    """Return the running asyncio Task, or None when called outside an event loop."""
    try:
        return asyncio.current_task()
    except RuntimeError:
        return None


def _safe_detach(token: Any, attach_task: asyncio.Task[Any] | None = None) -> None:
    """Safely detach an OpenTelemetry context token across async task/generator boundaries.

    Preserves exact parent-child span linkage inside single-task workflows while preventing
    `ValueError` crashes and stderr tracebacks when `attach` and `detach` occur across
    different `asyncio.gather` tasks or SSE generator boundaries.
    """
    if token is None:
        return
    if attach_task is not None:
        current_task = _current_async_task()
        if current_task is not None and current_task is not attach_task:
            return
    try:
        otel_context.detach(token)
    except ValueError:
        return


def _extract_usage_tokens(usage_metadata: Any) -> tuple[int, int, int, int]:
    """Extract `(input_tokens, output_tokens, thinking_tokens, total_tokens)` safely."""
    if usage_metadata is None:
        return 0, 0, 0, 0

    def _read_int(field_name: str) -> int:
        raw = (
            usage_metadata.get(field_name)
            if isinstance(usage_metadata, dict)
            else getattr(usage_metadata, field_name, None)
        )
        if raw is None:
            return 0
        try:
            return max(0, int(raw))
        except (TypeError, ValueError):
            return 0

    input_tokens = _read_int("prompt_token_count")
    output_tokens = _read_int("candidates_token_count")
    thinking_tokens = _read_int("thoughts_token_count")
    total_tokens = _read_int("total_token_count")
    if total_tokens == 0:
        total_tokens = input_tokens + output_tokens + thinking_tokens
    return input_tokens, output_tokens, thinking_tokens, total_tokens


def _describe_expected_physical_effect(tool_name: str, tool_args: dict[str, Any]) -> str:
    base = _EXPECTED_EFFECT_BY_TOOL.get(
        tool_name,
        f"Execute deterministic engineering tool '{tool_name}'.",
    )
    if tool_name == "repair_and_scale_stl" and "scale_factor" in tool_args:
        return f"{base} (target scale_factor={tool_args['scale_factor']})"
    if tool_name == "reinforce_stl_flange":
        details: list[str] = []
        factor = tool_args.get("flange_reinforcement_factor") or tool_args.get(
            "reinforcement_factor"
        )
        if factor is not None:
            details.append(f"flange_reinforcement_factor={factor}")
        if "target_flange_thickness_mm" in tool_args:
            details.append(
                f"target_flange_thickness_mm={tool_args['target_flange_thickness_mm']}mm"
            )
        if details:
            return f"{base} ({', '.join(details)})"
    if tool_name == "evaluate_material_and_safety_factor" and "applied_load_n" in tool_args:
        return (
            f"{base} (load={tool_args.get('applied_load_n')}N, "
            f"temp={tool_args.get('operating_temp_c')}C)"
        )
    return base


def _extract_physical_deltas(tool_name: str, result: dict[str, Any]) -> dict[str, Any]:
    """Extract concise physical/engineering delta telemetry from a tool response dictionary."""
    if not isinstance(result, dict):
        return {}
    if result.get("status") in ("recoverable_error", "policy_blocked", "error"):
        return {
            "error_code": result.get("error_code"),
            "recommended_next_tool": result.get("recommended_next_tool"),
        }

    if tool_name == "inspect_stl_geometry":
        return {
            "inferred_unit_system": result.get("inferred_unit_system"),
            "is_watertight": result.get("is_watertight"),
            "volume_mm3": result.get("volume_mm3"),
            "orthographic_png_path": result.get("orthographic_png_path"),
        }
    if tool_name == "repair_and_scale_stl":
        return {
            "applied_scale_factor": result.get("applied_scale_factor"),
            "before_watertight": result.get("before_watertight"),
            "after_watertight": result.get("after_watertight"),
            "before_extents_raw": result.get("before_extents_raw"),
            "after_extents_mm": result.get("after_extents_mm"),
            "repaired_volume_mm3": result.get("repaired_volume_mm3"),
        }
    if tool_name == "reinforce_stl_flange":
        deltas: dict[str, Any] = {
            "flange_reinforcement_factor": result.get("flange_reinforcement_factor"),
            "effective_flange_thickness_mm": result.get("effective_flange_thickness_mm"),
            "after_watertight": result.get("after_watertight"),
            "after_extents_mm": result.get("after_extents_mm"),
            "repaired_volume_mm3": result.get("repaired_volume_mm3"),
            "repaired_stl_path": result.get("repaired_stl_path"),
        }
        for optional_key in (
            "before_flange_thickness_mm",
            "after_flange_thickness_mm",
            "reinforced_stl_path",
            "reinforced_volume_mm3",
            "applied_scale_factor",
        ):
            if optional_key in result:
                deltas[optional_key] = result.get(optional_key)
        return deltas
    if tool_name == "evaluate_material_and_safety_factor":
        return {
            "recommended_material_id": result.get("recommended_material_id"),
            "qualified_material_ids": result.get("qualified_material_ids"),
            "flange_thickness_mm": result.get("flange_thickness_mm"),
        }
    if tool_name == "export_approved_ecn_revision":
        return {
            "ecn_id": result.get("ecn_id"),
            "target_revision": result.get("target_revision"),
            "selected_material_id": result.get("selected_material_id"),
            "verified_safety_factor": result.get("verified_safety_factor"),
            "sha256_stl_digest": result.get("sha256_stl_digest"),
        }
    return {k: v for k, v in list(result.items())[:5]}


def _sync_canonical_state(tool_name: str, tool_context: ToolContext, result: dict[str, Any]) -> None:
    """Mirror verified tool outputs into canonical `tool_context.state` keys without error clobbering."""
    if not isinstance(result, dict):
        return
    state = getattr(tool_context, "state", None)
    if state is None:
        return

    status = result.get("status")
    if status in ("policy_blocked", "recoverable_error", "error"):
        temp_error_key = _TEMP_ERROR_KEY_BY_TOOL.get(tool_name)
        if temp_error_key:
            try:
                state[temp_error_key] = result
            except Exception:
                pass

        # Preserve measured partial geometry telemetry (plus defect codes) on pre-flight defect
        # errors ONLY when canonical geometry state is unset (or matches the same failed pre-flight
        # record lacking defect codes), never clobbering previously verified geometry.
        if tool_name == "inspect_stl_geometry" and status != "policy_blocked":
            partial = result.get("partial_metrics")
            if isinstance(partial, dict) and "is_watertight" in partial:
                existing = state.get(LATEST_GEOMETRY_REPORT) if hasattr(state, "get") else None
                should_preserve = existing is None or (
                    isinstance(existing, dict)
                    and existing.get("passed_preflight") is False
                    and existing.get("stl_path") == partial.get("stl_path")
                    and not existing.get("error_code")
                )
                if should_preserve:
                    preserved = dict(partial)
                    if result.get("error_code"):
                        preserved["error_code"] = result["error_code"]
                    if "secondary_error_codes" in result:
                        preserved["secondary_error_codes"] = list(
                            result.get("secondary_error_codes") or []
                        )
                    try:
                        state[LATEST_GEOMETRY_REPORT] = preserved
                    except Exception:
                        pass
        return

    state_key = _STATE_KEY_BY_TOOL.get(tool_name)
    if not state_key:
        return
    # For physics evaluation, only overwrite `latest_physics_evaluation` when candidates exist
    if tool_name == "evaluate_material_and_safety_factor" and (
        "candidates" not in result or not isinstance(result.get("candidates"), list)
    ):
        try:
            state[TEMP_PHYSICS_ERROR] = result
        except Exception:
            pass
        return
    try:
        state[state_key] = result
        if tool_name in ("repair_and_scale_stl", "reinforce_stl_flange"):
            state[LATEST_REPAIRED_GEOMETRY] = result
    except Exception:
        pass


class AuditObservabilityPlugin(BasePlugin):
    """Emits intent-vs-outcome structured logs, GenAI OTel spans, and live OTel metrics."""

    def __init__(
        self,
        *,
        name: str = "meshguard_audit_observability",
        stale_span_max_age_seconds: float = _DEFAULT_STALE_SPAN_MAX_AGE_SECONDS,
    ) -> None:
        super().__init__(name=name)
        self._stale_span_max_age_seconds = stale_span_max_age_seconds
        self._agent_spans: dict[str, tuple[Span, Any, float, asyncio.Task[Any] | None]] = {}
        self._model_spans: dict[str, tuple[Span, Any, float, str, asyncio.Task[Any] | None]] = {}
        self._tool_spans: dict[
            str, tuple[Span, Any, float, dict[str, Any], asyncio.Task[Any] | None]
        ] = {}

    def _agent_key(self, agent: BaseAgent, callback_context: CallbackContext) -> str:
        inv_id = getattr(callback_context, "invocation_id", None) or "local"
        return f"{inv_id}::{agent.name}"

    def _model_key(self, callback_context: CallbackContext) -> str:
        inv_id = getattr(callback_context, "invocation_id", None) or "local"
        agent_name = getattr(callback_context, "agent_name", None) or "meshguard_coordinator"
        branch = getattr(callback_context, "branch", None) or ""
        return f"{inv_id}::{agent_name}::{branch}" if branch else f"{inv_id}::{agent_name}"

    def _tool_key(self, tool: BaseTool, tool_context: ToolContext) -> str:
        inv_id = getattr(tool_context, "invocation_id", None) or "local"
        fc_id = getattr(tool_context, "function_call_id", None) or tool.name
        return f"{inv_id}::{fc_id}"

    def _prune_stale_spans(self, max_age_seconds: float | None = None) -> int:
        """Gracefully end and evict dangling spans left open by HITL pauses or aborted turns."""
        threshold = (
            self._stale_span_max_age_seconds if max_age_seconds is None else max_age_seconds
        )
        now = time.perf_counter()

        span_maps: tuple[tuple[str, dict[str, tuple[Any, ...]]], ...] = (
            ("model", self._model_spans),
            ("tool", self._tool_spans),
            ("agent", self._agent_spans),
        )

        # Identify stale entries first so we know whether any active non-stale spans remain.
        stale_by_kind: list[tuple[str, dict[str, tuple[Any, ...]], list[str]]] = []
        total_non_stale = 0
        for kind, mapping in span_maps:
            stale_keys: list[str] = []
            for key, entry in list(mapping.items()):
                started_at = float(entry[2])
                if (now - started_at) >= threshold:
                    stale_keys.append(key)
            # Enforce hard upper bound even within the TTL window to guarantee zero memory leaks.
            remaining_count = len(mapping) - len(stale_keys)
            if remaining_count > _MAX_TRACKED_SPANS_PER_MAP:
                overflow = remaining_count - _MAX_TRACKED_SPANS_PER_MAP
                stale_set = set(stale_keys)
                oldest_active = sorted(
                    ((float(e[2]), k) for k, e in mapping.items() if k not in stale_set),
                    key=lambda item: item[0],
                )
                stale_keys.extend(k for _, k in oldest_active[:overflow])
                remaining_count = max(0, len(mapping) - len(stale_keys))
            total_non_stale += remaining_count
            if stale_keys:
                stale_by_kind.append((kind, mapping, stale_keys))

        if not stale_by_kind:
            return 0

        safe_to_detach = total_non_stale == 0
        pruned_counts: dict[str, int] = {}
        pruned_total = 0

        for kind, mapping, stale_keys in stale_by_kind:
            count = 0
            for key in stale_keys:
                entry = mapping.pop(key, None)
                if entry is None:
                    continue
                span: Span = entry[0]
                token = entry[1]
                started_at = float(entry[2])
                attach_task = entry[-1] if isinstance(entry[-1], asyncio.Task) else None
                age_s = round(max(0.0, now - started_at), 3)
                try:
                    span.set_attribute("meshguard.span.stale_evicted", True)
                    span.set_attribute("meshguard.span.age_seconds", age_s)
                    span.set_status(Status(StatusCode.ERROR, "STALE_SPAN_EVICTED"))
                except Exception:
                    pass
                if safe_to_detach:
                    _safe_detach(token, attach_task)
                try:
                    span.end()
                except Exception:
                    pass
                count += 1
            if count:
                pruned_counts[kind] = count
                pruned_total += count

        if pruned_total > 0:
            log_structured_event(
                event_type="stale_otel_spans_pruned",
                message=(
                    f"Evicted {pruned_total} dangling OpenTelemetry span(s) older than "
                    f"{threshold:.1f}s (HITL pause or aborted turn cleanup)."
                ),
                agent_name="observability_subsystem",
                level=logging.WARNING,
                payload={
                    "pruned_total": pruned_total,
                    "pruned_by_kind": pruned_counts,
                    "max_age_seconds": threshold,
                },
            )
        return pruned_total

    def _close_lingering_model_spans_for_agent(
        self,
        agent: BaseAgent,
        callback_context: CallbackContext,
    ) -> None:
        """Close any unclosed model spans for this agent turn (e.g., short-circuited guardrail)."""
        inv_id = getattr(callback_context, "invocation_id", None) or "local"
        prefix = f"{inv_id}::{agent.name}"
        matching_keys = [
            key
            for key in list(self._model_spans.keys())
            if key == prefix or key.startswith(f"{prefix}::")
        ]
        for key in matching_keys:
            entry = self._model_spans.pop(key, None)
            if entry is None:
                continue
            span, token, started_at, _model_name, attach_task = entry
            duration_ms = round((time.perf_counter() - started_at) * 1000.0, 3)
            span.set_attribute("meshguard.llm.duration_ms", duration_ms)
            span.set_attribute("meshguard.llm.closed_on_agent_exit", True)
            _safe_detach(token, attach_task)
            span.end()

    async def before_agent_callback(
        self,
        *,
        agent: BaseAgent,
        callback_context: CallbackContext,
    ) -> types.Content | None:
        self._prune_stale_spans()
        inv_id = str(getattr(callback_context, "invocation_id", None) or "local")
        tracer = get_tracer("meshguard.plugins.audit")
        span = tracer.start_span(
            f"agent.{agent.name}",
            attributes={
                "gen_ai.operation.name": "invoke_agent",
                "gen_ai.agent.name": agent.name,
                "meshguard.agent.name": agent.name,
                "meshguard.invocation_id": inv_id,
            },
        )
        token = otel_context.attach(set_span_in_context(span))
        key = self._agent_key(agent, callback_context)
        self._agent_spans[key] = (span, token, time.perf_counter(), _current_async_task())

        log_structured_event(
            event_type="agent_turn_started",
            message=f"Agent '{agent.name}' started execution.",
            agent_name=agent.name,
            payload={"agent_name": agent.name},
        )
        return None

    async def after_agent_callback(
        self,
        *,
        agent: BaseAgent,
        callback_context: CallbackContext,
    ) -> types.Content | None:
        self._close_lingering_model_spans_for_agent(agent, callback_context)
        key = self._agent_key(agent, callback_context)
        entry = self._agent_spans.pop(key, None)
        duration_ms = 0.0
        if entry is not None:
            span, token, started_at, attach_task = entry
            duration_ms = round((time.perf_counter() - started_at) * 1000.0, 3)
            span.set_attribute("meshguard.agent.duration_ms", duration_ms)
            span.set_status(Status(StatusCode.OK))
            _safe_detach(token, attach_task)
            span.end()

        log_structured_event(
            event_type="agent_turn_completed",
            message=f"Agent '{agent.name}' completed execution in {duration_ms:.2f} ms.",
            agent_name=agent.name,
            payload={"agent_name": agent.name, "duration_ms": duration_ms},
        )
        return None

    async def on_agent_error_callback(
        self,
        *,
        agent: BaseAgent,
        callback_context: CallbackContext,
        error: Exception,
    ) -> None:
        self._close_lingering_model_spans_for_agent(agent, callback_context)
        key = self._agent_key(agent, callback_context)
        entry = self._agent_spans.pop(key, None)
        if entry is not None:
            span, token, started_at, attach_task = entry
            duration_ms = round((time.perf_counter() - started_at) * 1000.0, 3)
            span.set_attribute("meshguard.agent.duration_ms", duration_ms)
            span.record_exception(error)
            span.set_status(Status(StatusCode.ERROR, str(error)))
            _safe_detach(token, attach_task)
            span.end()

        log_structured_event(
            event_type="agent_turn_error",
            message=f"Agent '{agent.name}' raised error: {error}",
            agent_name=agent.name,
            level=logging.ERROR,
            payload={"agent_name": agent.name, "error": str(error)},
        )

    async def before_model_callback(
        self,
        *,
        callback_context: CallbackContext,
        llm_request: LlmRequest,
    ) -> LlmResponse | None:
        self._prune_stale_spans()
        agent_name = str(getattr(callback_context, "agent_name", None) or "meshguard_coordinator")
        inv_id = str(getattr(callback_context, "invocation_id", None) or "local")
        model = str(getattr(llm_request, "model", None) or "unknown").strip() or "unknown"

        key = self._model_key(callback_context)
        existing = self._model_spans.pop(key, None)
        if existing is not None:
            prev_span, prev_token, prev_started_at, _prev_model, prev_task = existing
            prev_span.set_attribute(
                "meshguard.llm.duration_ms",
                round((time.perf_counter() - prev_started_at) * 1000.0, 3),
            )
            prev_span.set_attribute("meshguard.llm.superseded", True)
            _safe_detach(prev_token, prev_task)
            prev_span.end()

        tracer = get_tracer("meshguard.plugins.audit")
        span = tracer.start_span(
            f"llm.{model}",
            attributes={
                "gen_ai.operation.name": "chat",
                "gen_ai.system": "gcp.vertex_ai",
                "gen_ai.request.model": model,
                "gen_ai.agent.name": agent_name,
                "meshguard.agent.name": agent_name,
                "meshguard.invocation_id": inv_id,
            },
        )
        token = otel_context.attach(set_span_in_context(span))
        self._model_spans[key] = (
            span,
            token,
            time.perf_counter(),
            model,
            _current_async_task(),
        )

        contents = getattr(llm_request, "contents", None) or []
        tools_dict = getattr(llm_request, "tools_dict", None) or {}
        log_structured_event(
            event_type="llm_intended_call",
            message=f"Agent '{agent_name}' initiating LLM call to model '{model}'.",
            agent_name=agent_name,
            payload={
                "agent_name": agent_name,
                "model": model,
                "contents_count": len(contents),
                "tool_count": len(tools_dict),
            },
        )
        return None

    async def after_model_callback(
        self,
        *,
        callback_context: CallbackContext,
        llm_response: LlmResponse,
    ) -> LlmResponse | None:
        if bool(getattr(llm_response, "partial", False)):
            return None

        agent_name = str(getattr(callback_context, "agent_name", None) or "meshguard_coordinator")
        key = self._model_key(callback_context)
        entry = self._model_spans.pop(key, None)

        model = (
            entry[3]
            if entry is not None
            else str(getattr(llm_response, "model_version", None) or "unknown").strip() or "unknown"
        )
        duration_ms = (
            round((time.perf_counter() - entry[2]) * 1000.0, 3) if entry is not None else 0.0
        )

        usage_metadata = getattr(llm_response, "usage_metadata", None)
        input_tokens, output_tokens, thinking_tokens, total_tokens = _extract_usage_tokens(
            usage_metadata
        )

        error_code = getattr(llm_response, "error_code", None)
        status = "error" if error_code else "ok"

        estimated_cost_usd = record_llm_usage(
            model=model,
            agent_name=agent_name,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            thinking_tokens=thinking_tokens,
            duration_ms=duration_ms,
            status=status,
        )

        if entry is not None:
            span, token, _started_at, _stored_model, attach_task = entry
            span.set_attribute("gen_ai.usage.input_tokens", input_tokens)
            span.set_attribute("gen_ai.usage.output_tokens", output_tokens)
            span.set_attribute("gen_ai.usage.thinking_tokens", thinking_tokens)
            span.set_attribute("gen_ai.usage.total_tokens", total_tokens)
            span.set_attribute("meshguard.llm.duration_ms", duration_ms)
            span.set_attribute("meshguard.llm.estimated_cost_usd", estimated_cost_usd)
            model_version = getattr(llm_response, "model_version", None)
            if model_version:
                span.set_attribute("gen_ai.response.model", str(model_version))
            finish_reason = getattr(llm_response, "finish_reason", None)
            if finish_reason:
                span.set_attribute("gen_ai.response.finish_reasons", [str(finish_reason)])
            if status == "error":
                span.set_status(Status(StatusCode.ERROR, str(error_code)))
            else:
                span.set_status(Status(StatusCode.OK))
            _safe_detach(token, attach_task)
            span.end()

        log_structured_event(
            event_type="llm_actual_outcome",
            message=(
                f"LLM '{model}' completed for agent '{agent_name}' with status='{status}' "
                f"(in={input_tokens}, out={output_tokens}, think={thinking_tokens}, "
                f"cost=${estimated_cost_usd:.6f}) in {duration_ms:.2f} ms."
            ),
            agent_name=agent_name,
            level=logging.ERROR if status == "error" else logging.INFO,
            payload={
                "agent_name": agent_name,
                "model": model,
                "status": status,
                "duration_ms": duration_ms,
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "thinking_tokens": thinking_tokens,
                "total_tokens": total_tokens,
                "estimated_cost_usd": estimated_cost_usd,
                "error_code": str(error_code) if error_code else None,
            },
        )
        return None

    async def on_model_error_callback(
        self,
        *,
        callback_context: CallbackContext,
        llm_request: LlmRequest,
        error: Exception,
    ) -> LlmResponse | None:
        agent_name = str(getattr(callback_context, "agent_name", None) or "meshguard_coordinator")
        key = self._model_key(callback_context)
        entry = self._model_spans.pop(key, None)

        model = (
            entry[3]
            if entry is not None
            else str(getattr(llm_request, "model", None) or "unknown").strip() or "unknown"
        )
        duration_ms = (
            round((time.perf_counter() - entry[2]) * 1000.0, 3) if entry is not None else 0.0
        )

        if entry is not None:
            span, token, _started_at, _stored_model, attach_task = entry
            span.set_attribute("meshguard.llm.duration_ms", duration_ms)
            span.record_exception(error)
            span.set_status(Status(StatusCode.ERROR, str(error)))
            _safe_detach(token, attach_task)
            span.end()

        record_llm_usage(
            model=model,
            agent_name=agent_name,
            input_tokens=0,
            output_tokens=0,
            thinking_tokens=0,
            duration_ms=duration_ms,
            status="error",
        )

        log_structured_event(
            event_type="llm_actual_outcome",
            message=f"LLM '{model}' failed for agent '{agent_name}' with error: {error}",
            agent_name=agent_name,
            level=logging.ERROR,
            payload={
                "agent_name": agent_name,
                "model": model,
                "status": "error",
                "duration_ms": duration_ms,
                "input_tokens": 0,
                "output_tokens": 0,
                "thinking_tokens": 0,
                "total_tokens": 0,
                "estimated_cost_usd": 0.0,
                "error": str(error),
            },
        )
        return None

    async def before_tool_callback(
        self,
        *,
        tool: BaseTool,
        tool_args: dict[str, Any],
        tool_context: ToolContext,
    ) -> dict[str, Any] | None:
        self._prune_stale_spans()
        agent_name = str(getattr(tool_context, "agent_name", None) or "meshguard_coordinator")
        scrubbed_args = get_pii_redactor().redact_payload(dict(tool_args or {}))
        intended_action: dict[str, Any] = {
            "agent_name": agent_name,
            "tool_name": tool.name,
            "validated_args": scrubbed_args,
            "expected_physical_effect": _describe_expected_physical_effect(
                tool.name,
                scrubbed_args,
            ),
        }

        tracer = get_tracer("meshguard.plugins.audit")
        span = tracer.start_span(
            f"tool.{tool.name}",
            attributes={
                "gen_ai.operation.name": "execute_tool",
                "gen_ai.tool.name": tool.name,
                "gen_ai.agent.name": agent_name,
                "meshguard.agent.name": agent_name,
                "meshguard.tool.name": tool.name,
                "meshguard.tool.expected_effect": intended_action["expected_physical_effect"],
            },
        )
        token = otel_context.attach(set_span_in_context(span))
        key = self._tool_key(tool, tool_context)
        self._tool_spans[key] = (
            span,
            token,
            time.perf_counter(),
            intended_action,
            _current_async_task(),
        )

        log_structured_event(
            event_type="tool_intended_action",
            message=f"Agent '{agent_name}' intends to invoke tool '{tool.name}'.",
            agent_name=agent_name,
            payload={"intended_action": intended_action},
        )
        return None

    async def after_tool_callback(
        self,
        *,
        tool: BaseTool,
        tool_args: dict[str, Any],
        tool_context: ToolContext,
        result: dict[str, Any],
    ) -> dict[str, Any] | None:
        agent_name = str(getattr(tool_context, "agent_name", None) or "meshguard_coordinator")
        key = self._tool_key(tool, tool_context)
        entry = self._tool_spans.pop(key, None)

        duration_ms = 0.0
        intended_action: dict[str, Any] = {
            "agent_name": agent_name,
            "tool_name": tool.name,
            "validated_args": get_pii_redactor().redact_payload(dict(tool_args or {})),
            "expected_physical_effect": _describe_expected_physical_effect(
                tool.name,
                tool_args or {},
            ),
        }

        status = str(result.get("status", "ok")) if isinstance(result, dict) else "ok"
        error_code = (
            str(result.get("error_code"))
            if isinstance(result, dict) and result.get("error_code")
            else None
        )
        matched_intent = status not in _ERROR_TOOL_STATUSES
        physical_deltas = _extract_physical_deltas(tool.name, result)

        _sync_canonical_state(tool.name, tool_context, result)

        if entry is not None:
            span, token, started_at, stored_intent, attach_task = entry
            intended_action = stored_intent
            duration_ms = round((time.perf_counter() - started_at) * 1000.0, 3)
            span.set_attribute("meshguard.tool.status", status)
            span.set_attribute("meshguard.tool.duration_ms", duration_ms)
            span.set_attribute("meshguard.tool.matched_intent", matched_intent)
            if status in _ERROR_TOOL_STATUSES:
                err_desc = error_code or status
                span.set_attribute("meshguard.tool.error_code", err_desc)
                span.set_status(Status(StatusCode.ERROR, err_desc))
            else:
                span.set_status(Status(StatusCode.OK))
            _safe_detach(token, attach_task)
            span.end()

        record_tool_execution(
            tool_name=tool.name,
            agent_name=agent_name,
            duration_ms=duration_ms,
            status=status,
            matched_intent=matched_intent,
            error_code=error_code,
        )
        if status == "policy_blocked":
            record_guardrail_block(
                stage="before_tool",
                rule_code=error_code or "POLICY_BLOCKED",
                agent_name=agent_name,
            )

        actual_outcome: dict[str, Any] = {
            "agent_name": agent_name,
            "tool_name": tool.name,
            "status": status,
            "duration_ms": duration_ms,
            "physical_deltas": get_pii_redactor().redact_payload(physical_deltas),
            "matched_intent": matched_intent,
        }

        log_structured_event(
            event_type="tool_actual_outcome",
            message=(
                f"Tool '{tool.name}' completed with status='{status}' "
                f"(matched_intent={matched_intent}) in {duration_ms:.2f} ms."
            ),
            agent_name=agent_name,
            payload={
                "intended_action": intended_action,
                "actual_outcome": actual_outcome,
            },
        )
        return None

    async def on_tool_error_callback(
        self,
        *,
        tool: BaseTool,
        tool_args: dict[str, Any],
        tool_context: ToolContext,
        error: Exception,
    ) -> dict[str, Any] | None:
        agent_name = str(getattr(tool_context, "agent_name", None) or "meshguard_coordinator")
        key = self._tool_key(tool, tool_context)
        entry = self._tool_spans.pop(key, None)
        duration_ms = 0.0
        if entry is not None:
            span, token, started_at, _stored_intent, attach_task = entry
            duration_ms = round((time.perf_counter() - started_at) * 1000.0, 3)
            span.set_attribute("meshguard.tool.status", "unhandled_exception")
            span.set_attribute("meshguard.tool.duration_ms", duration_ms)
            span.set_attribute("meshguard.tool.matched_intent", False)
            span.record_exception(error)
            span.set_status(Status(StatusCode.ERROR, str(error)))
            _safe_detach(token, attach_task)
            span.end()

        record_tool_execution(
            tool_name=tool.name,
            agent_name=agent_name,
            duration_ms=duration_ms,
            status="unhandled_exception",
            matched_intent=False,
            error_code=type(error).__name__,
        )

        actual_outcome: dict[str, Any] = {
            "agent_name": agent_name,
            "tool_name": tool.name,
            "status": "unhandled_exception",
            "duration_ms": duration_ms,
            "physical_deltas": {"exception": str(error)},
            "matched_intent": False,
        }
        log_structured_event(
            event_type="tool_actual_outcome",
            message=f"Tool '{tool.name}' failed with unhandled exception: {error}",
            agent_name=agent_name,
            level=logging.ERROR,
            payload={"actual_outcome": actual_outcome},
        )
        return None
