"""OpenTelemetry Metrics Instrumentation & Live Telemetry Aggregator (Observability Pillar 3).

Metrics & GenAI Cost/Latency Telemetry:
- Initializes an OpenTelemetry `MeterProvider` idempotently with an `InMemoryMetricReader`
  for deterministic unit tests and live `/api/studio/metrics` inspection.
- Optionally attaches a `PeriodicExportingMetricReader` backed by Google Cloud Monitoring
  (`CloudMonitoringMetricsExporter` primary, Google-authenticated `OTLPMetricExporter`
  fallback) whenever `settings.otel_export_cloud_trace` or
  `MESHGUARD_OTEL_EXPORT_CLOUD_MONITORING` is enabled, emitting structured `WARNING`
  telemetry if cloud exporter initialization fails (never silently failing).
- Exposes thread-safe OTel instruments aligned with OpenTelemetry GenAI semantic conventions
  plus a lightweight summary accumulator for LLM tokens/latency/USD cost, tool execution,
  and security guardrail blocks.
"""

from __future__ import annotations

import logging
import os
import threading
from typing import Any

from opentelemetry import metrics as otel_metrics
from opentelemetry.metrics import Counter, Histogram, Meter
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import (
    InMemoryMetricReader,
    MetricExporter,
    MetricReader,
    PeriodicExportingMetricReader,
)
from opentelemetry.sdk.resources import Resource

from meshguard.config.settings import get_settings

_PLACEHOLDER_PROJECT_IDS = frozenset(
    {
        "",
        "your-gcp-project-id",
        "placeholder",
        "example-project",
        "changeme",
    }
)

_TRUTHY_ENV_VALUES = frozenset({"1", "true", "yes", "on"})

# Calibrated per-1M token USD cost estimates (Vertex AI publisher pricing tiers).
# Thinking tokens are billed at the model's output token rate.
MODEL_PRICING_USD_PER_1M_TOKENS: dict[str, dict[str, float]] = {
    "gemini-4-neon": {
        "input": 1.25,
        "output": 10.00,
        "thinking": 10.00,
    },
    "gemini-4-hydrogen": {
        "input": 0.30,
        "output": 2.50,
        "thinking": 2.50,
    },
    "gemini-2.5-pro": {
        "input": 1.25,
        "output": 10.00,
        "thinking": 10.00,
    },
    "gemini-2.5-flash": {
        "input": 0.30,
        "output": 2.50,
        "thinking": 2.50,
    },
}

_DEFAULT_MODEL_PRICING: dict[str, float] = {
    "input": 0.30,
    "output": 2.50,
    "thinking": 2.50,
}

_ERROR_TOOL_STATUSES = frozenset(
    {
        "recoverable_error",
        "policy_blocked",
        "error",
        "unhandled_exception",
    }
)


def _normalize_model_key(model: str) -> str:
    cleaned = str(model or "unknown").strip().lower()
    for prefix in ("publishers/google/models/", "models/"):
        if cleaned.startswith(prefix):
            cleaned = cleaned[len(prefix) :]
    return cleaned or "unknown"


def _resolve_model_pricing(model: str) -> dict[str, float]:
    key = _normalize_model_key(model)
    if key in MODEL_PRICING_USD_PER_1M_TOKENS:
        return MODEL_PRICING_USD_PER_1M_TOKENS[key]
    for known_key, rates in MODEL_PRICING_USD_PER_1M_TOKENS.items():
        if known_key in key:
            return rates
    if "neon" in key or "pro" in key:
        return MODEL_PRICING_USD_PER_1M_TOKENS["gemini-4-neon"]
    if "hydrogen" in key or "flash" in key:
        return MODEL_PRICING_USD_PER_1M_TOKENS["gemini-4-hydrogen"]
    return _DEFAULT_MODEL_PRICING


