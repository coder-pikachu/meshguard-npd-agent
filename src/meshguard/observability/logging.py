"""Single-Line Structured JSON Logging Pipeline for Google Cloud Logging.

Structured JSON Logging:
- Zero `print()` statements inside `src/meshguard/`.
- Emits single-line JSON records enriched with `timestamp`, `severity`/`level`,
  `trace_id`, `span_id`, `agent_name`, `event_type`, and PII-scrubbed `payload`.
"""

from __future__ import annotations

import json
import logging
import sys
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from opentelemetry import trace

if TYPE_CHECKING:
    from meshguard.security.pii_redactor import PIIRedactor

_PLACEHOLDER_PROJECT_IDS = frozenset(
    {
        "",
        "your-gcp-project-id",
        "placeholder",
        "example-project",
        "changeme",
    }
)


def _current_trace_and_span_ids() -> tuple[str, str]:
    """Extract active OpenTelemetry hex trace_id and span_id if recording."""
    span = trace.get_current_span()
    ctx = span.get_span_context() if span is not None else None
    if ctx is not None and ctx.is_valid:
        return f"{ctx.trace_id:032x}", f"{ctx.span_id:016x}"
    return "0" * 32, "0" * 16


class CloudStructuredJsonFormatter(logging.Formatter):
    """Formats Python LogRecords into single-line Google Cloud Logging JSON objects."""

    def __init__(self, redactor: PIIRedactor | None = None) -> None:
        super().__init__()
        if redactor is None:
            from meshguard.security.pii_redactor import get_pii_redactor

            redactor = get_pii_redactor()
        self._redactor = redactor

    def format(self, record: logging.LogRecord) -> str:
        from meshguard.config.settings import get_settings

        default_trace_id, default_span_id = _current_trace_and_span_ids()
        trace_id = getattr(record, "trace_id", None) or default_trace_id
        span_id = getattr(record, "span_id", None) or default_span_id
        agent_name = getattr(record, "agent_name", "meshguard_system")
        event_type = getattr(record, "event_type", "application_log")
        raw_payload = getattr(record, "payload", {})

        scrubbed_message = self._redactor.redact_text(record.getMessage())
        scrubbed_payload = self._redactor.redact_payload(raw_payload)

        envelope: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "severity": record.levelname,
            "logger": record.name,
            "trace_id": str(trace_id),
            "span_id": str(span_id),
            "logging.googleapis.com/spanId": str(span_id),
            "agent_name": str(agent_name),
            "event_type": str(event_type),
            "message": scrubbed_message,
            "payload": scrubbed_payload,
        }
        gcp_project = (get_settings().google_cloud_project or "").strip()
        if gcp_project and gcp_project.lower() not in _PLACEHOLDER_PROJECT_IDS:
            envelope["logging.googleapis.com/trace"] = (
                f"projects/{gcp_project}/traces/{trace_id}"
            )
        if record.exc_info:
            envelope["exception"] = self._redactor.redact_text(
                self.formatException(record.exc_info)
            )
        return json.dumps(envelope, separators=(",", ":"), default=str)


def get_structured_logger(name: str = "meshguard") -> logging.Logger:
    """Return a configured single-line structured JSON logger."""
    logger = logging.getLogger(name)
    if not getattr(logger, "_meshguard_configured", False):
        from meshguard.config.settings import get_settings

        settings = get_settings()
        level = getattr(logging, settings.log_level.upper(), logging.INFO)
        logger.setLevel(level)
        handler = logging.StreamHandler(stream=sys.stderr)
        handler.setFormatter(CloudStructuredJsonFormatter())
        logger.addHandler(handler)
        logger.propagate = False
        logger._meshguard_configured = True  # type: ignore[attr-defined]
    return logger


def log_structured_event(
    event_type: str,
    message: str,
    *,
    agent_name: str = "meshguard_coordinator",
    payload: dict[str, Any] | None = None,
    level: int = logging.INFO,
    trace_id: str | None = None,
    span_id: str | None = None,
    logger: logging.Logger | None = None,
) -> None:
    """Emit a PII-scrubbed structured JSON event record."""
    target_logger = logger or get_structured_logger("meshguard")
    extra: dict[str, Any] = {
        "agent_name": agent_name,
        "event_type": event_type,
        "payload": payload or {},
    }
    if trace_id:
        extra["trace_id"] = trace_id
    if span_id:
        extra["span_id"] = span_id
    target_logger.log(level, message, extra=extra)
