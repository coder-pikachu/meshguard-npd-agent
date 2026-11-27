"""Unit tests for Structured Logging, OpenTelemetry Tracing, AuditObservabilityPlugin, PIIRedactor, SecretResolver, and Zero-Print / Zero-Secret Hygiene."""

from __future__ import annotations

import ast
import io
import json
import logging
import re
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from meshguard.config.settings import get_settings
from meshguard.observability.logging import (
    CloudStructuredJsonFormatter,
    log_structured_event,
)
from meshguard.observability.tracing import get_local_span_exporter, get_tracer
from meshguard.plugins.audit_observability_plugin import AuditObservabilityPlugin
from meshguard.security.pii_redactor import PIIRedactor
from meshguard.security.secrets import SecretResolver


def test_zero_print_calls_and_zero_hardcoded_secrets_in_src() -> None:
    src_root = Path(__file__).resolve().parents[2] / "src" / "meshguard"
    py_files = sorted(src_root.rglob("*.py"))
    assert py_files, "Expected Python modules inside src/meshguard"

    secret_literal_pattern = re.compile(
        r"(?:AIza[0-9A-Za-z_\-]{32,}|sk-[A-Za-z0-9_\-]{24,}|-----BEGIN PRIVATE KEY-----)"
    )

    for py_file in py_files:
        source = py_file.read_text(encoding="utf-8")
        assert not secret_literal_pattern.search(source), (
            f"Hardcoded credential token detected in {py_file}"
        )
        tree = ast.parse(source, filename=str(py_file))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "print"
            ):
                raise AssertionError(f"Forbidden raw print() call found in {py_file}:{node.lineno}")


def test_pii_redactor_regex_and_cloud_dlp_mock(
    isolated_workspace: dict[str, Path],
) -> None:
    redactor = PIIRedactor(enable_cloud_dlp=False)
    sample_payload = {
        "part_id": "EV-BRKT-402",
        "engineer": "Contact chief.eng@oem-motors.com or (248) 555-0142",
        "prototype_vin": "1HGCM82633A004352",
        "po_reference": "PO-AUTO-77410-REV2",
        "api_key": "placeholder-sensitive-value",
        "inline_token": "Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9",
        "verified_safety_factor": 2.47,
    }
    scrubbed = redactor.redact_payload(sample_payload)
    assert scrubbed["part_id"] == "EV-BRKT-402"
    assert scrubbed["verified_safety_factor"] == pytest.approx(2.47)
    assert "[REDACTED_EMAIL]" in scrubbed["engineer"]
    assert "[REDACTED_PHONE]" in scrubbed["engineer"]
    assert scrubbed["prototype_vin"] == "[REDACTED_VIN]"
    assert scrubbed["po_reference"] == "[REDACTED_CONTRACT_ID]"
    assert scrubbed["api_key"] == "[REDACTED_API_KEY]"
    assert "[REDACTED_API_KEY]" in scrubbed["inline_token"]

    # Verify Cloud DLP client path + deterministic regex defense-in-depth
    dlp_calls: list[dict[str, Any]] = []

    class FakeDlpClient:
        def deidentify_content(self, request: dict[str, Any]) -> Any:
            dlp_calls.append(request)
            replaced = request["item"]["value"].replace(
                "alice@supplier.io",
                "[EMAIL_ADDRESS]",
            )
            return SimpleNamespace(item=SimpleNamespace(value=replaced))

    dlp_redactor = PIIRedactor(enable_cloud_dlp=True, gcp_project="meshguard-prod")
    dlp_redactor._dlp_client = FakeDlpClient()
    dlp_out = dlp_redactor.redact_text(
        "Approved by alice@supplier.io on VIN 5YJSA1E26MF123456"
    )
    assert len(dlp_calls) == 1
    assert "alice@supplier.io" not in dlp_out
    assert "5YJSA1E26MF123456" not in dlp_out
    assert "[REDACTED_VIN]" in dlp_out