def estimate_llm_cost_usd(
    model: str,
    *,
    input_tokens: int = 0,
    output_tokens: int = 0,
    thinking_tokens: int = 0,
) -> float:
    """Compute calibrated estimated USD cost for a Gemini LLM invocation."""
    rates = _resolve_model_pricing(model)
    in_tok = max(0, int(input_tokens or 0))
    out_tok = max(0, int(output_tokens or 0))
    think_tok = max(0, int(thinking_tokens or 0))
    raw_cost = (
        (in_tok * rates["input"])
        + (out_tok * rates["output"])
        + (think_tok * rates["thinking"])
    ) / 1_000_000.0
    return round(raw_cost, 8)


def _is_cloud_monitoring_enabled(settings: Any) -> bool:
    if bool(getattr(settings, "otel_export_cloud_trace", False)):
        return True
    if bool(getattr(settings, "otel_export_cloud_monitoring", False)):
        return True
    env_flag = os.environ.get("MESHGUARD_OTEL_EXPORT_CLOUD_MONITORING", "").strip().lower()
    return env_flag in _TRUTHY_ENV_VALUES


def _build_cloud_monitoring_exporter(settings: Any) -> MetricExporter | None:
    """Create Google Cloud Monitoring exporter (CloudMonitoring primary, auth OTLP fallback)."""
    raw_project = str(getattr(settings, "google_cloud_project", "") or "").strip()
    configured_project = "" if raw_project.lower() in _PLACEHOLDER_PROJECT_IDS else raw_project
    primary_error: Exception | None = None

    try:
        from opentelemetry.exporter.cloud_monitoring import (  # type: ignore[import-not-found]
            CloudMonitoringMetricsExporter,
        )

        if configured_project:
            return CloudMonitoringMetricsExporter(project_id=configured_project)
        return CloudMonitoringMetricsExporter()
    except Exception as exc:
        primary_error = exc

    try:
        import google.auth
        import google.auth.transport.requests
        from opentelemetry.exporter.otlp.proto.http.metric_exporter import (
            OTLPMetricExporter,
        )

        credentials, detected_project = google.auth.default(
            scopes=[
                "https://www.googleapis.com/auth/monitoring.write",
                "https://www.googleapis.com/auth/cloud-platform",
            ]
        )
        credentials.refresh(google.auth.transport.requests.Request())

        effective_project = configured_project or str(detected_project or "").strip()
        headers: dict[str, str] = {}
        token = getattr(credentials, "token", None)
        if token:
            headers["Authorization"] = f"Bearer {token}"
        if effective_project and effective_project.lower() not in _PLACEHOLDER_PROJECT_IDS:
            headers["x-goog-user-project"] = effective_project

        endpoint = (
            os.environ.get("OTEL_EXPORTER_OTLP_METRICS_ENDPOINT", "").strip()
            or "https://monitoring.googleapis.com/v1/metrics"
        )
        return OTLPMetricExporter(endpoint=endpoint, headers=headers)
    except Exception as fallback_exc:
        from meshguard.observability.logging import log_structured_event

        log_structured_event(
            event_type="otel_cloud_monitoring_init_warning",
            message=(
                "Google Cloud Monitoring / authenticated OTLP metrics exporter initialization "
                f"failed; continuing with local InMemoryMetricReader only: {fallback_exc}"
            ),
            agent_name="observability_subsystem",
            level=logging.WARNING,
            payload={
                "primary_exporter_error": str(primary_error) if primary_error else None,
                "otlp_fallback_error": str(fallback_exc),
                "otel_service_name": str(getattr(settings, "otel_service_name", "meshguard")),
            },
        )
        return None


def _empty_summary_state() -> dict[str, Any]:
    return {
        "llm_calls": 0,
        "llm_errors": 0,
        "llm_input_tokens": 0,
        "llm_output_tokens": 0,
        "llm_thinking_tokens": 0,
        "llm_estimated_cost_usd": 0.0,
        "llm_duration_ms_sum": 0.0,
        "llm_duration_ms_max": 0.0,
        "llm_by_model": {},
        "llm_by_agent": {},
        "tool_calls": 0,
        "tool_errors": 0,
        "tool_matched_intent_calls": 0,
        "tool_duration_ms_sum": 0.0,
        "tool_by_name": {},
        "tool_errors_by_code": {},
        "guardrail_blocks": 0,
        "guardrail_by_stage": {},
        "guardrail_by_rule_code": {},
        "guardrail_by_agent": {},
    }


