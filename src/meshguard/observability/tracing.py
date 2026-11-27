"""OpenTelemetry Distributed Tracing Instrumentation for MeshGuard NPD.

Distributed Tracing:
- Links parent/child spans across root query -> coordinator -> sub-agents -> tools -> async memory tasks.
- Supports Google Cloud Trace / OTLP HTTP export in cloud deployments and local JSONL span
  export (`outputs/otel_traces.jsonl`) + in-memory span inspection for deterministic demos & tests.
"""

from __future__ import annotations

import json
import logging
import os
import threading
from collections import deque
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import (
    BatchSpanProcessor,
    SimpleSpanProcessor,
    SpanExporter,
    SpanExportResult,
)

from meshguard.config.settings import get_settings
from meshguard.security.pii_redactor import get_pii_redactor

_PLACEHOLDER_PROJECT_IDS = frozenset(
    {
        "",
        "your-gcp-project-id",
        "placeholder",
        "example-project",
        "changeme",
    }
)


class JsonLinesSpanExporter(SpanExporter):
    """Exports completed OpenTelemetry spans as PII-scrubbed JSONL records for local audit & tests."""

    def __init__(self, output_path: Path, *, max_recorded_spans: int = 500) -> None:
        self._output_path = output_path
        self._lock = threading.Lock()
        self._recorded_spans: deque[dict[str, Any]] = deque(maxlen=max_recorded_spans)

    @property
    def recorded_spans(self) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._recorded_spans)

    def clear_memory_buffer(self) -> None:
        with self._lock:
            self._recorded_spans.clear()

    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        redactor = get_pii_redactor()
        serialized_rows: list[str] = []
        parsed_rows: list[dict[str, Any]] = []

        for span in spans:
            ctx = span.get_span_context()
            parent_ctx = span.parent
            raw_attrs = dict(span.attributes or {})
            record: dict[str, Any] = {
                "name": span.name,
                "trace_id": f"{ctx.trace_id:032x}",
                "span_id": f"{ctx.span_id:016x}",
                "parent_span_id": f"{parent_ctx.span_id:016x}" if parent_ctx else None,
                "start_time_unix_nano": span.start_time,
                "end_time_unix_nano": span.end_time,
                "duration_ms": round(
                    max(0.0, ((span.end_time or 0) - (span.start_time or 0)) / 1_000_000.0),
                    3,
                ),
                "status": span.status.status_code.name,
                "attributes": redactor.redact_payload_fast(raw_attrs),
            }
            parsed_rows.append(record)
            serialized_rows.append(json.dumps(record, separators=(",", ":"), default=str))

        with self._lock:
            self._recorded_spans.extend(parsed_rows)
            try:
                self._output_path.parent.mkdir(parents=True, exist_ok=True)
                with self._output_path.open("a", encoding="utf-8") as handle:
                    for row in serialized_rows:
                        handle.write(row + "\n")
            except OSError:
                return SpanExportResult.FAILURE

        return SpanExportResult.SUCCESS

    def shutdown(self) -> None:
        return None


def _build_cloud_trace_exporter(settings: Any) -> SpanExporter | None:
    """Create Google Cloud Trace exporter (CloudTraceSpanExporter primary, auth OTLP fallback)."""
    raw_project = str(getattr(settings, "google_cloud_project", "") or "").strip()
    configured_project = "" if raw_project.lower() in _PLACEHOLDER_PROJECT_IDS else raw_project
    primary_error: Exception | None = None

    try:
        from opentelemetry.exporter.cloud_trace import (  # type: ignore[import-not-found]
            CloudTraceSpanExporter,
        )

        if configured_project:
            return CloudTraceSpanExporter(project_id=configured_project)
        return CloudTraceSpanExporter()
    except Exception as exc:
        primary_error = exc

    try:
        import google.auth
        import google.auth.transport.requests
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import (
            OTLPSpanExporter,
        )

        credentials, detected_project = google.auth.default(
            scopes=[
                "https://www.googleapis.com/auth/trace.append",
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

        endpoint = os.environ.get(
            "OTEL_EXPORTER_OTLP_ENDPOINT",
            "https://telemetry.googleapis.com/v1/traces",
        )
        return OTLPSpanExporter(endpoint=endpoint, headers=headers)
    except Exception as fallback_exc:
        from meshguard.observability.logging import log_structured_event

        log_structured_event(
            event_type="otel_cloud_trace_init_warning",
            message=(
                "Google Cloud Trace / authenticated OTLP exporter initialization failed; "
                f"continuing with local JSONL tracing only: {fallback_exc}"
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


_provider_lock = threading.Lock()
_json_exporter: JsonLinesSpanExporter | None = None
_provider_initialized = False


def init_tracing(force_reinit_path: Path | None = None) -> JsonLinesSpanExporter:
    """Initialize OpenTelemetry TracerProvider idempotently and return local span exporter."""
    global _json_exporter, _provider_initialized
    with _provider_lock:
        settings = get_settings()
        target_path = force_reinit_path or settings.resolved_trace_json_path

        if not _provider_initialized:
            _json_exporter = JsonLinesSpanExporter(output_path=target_path)
            current_provider = trace.get_tracer_provider()
            if isinstance(current_provider, TracerProvider):
                provider = current_provider
                provider.add_span_processor(SimpleSpanProcessor(_json_exporter))
            else:
                resource = Resource.create(
                    {
                        "service.name": settings.otel_service_name,
                        "service.version": "1.0.0",
                        "cloud.platform": "gcp_vertex_agent_engine",
                    }
                )
                provider = TracerProvider(resource=resource)
                provider.add_span_processor(SimpleSpanProcessor(_json_exporter))
                trace.set_tracer_provider(provider)

            if settings.otel_export_cloud_trace:
                cloud_exporter = _build_cloud_trace_exporter(settings)
                if cloud_exporter is not None:
                    provider.add_span_processor(BatchSpanProcessor(cloud_exporter))

            _provider_initialized = True
        elif force_reinit_path is not None and _json_exporter is not None:
            _json_exporter._output_path = force_reinit_path

        assert _json_exporter is not None
        return _json_exporter


def get_tracer(instrumenting_module_name: str = "meshguard") -> trace.Tracer:
    """Return an active OpenTelemetry tracer, initializing the provider if needed."""
    init_tracing()
    return trace.get_tracer(instrumenting_module_name)


def get_local_span_exporter() -> JsonLinesSpanExporter:
    """Return the active JsonLinesSpanExporter for span verification in tests and demos."""
    return init_tracing()