def test_secret_resolver_secret_manager_and_env_fallback(
    isolated_workspace: dict[str, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    class FakeSecretManagerClient:
        def __init__(self, should_fail: bool = False) -> None:
            self.should_fail = should_fail
            self.requested_names: list[str] = []

        def access_secret_version(self, request: dict[str, str]) -> Any:
            self.requested_names.append(request["name"])
            if self.should_fail:
                raise RuntimeError("Secret Manager unreachable in offline test")
            return SimpleNamespace(
                payload=SimpleNamespace(data=b"  sm-injected-runtime-credential  \n")
            )

    sm_client = FakeSecretManagerClient(should_fail=False)
    resolver = SecretResolver(gcp_project="meshguard-npd-cloud", client=sm_client)
    val = resolver.get_secret("meshguard-gemini-api-key", env_fallback_name="GEMINI_API_KEY")
    assert val == "sm-injected-runtime-credential"
    assert (
        sm_client.requested_names[0]
        == "projects/meshguard-npd-cloud/secrets/meshguard-gemini-api-key/versions/latest"
    )

    # Fallback to environment variable when Secret Manager raises
    monkeypatch.setenv("GEMINI_API_KEY", "env-fallback-runtime-credential")
    failing_resolver = SecretResolver(
        gcp_project="meshguard-npd-cloud",
        client=FakeSecretManagerClient(should_fail=True),
    )
    fallback_val = failing_resolver.get_secret(
        "meshguard-gemini-api-key",
        env_fallback_name="GEMINI_API_KEY",
        required=True,
    )
    assert fallback_val == "env-fallback-runtime-credential"

    auth_status = failing_resolver.configure_genai_environment()
    assert auth_status["configured"] == "true"

    # Missing required secret raises RuntimeError cleanly
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    empty_resolver = SecretResolver(gcp_project="", client=None)
    with pytest.raises(RuntimeError, match="Required credential"):
        empty_resolver.get_secret("missing-secret", env_fallback_name="GEMINI_API_KEY", required=True)

    # Vertex AI ADC mode
    monkeypatch.setenv("GOOGLE_GENAI_USE_VERTEXAI", "true")
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "meshguard-vertex-proj")
    get_settings.cache_clear()
    vertex_status = SecretResolver().configure_genai_environment()
    assert vertex_status["auth_mode"] == "vertex_ai_adc"


@pytest.mark.asyncio
async def test_audit_observability_plugin_emits_intent_vs_outcome_logs_and_linked_otel_spans(
    isolated_workspace: dict[str, Path],
) -> None:
    exporter = get_local_span_exporter()
    exporter.clear_memory_buffer()

    log_stream = io.StringIO()
    test_logger = logging.getLogger("meshguard.test.audit")
    test_logger.setLevel(logging.INFO)
    handler = logging.StreamHandler(log_stream)
    handler.setFormatter(CloudStructuredJsonFormatter())
    test_logger.handlers = [handler]
    test_logger.propagate = False

    # Also attach capture handler to canonical 'meshguard' logger used by plugin
    main_logger = logging.getLogger("meshguard")
    main_logger.setLevel(logging.INFO)
    main_logger.addHandler(handler)

    plugin = AuditObservabilityPlugin()
    fake_agent = SimpleNamespace(name="geometry_vision_inspector")
    shared_state: dict[str, Any] = {}
    agent_ctx = SimpleNamespace(invocation_id="inv-001", state=shared_state)

    inspect_tool = SimpleNamespace(name="inspect_stl_geometry")
    repair_tool = SimpleNamespace(name="repair_and_scale_stl")

    try:
        tracer = get_tracer("test.workflow")
        with tracer.start_as_current_span("workflow.npd_preflight") as root_span:
            expected_trace_id = f"{root_span.get_span_context().trace_id:032x}"
            root_span_id = f"{root_span.get_span_context().span_id:016x}"

            await plugin.before_agent_callback(
                agent=fake_agent,  # type: ignore[arg-type]
                callback_context=agent_ctx,  # type: ignore[arg-type]
            )

            # 1. Recoverable error tool outcome (matched_intent == False)
            tool_ctx_1 = SimpleNamespace(
                invocation_id="inv-001",
                function_call_id="fc-inspect-1",
                agent_name="geometry_vision_inspector",
                state=shared_state,
            )
            await plugin.before_tool_callback(
                tool=inspect_tool,  # type: ignore[arg-type]
                tool_args={
                    "stl_path": "assets/bracket_rev_a_defective.stl",
                    "engineer_email": "reviewer@oem.com",
                },
                tool_context=tool_ctx_1,  # type: ignore[arg-type]
            )
            await plugin.after_tool_callback(
                tool=inspect_tool,  # type: ignore[arg-type]
                tool_args={"stl_path": "assets/bracket_rev_a_defective.stl"},
                tool_context=tool_ctx_1,  # type: ignore[arg-type]
                result={
                    "status": "recoverable_error",
                    "error_code": "UNIT_SCALE_INCH_ANOMALY",
                    "recommended_next_tool": "repair_and_scale_stl",
                },
            )

            # 2. Successful repair tool outcome (matched_intent == True)
            tool_ctx_2 = SimpleNamespace(
                invocation_id="inv-001",
                function_call_id="fc-repair-2",
                agent_name="geometry_vision_inspector",
                state=shared_state,
            )
            await plugin.before_tool_callback(
                tool=repair_tool,  # type: ignore[arg-type]
                tool_args={
                    "source_stl_path": "assets/bracket_rev_a_defective.stl",
                    "scale_factor": 25.4,
                },
                tool_context=tool_ctx_2,  # type: ignore[arg-type]
            )
            await plugin.after_tool_callback(
                tool=repair_tool,  # type: ignore[arg-type]
                tool_args={
                    "source_stl_path": "assets/bracket_rev_a_defective.stl",
                    "scale_factor": 25.4,
                },
                tool_context=tool_ctx_2,  # type: ignore[arg-type]
                result={
                    "status": "repaired_and_normalized",
                    "applied_scale_factor": 25.4,
                    "before_watertight": False,
                    "after_watertight": True,
                    "before_extents_raw": (3.54, 2.36, 1.97),
                    "after_extents_mm": (90.0, 60.0, 50.0),
                    "repaired_volume_mm3": 43850.0,
                },
            )

            log_structured_event(
                event_type="custom_verification",
                message="Check trace propagation for reviewer@oem.com",
                logger=test_logger,
            )

            await plugin.after_agent_callback(
                agent=fake_agent,  # type: ignore[arg-type]
                callback_context=agent_ctx,  # type: ignore[arg-type]
            )
    finally:
        main_logger.removeHandler(handler)

    # Verify canonical state mirroring (errors route to temp: key without clobbering canonical geometry)
    assert shared_state["temp:latest_geometry_error"]["error_code"] == "UNIT_SCALE_INCH_ANOMALY"
    assert shared_state["latest_repair_report"]["after_watertight"] is True
    assert shared_state["latest_repaired_geometry"]["after_watertight"] is True

    # Parse single-line JSON log records
    raw_lines = [line for line in log_stream.getvalue().splitlines() if line.strip()]
    parsed_logs = [json.loads(line) for line in raw_lines]
    assert all(rec["trace_id"] == expected_trace_id for rec in parsed_logs)
    assert "reviewer@oem.com" not in log_stream.getvalue()

    intent_logs = [r for r in parsed_logs if r["event_type"] == "tool_intended_action"]
    outcome_logs = [r for r in parsed_logs if r["event_type"] == "tool_actual_outcome"]
    assert len(intent_logs) == 2
    assert len(outcome_logs) == 2

    assert intent_logs[0]["payload"]["intended_action"]["tool_name"] == "inspect_stl_geometry"
    assert (
        intent_logs[0]["payload"]["intended_action"]["validated_args"]["engineer_email"]
        == "[REDACTED_EMAIL]"
    )
    assert outcome_logs[0]["payload"]["actual_outcome"]["matched_intent"] is False
    assert outcome_logs[0]["payload"]["actual_outcome"]["status"] == "recoverable_error"

    assert outcome_logs[1]["payload"]["actual_outcome"]["matched_intent"] is True
    assert outcome_logs[1]["payload"]["actual_outcome"]["status"] == "repaired_and_normalized"
    assert (
        outcome_logs[1]["payload"]["actual_outcome"]["physical_deltas"]["applied_scale_factor"]
        == 25.4
    )

    # Verify parent-child OTel span hierarchy
    spans_by_name = {s["name"]: s for s in exporter.recorded_spans}
    assert "workflow.npd_preflight" in spans_by_name
    assert "agent.geometry_vision_inspector" in spans_by_name
    assert "tool.inspect_stl_geometry" in spans_by_name
    assert "tool.repair_and_scale_stl" in spans_by_name

    agent_span = spans_by_name["agent.geometry_vision_inspector"]
    inspect_span = spans_by_name["tool.inspect_stl_geometry"]
    repair_span = spans_by_name["tool.repair_and_scale_stl"]

    assert agent_span["parent_span_id"] == root_span_id
    assert inspect_span["parent_span_id"] == agent_span["span_id"]
    assert repair_span["parent_span_id"] == agent_span["span_id"]
    assert isolated_workspace["trace_jsonl"].exists()