_metrics_lock = threading.Lock()
_meter_provider: MeterProvider | None = None
_in_memory_reader: InMemoryMetricReader | None = None
_metrics_initialized = False
_global_provider_registered = False

_token_usage_counter: Counter | None = None
_llm_duration_histogram: Histogram | None = None
_estimated_cost_counter: Counter | None = None
_tool_calls_counter: Counter | None = None
_tool_errors_counter: Counter | None = None
_tool_duration_histogram: Histogram | None = None
_guardrail_blocks_counter: Counter | None = None

_summary_state: dict[str, Any] = _empty_summary_state()


def _create_instruments(provider: MeterProvider) -> None:
    global _token_usage_counter
    global _llm_duration_histogram
    global _estimated_cost_counter
    global _tool_calls_counter
    global _tool_errors_counter
    global _tool_duration_histogram
    global _guardrail_blocks_counter

    meter = provider.get_meter("meshguard.observability.metrics", version="1.0.0")
    _token_usage_counter = meter.create_counter(
        name="gen_ai.client.token.usage",
        unit="{token}",
        description="LLM token usage segmented by model, token type (input/output/thinking), and agent.",
    )
    _llm_duration_histogram = meter.create_histogram(
        name="gen_ai.client.operation.duration",
        unit="ms",
        description="End-to-end LLM invocation latency in milliseconds.",
    )
    _estimated_cost_counter = meter.create_counter(
        name="meshguard.estimated_cost_usd",
        unit="USD",
        description="Calibrated estimated USD cost of Gemini LLM invocations.",
    )
    _tool_calls_counter = meter.create_counter(
        name="meshguard.tool.calls",
        unit="{call}",
        description="Deterministic CAD, physics, and ECN tool invocations.",
    )
    _tool_errors_counter = meter.create_counter(
        name="meshguard.tool.errors",
        unit="{error}",
        description="Tool invocations ending in recoverable error, policy block, or exception.",
    )
    _tool_duration_histogram = meter.create_histogram(
        name="meshguard.tool.duration_ms",
        unit="ms",
        description="Deterministic tool execution latency in milliseconds.",
    )
    _guardrail_blocks_counter = meter.create_counter(
        name="meshguard.guardrail.blocks",
        unit="{block}",
        description="Security, path-confinement, and physics self-eval guardrail blocks.",
    )


def _build_meter_provider(settings: Any, *, include_cloud_exporter: bool) -> tuple[MeterProvider, InMemoryMetricReader]:
    reader = InMemoryMetricReader()
    readers: list[MetricReader] = [reader]

    if include_cloud_exporter and _is_cloud_monitoring_enabled(settings):
        cloud_exporter = _build_cloud_monitoring_exporter(settings)
        if cloud_exporter is not None:
            interval_ms = 60_000
            raw_interval = os.environ.get("MESHGUARD_OTEL_METRIC_EXPORT_INTERVAL_MS", "").strip()
            if raw_interval:
                try:
                    interval_ms = max(1_000, int(raw_interval))
                except ValueError:
                    interval_ms = 60_000
            readers.append(
                PeriodicExportingMetricReader(
                    cloud_exporter,
                    export_interval_millis=interval_ms,
                )
            )

    resource = Resource.create(
        {
            "service.name": settings.otel_service_name,
            "service.version": "1.0.0",
            "cloud.platform": "gcp_vertex_agent_engine",
        }
    )
    provider = MeterProvider(resource=resource, metric_readers=readers)
    return provider, reader


def init_metrics() -> InMemoryMetricReader:
    """Initialize OpenTelemetry `MeterProvider` and instruments idempotently."""
    global _meter_provider, _in_memory_reader, _metrics_initialized, _global_provider_registered
    with _metrics_lock:
        if not _metrics_initialized:
            settings = get_settings()
            provider, reader = _build_meter_provider(settings, include_cloud_exporter=True)
            _meter_provider = provider
            _in_memory_reader = reader
            _create_instruments(provider)

            if not _global_provider_registered and not isinstance(
                otel_metrics.get_meter_provider(), MeterProvider
            ):
                otel_metrics.set_meter_provider(provider)
                _global_provider_registered = True

            _metrics_initialized = True

        assert _in_memory_reader is not None
        return _in_memory_reader


def get_metric_reader() -> InMemoryMetricReader:
    """Return the active `InMemoryMetricReader`, initializing metrics if needed."""
    return init_metrics()


def get_meter(instrumenting_module_name: str = "meshguard") -> Meter:
    """Return an OpenTelemetry Meter bound to MeshGuard's active MeterProvider."""
    init_metrics()
    with _metrics_lock:
        assert _meter_provider is not None
        return _meter_provider.get_meter(instrumenting_module_name)


def record_llm_usage(
    model: str,
    agent_name: str = "meshguard_coordinator",
    input_tokens: int = 0,
    output_tokens: int = 0,
    thinking_tokens: int = 0,
    duration_ms: float = 0.0,
    status: str = "ok",
) -> float:
    """Record LLM token usage, duration, and calibrated USD cost to OTel and live summary."""
    init_metrics()
    model_name = str(model or "unknown").strip() or "unknown"
    agent = str(agent_name or "meshguard_coordinator").strip() or "meshguard_coordinator"
    norm_status = str(status or "ok").strip() or "ok"
    in_tok = max(0, int(input_tokens or 0))
    out_tok = max(0, int(output_tokens or 0))
    think_tok = max(0, int(thinking_tokens or 0))
    total_tok = in_tok + out_tok + think_tok
    dur = max(0.0, float(duration_ms or 0.0))
    estimated_cost = estimate_llm_cost_usd(
        model_name,
        input_tokens=in_tok,
        output_tokens=out_tok,
        thinking_tokens=think_tok,
    )
    is_error = norm_status.lower() in {"error", "failed", "unhandled_exception"}

    with _metrics_lock:
        if _token_usage_counter is not None:
            if in_tok > 0:
                _token_usage_counter.add(
                    in_tok,
                    {
                        "gen_ai.request.model": model_name,
                        "gen_ai.token.type": "input",
                        "meshguard.agent.name": agent,
                    },
                )
            if out_tok > 0:
                _token_usage_counter.add(
                    out_tok,
                    {
                        "gen_ai.request.model": model_name,
                        "gen_ai.token.type": "output",
                        "meshguard.agent.name": agent,
                    },
                )
            if think_tok > 0:
                _token_usage_counter.add(
                    think_tok,
                    {
                        "gen_ai.request.model": model_name,
                        "gen_ai.token.type": "thinking",
                        "meshguard.agent.name": agent,
                    },
                )
        if _llm_duration_histogram is not None:
            _llm_duration_histogram.record(
                dur,
                {
                    "gen_ai.request.model": model_name,
                    "meshguard.agent.name": agent,
                    "status": norm_status,
                },
            )
        if _estimated_cost_counter is not None and estimated_cost > 0.0:
            _estimated_cost_counter.add(
                estimated_cost,
                {
                    "gen_ai.request.model": model_name,
                    "meshguard.agent.name": agent,
                },
            )

        _summary_state["llm_calls"] += 1
        if is_error:
            _summary_state["llm_errors"] += 1
        _summary_state["llm_input_tokens"] += in_tok
        _summary_state["llm_output_tokens"] += out_tok
        _summary_state["llm_thinking_tokens"] += think_tok
        _summary_state["llm_estimated_cost_usd"] += estimated_cost
        _summary_state["llm_duration_ms_sum"] += dur
        if dur > _summary_state["llm_duration_ms_max"]:
            _summary_state["llm_duration_ms_max"] = dur

        by_model = _summary_state["llm_by_model"]
        m_bucket = by_model.setdefault(
            model_name,
            {
                "calls": 0,
                "errors": 0,
                "input_tokens": 0,
                "output_tokens": 0,
                "thinking_tokens": 0,
                "total_tokens": 0,
                "estimated_cost_usd": 0.0,
                "duration_ms_sum": 0.0,
                "duration_ms_max": 0.0,
            },
        )
        m_bucket["calls"] += 1
        if is_error:
            m_bucket["errors"] += 1
        m_bucket["input_tokens"] += in_tok
        m_bucket["output_tokens"] += out_tok
        m_bucket["thinking_tokens"] += think_tok
        m_bucket["total_tokens"] += total_tok
        m_bucket["estimated_cost_usd"] += estimated_cost
        m_bucket["duration_ms_sum"] += dur
        if dur > m_bucket["duration_ms_max"]:
            m_bucket["duration_ms_max"] = dur

        by_agent = _summary_state["llm_by_agent"]
        a_bucket = by_agent.setdefault(
            agent,
            {
                "calls": 0,
                "errors": 0,
                "input_tokens": 0,
                "output_tokens": 0,
                "thinking_tokens": 0,
                "total_tokens": 0,
                "estimated_cost_usd": 0.0,
            },
        )
        a_bucket["calls"] += 1
        if is_error:
            a_bucket["errors"] += 1
        a_bucket["input_tokens"] += in_tok
        a_bucket["output_tokens"] += out_tok
        a_bucket["thinking_tokens"] += think_tok
        a_bucket["total_tokens"] += total_tok
        a_bucket["estimated_cost_usd"] += estimated_cost

    return estimated_cost


def record_tool_execution(
    tool_name: str,
    agent_name: str = "meshguard_coordinator",
    duration_ms: float = 0.0,
    status: str = "ok",
    matched_intent: bool = True,
    error_code: str | None = None,
) -> None:
    """Record tool invocation count, latency, and error classification to OTel and summary."""
    init_metrics()
    tool = str(tool_name or "unknown_tool").strip() or "unknown_tool"
    agent = str(agent_name or "meshguard_coordinator").strip() or "meshguard_coordinator"
    norm_status = str(status or "ok").strip() or "ok"
    matched = bool(matched_intent)
    dur = max(0.0, float(duration_ms or 0.0))
    is_error = (not matched) or (norm_status in _ERROR_TOOL_STATUSES) or bool(error_code)
    norm_error_code = (
        (str(error_code).strip() if error_code else "") or norm_status.upper()
    )

    with _metrics_lock:
        if _tool_calls_counter is not None:
            _tool_calls_counter.add(
                1,
                {
                    "gen_ai.tool.name": tool,
                    "meshguard.agent.name": agent,
                    "status": norm_status,
                    "matched_intent": matched,
                },
            )
        if _tool_duration_histogram is not None:
            _tool_duration_histogram.record(
                dur,
                {
                    "gen_ai.tool.name": tool,
                    "meshguard.agent.name": agent,
                },
            )
        if is_error and _tool_errors_counter is not None:
            _tool_errors_counter.add(
                1,
                {
                    "gen_ai.tool.name": tool,
                    "error_code": norm_error_code,
                    "meshguard.agent.name": agent,
                },
            )

        _summary_state["tool_calls"] += 1
        if matched:
            _summary_state["tool_matched_intent_calls"] += 1
        _summary_state["tool_duration_ms_sum"] += dur

        by_tool = _summary_state["tool_by_name"]
        t_bucket = by_tool.setdefault(
            tool,
            {
                "calls": 0,
                "errors": 0,
                "matched_intent_calls": 0,
                "duration_ms_sum": 0.0,
                "duration_ms_max": 0.0,
                "by_status": {},
            },
        )
        t_bucket["calls"] += 1
        if matched:
            t_bucket["matched_intent_calls"] += 1
        t_bucket["duration_ms_sum"] += dur
        if dur > t_bucket["duration_ms_max"]:
            t_bucket["duration_ms_max"] = dur
        t_bucket["by_status"][norm_status] = t_bucket["by_status"].get(norm_status, 0) + 1

        if is_error:
            _summary_state["tool_errors"] += 1
            t_bucket["errors"] += 1
            err_codes = _summary_state["tool_errors_by_code"]
            err_codes[norm_error_code] = err_codes.get(norm_error_code, 0) + 1


def record_guardrail_block(
    stage: str,
    rule_code: str,
    agent_name: str = "meshguard_coordinator",
) -> None:
    """Record a guardrail block event to OTel and live summary."""
    init_metrics()
    norm_stage = str(stage or "unknown").strip() or "unknown"
    norm_rule = str(rule_code or "POLICY_BLOCKED").strip() or "POLICY_BLOCKED"
    agent = str(agent_name or "meshguard_coordinator").strip() or "meshguard_coordinator"

    with _metrics_lock:
        if _guardrail_blocks_counter is not None:
            _guardrail_blocks_counter.add(
                1,
                {
                    "stage": norm_stage,
                    "rule_code": norm_rule,
                    "meshguard.agent.name": agent,
                },
            )

        _summary_state["guardrail_blocks"] += 1
        by_stage = _summary_state["guardrail_by_stage"]
        by_stage[norm_stage] = by_stage.get(norm_stage, 0) + 1
        by_rule = _summary_state["guardrail_by_rule_code"]
        by_rule[norm_rule] = by_rule.get(norm_rule, 0) + 1
        by_agent = _summary_state["guardrail_by_agent"]
        by_agent[agent] = by_agent.get(agent, 0) + 1


def _serialize_in_memory_reader(reader: InMemoryMetricReader | None) -> dict[str, list[dict[str, Any]]]:
    if reader is None:
        return {}
    metrics_data = reader.get_metrics_data()
    if metrics_data is None:
        return {}

    serialized: dict[str, list[dict[str, Any]]] = {}
    for resource_metric in getattr(metrics_data, "resource_metrics", ()):
        for scope_metric in getattr(resource_metric, "scope_metrics", ()):
            for metric in getattr(scope_metric, "metrics", ()):
                points: list[dict[str, Any]] = []
                data = getattr(metric, "data", None)
                for dp in getattr(data, "data_points", ()):
                    attrs = dict(dp.attributes) if getattr(dp, "attributes", None) else {}
                    if hasattr(dp, "value"):
                        val = dp.value
                        if isinstance(val, float):
                            val = round(val, 8)
                        points.append({"attributes": attrs, "value": val})
                    elif hasattr(dp, "count") and hasattr(dp, "sum"):
                        points.append(
                            {
                                "attributes": attrs,
                                "count": int(dp.count),
                                "sum": round(float(dp.sum), 3),
                                "min": (
                                    round(float(dp.min), 3)
                                    if getattr(dp, "min", None) is not None
                                    else None
                                ),
                                "max": (
                                    round(float(dp.max), 3)
                                    if getattr(dp, "max", None) is not None
                                    else None
                                ),
                            }
                        )
                serialized.setdefault(metric.name, []).extend(points)
    return serialized


def get_metrics_snapshot() -> dict[str, Any]:
    """Return a JSON-serializable live snapshot of aggregated OTel and summary metrics."""
    init_metrics()
    settings = get_settings()

    with _metrics_lock:
        llm_calls = _summary_state["llm_calls"]
        llm_in = _summary_state["llm_input_tokens"]
        llm_out = _summary_state["llm_output_tokens"]
        llm_think = _summary_state["llm_thinking_tokens"]
        llm_dur_sum = _summary_state["llm_duration_ms_sum"]

        by_model_out: dict[str, dict[str, Any]] = {}
        for model_name, bucket in _summary_state["llm_by_model"].items():
            calls = bucket["calls"]
            by_model_out[model_name] = {
                "calls": calls,
                "errors": bucket["errors"],
                "input_tokens": bucket["input_tokens"],
                "output_tokens": bucket["output_tokens"],
                "thinking_tokens": bucket["thinking_tokens"],
                "total_tokens": bucket["total_tokens"],
                "estimated_cost_usd": round(bucket["estimated_cost_usd"], 8),
                "total_duration_ms": round(bucket["duration_ms_sum"], 3),
                "avg_duration_ms": round(bucket["duration_ms_sum"] / calls, 3) if calls else 0.0,
                "max_duration_ms": round(bucket["duration_ms_max"], 3),
            }

        by_agent_out: dict[str, dict[str, Any]] = {}
        for agent_name, bucket in _summary_state["llm_by_agent"].items():
            by_agent_out[agent_name] = {
                "calls": bucket["calls"],
                "errors": bucket["errors"],
                "input_tokens": bucket["input_tokens"],
                "output_tokens": bucket["output_tokens"],
                "thinking_tokens": bucket["thinking_tokens"],
                "total_tokens": bucket["total_tokens"],
                "estimated_cost_usd": round(bucket["estimated_cost_usd"], 8),
            }

        tool_calls = _summary_state["tool_calls"]
        tool_dur_sum = _summary_state["tool_duration_ms_sum"]
        by_tool_out: dict[str, dict[str, Any]] = {}
        for tool_name, bucket in _summary_state["tool_by_name"].items():
            calls = bucket["calls"]
            by_tool_out[tool_name] = {
                "calls": calls,
                "errors": bucket["errors"],
                "matched_intent_calls": bucket["matched_intent_calls"],
                "total_duration_ms": round(bucket["duration_ms_sum"], 3),
                "avg_duration_ms": round(bucket["duration_ms_sum"] / calls, 3) if calls else 0.0,
                "max_duration_ms": round(bucket["duration_ms_max"], 3),
                "by_status": dict(bucket["by_status"]),
            }

        otel_instruments = _serialize_in_memory_reader(_in_memory_reader)

        return {
            "service_name": settings.otel_service_name,
            "llm": {
                "calls": llm_calls,
                "errors": _summary_state["llm_errors"],
                "input_tokens": llm_in,
                "output_tokens": llm_out,
                "thinking_tokens": llm_think,
                "total_tokens": llm_in + llm_out + llm_think,
                "estimated_cost_usd": round(_summary_state["llm_estimated_cost_usd"], 8),
                "total_duration_ms": round(llm_dur_sum, 3),
                "avg_duration_ms": round(llm_dur_sum / llm_calls, 3) if llm_calls else 0.0,
                "max_duration_ms": round(_summary_state["llm_duration_ms_max"], 3),
                "by_model": by_model_out,
                "by_agent": by_agent_out,
            },
            "tools": {
                "calls": tool_calls,
                "errors": _summary_state["tool_errors"],
                "matched_intent_calls": _summary_state["tool_matched_intent_calls"],
                "total_duration_ms": round(tool_dur_sum, 3),
                "avg_duration_ms": round(tool_dur_sum / tool_calls, 3) if tool_calls else 0.0,
                "by_tool": by_tool_out,
                "errors_by_code": dict(_summary_state["tool_errors_by_code"]),
            },
            "guardrails": {
                "blocks": _summary_state["guardrail_blocks"],
                "by_stage": dict(_summary_state["guardrail_by_stage"]),
                "by_rule_code": dict(_summary_state["guardrail_by_rule_code"]),
                "by_agent": dict(_summary_state["guardrail_by_agent"]),
            },
            "otel_instruments": otel_instruments,
        }


def reset_metrics_snapshot() -> None:
    """Reset the live summary accumulator and local InMemoryMetricReader for deterministic tests."""
    global _meter_provider, _in_memory_reader, _metrics_initialized, _summary_state
    with _metrics_lock:
        _summary_state = _empty_summary_state()
        old_provider = _meter_provider
        settings = get_settings()
        provider, reader = _build_meter_provider(settings, include_cloud_exporter=False)
        _meter_provider = provider
        _in_memory_reader = reader
        _create_instruments(provider)
        _metrics_initialized = True
        if old_provider is not None:
            try:
                old_provider.shutdown()
            except Exception:
                pass


__all__ = [
    "MODEL_PRICING_USD_PER_1M_TOKENS",
    "estimate_llm_cost_usd",
    "get_meter",
    "get_metric_reader",
    "get_metrics_snapshot",
    "init_metrics",
    "record_guardrail_block",
    "record_llm_usage",
    "record_tool_execution",
    "reset_metrics_snapshot",
]
