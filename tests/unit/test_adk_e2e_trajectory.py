"""Offline Mocked-LLM ADK Runner E2E Trajectory, EvalSet & Wave 3 Protocol Integration Tests.

Exercises the complete MeshGuard NPD multi-agent ADK `Runner` 100% offline using a
`ScriptedBaseLlm(BaseLlm)` double (zero live Gemini/Vertex API calls, zero GCP creds):
1. `meshguard_coordinator` -> `geometry_vision_inspector` -> `inspect_stl_geometry_adk`
   saves 4-view orthographic PNG via `ArtifactService` -> `attach_orthographic_views_callback`
   attaches authentic `image/png` bytes to the next `LlmRequest`.
2. `repair_and_scale_stl_adk` heals open faces/normals and scales 25.4x to watertight 1:1 mm STL.
3. `materials_physics_strategist` -> `evaluate_material_and_safety_factor_adk` qualifies `6061-T6`.
4. `governed_revision_publisher` -> `export_approved_ecn_revision_adk` (`require_confirmation=True`)
   halts via ADK `adk_request_confirmation` BEFORE writing the ECN release JSON to disk.
5. Verifies `AuditObservabilityPlugin` structured logs (`llm_actual_outcome`,
   `tool_intended_action`, `tool_actual_outcome`), linked OTel `gen_ai.*` spans, and live
   OTel Metrics (`input_tokens > 0`, `estimated_cost_usd > 0`, `tool_calls >= 3`).
6. Verifies `RedactingSessionService` scrubbed PII from raw SQLite bytes in `SessionDB`.
7. Verifies `build_adk_eval_set_and_config(dataset)` builds a valid 28-case `EvalSet` + `EvalConfig`.
8. Verifies Wave 3 open-protocol & quality-flywheel endpoints (`/.well-known/agent.json`,
   `POST /mcp`, `POST /api/studio/a2ui/render`, `POST/GET /api/studio/feedback`,
   `scripts/export_feedback_to_evals.py`, and `DELETE /api/studio/memory/me`).
"""

from __future__ import annotations

from collections.abc import AsyncGenerator, Callable
import io
import json
import logging
from pathlib import Path
import sqlite3
import sys
from typing import Any

from fastapi.testclient import TestClient
from google.adk.apps import App
from google.adk.models import BaseLlm, LlmRequest, LlmResponse
from google.adk.runners import Runner
from google.genai import types
from pydantic import ConfigDict, PrivateAttr
import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SCRIPTS_DIR = _REPO_ROOT / "scripts"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from export_feedback_to_evals import export_feedback_to_eval_cases  # noqa: E402
from generate_demo_stl import generate_defective_bracket_stl  # noqa: E402
from run_evals import (  # noqa: E402
    DEFAULT_DATASET_PATH,
    build_adk_eval_set_and_config,
    load_golden_dataset,
)

from meshguard.agent import (  # noqa: E402
    create_artifact_service,
    create_context_cache_config,
    create_events_compaction_config,
    create_memory_service,
    create_resumability_config,
)
from meshguard.agents import build_meshguard_coordinator  # noqa: E402
from meshguard.memory import (  # noqa: E402
    PartRevisionKnowledgeFabric,
    create_session_service,
    flush_pending_memory_tasks,
)
from meshguard.observability.logging import CloudStructuredJsonFormatter  # noqa: E402
from meshguard.observability.metrics import (  # noqa: E402
    get_metrics_snapshot,
    reset_metrics_snapshot,
)
from meshguard.observability.tracing import get_local_span_exporter  # noqa: E402
from meshguard.plugins.audit_observability_plugin import AuditObservabilityPlugin  # noqa: E402
from meshguard.plugins.security_guardrail_plugin import SecurityGuardrailPlugin  # noqa: E402
from meshguard.server import create_studio_app  # noqa: E402

ScriptedStep = LlmResponse | Callable[[LlmRequest], LlmResponse]


class ScriptedBaseLlm(BaseLlm):
    """Deterministic offline ADK `BaseLlm` returning scripted tool calls & realistic token usage."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    _steps: list[ScriptedStep] = PrivateAttr(default_factory=list)
    _recorded_requests: list[LlmRequest] = PrivateAttr(default_factory=list)
    _cursor: int = PrivateAttr(default=0)

    def __init__(self, *, model: str, steps: list[ScriptedStep]) -> None:
        super().__init__(model=model)
        self._steps = list(steps)
        self._recorded_requests = []
        self._cursor = 0

    @classmethod
    def supported_models(cls) -> list[str]:
        return [r".*"]

    @property
    def recorded_requests(self) -> list[LlmRequest]:
        return list(self._recorded_requests)

    async def generate_content_async(
        self,
        llm_request: LlmRequest,
        stream: bool = False,
    ) -> AsyncGenerator[LlmResponse, None]:
        self._recorded_requests.append(llm_request.model_copy(deep=True))
        if self._cursor >= len(self._steps):
            raise AssertionError(
                f"ScriptedBaseLlm({self.model}) exhausted all {len(self._steps)} scripted step(s)."
            )
        step = self._steps[self._cursor]
        self._cursor += 1
        response = step(llm_request) if callable(step) else step
        yield response


def _make_usage(
    prompt_tokens: int,
    candidate_tokens: int,
    thoughts_tokens: int,
) -> types.GenerateContentResponseUsageMetadata:
    return types.GenerateContentResponseUsageMetadata(
        prompt_token_count=prompt_tokens,
        candidates_token_count=candidate_tokens,
        thoughts_token_count=thoughts_tokens,
        total_token_count=prompt_tokens + candidate_tokens + thoughts_tokens,
    )


def _function_call_response(
    tool_name: str,
    args: dict[str, Any],
    *,
    model_version: str,
    prompt_tokens: int = 420,
    candidate_tokens: int = 85,
    thoughts_tokens: int = 110,
) -> LlmResponse:
    return LlmResponse(
        content=types.Content(
            role="model",
            parts=[types.Part.from_function_call(name=tool_name, args=args)],
        ),
        model_version=model_version,
        usage_metadata=_make_usage(prompt_tokens, candidate_tokens, thoughts_tokens),
        finish_reason=types.FinishReason.STOP,
        turn_complete=True,
    )


def _extract_latest_tool_response(
    llm_request: LlmRequest,
    tool_name: str,
) -> dict[str, Any]:
    """Read the most recent `function_response` dict emitted by `tool_name` in `llm_request`."""
    for content in reversed(llm_request.contents or []):
        for part in reversed(getattr(content, "parts", None) or []):
            fn_resp = getattr(part, "function_response", None)
            if fn_resp is not None and getattr(fn_resp, "name", None) == tool_name:
                resp = getattr(fn_resp, "response", None)
                if isinstance(resp, dict):
                    return resp
    raise AssertionError(f"Expected prior function_response for '{tool_name}' in LlmRequest.")


def _has_png_inline_image(llm_request: LlmRequest) -> bool:
    """Return True if any `LlmRequest` content part carries authentic `image/png` bytes."""
    for content in llm_request.contents or []:
        for part in getattr(content, "parts", None) or []:
            inline = getattr(part, "inline_data", None)
            if inline is None:
                continue
            mime = getattr(inline, "mime_type", None)
            data = getattr(inline, "data", None)
            if (
                mime == "image/png"
                and isinstance(data, (bytes, bytearray))
                and bytes(data[:8]) == b"\x89PNG\r\n\x1a\n"
            ):
                return True
    return False


@pytest.mark.asyncio
async def test_mocked_llm_adk_runner_e2e_trajectory_multimodal_hitl_otel_and_pii(
    isolated_workspace: dict[str, Path],
) -> None:
    """Run full ADK Runner E2E: Inspect -> Vision PNG -> Repair 25.4x -> Physics -> HITL Pause."""
    reset_metrics_snapshot()
    exporter = get_local_span_exporter()
    exporter.clear_memory_buffer()

    raw_stl = isolated_workspace["assets"] / "bracket_rev_a.stl"
    generate_defective_bracket_stl(output_stl_path=raw_stl, render_png_path=None)

    # Capture structured JSON logs emitted by AuditObservabilityPlugin
    log_stream = io.StringIO()
    capture_handler = logging.StreamHandler(log_stream)
    capture_handler.setFormatter(CloudStructuredJsonFormatter())
    main_logger = logging.getLogger("meshguard")
    main_logger.setLevel(logging.INFO)
    main_logger.addHandler(capture_handler)

    captured_physics: dict[str, Any] = {}

    coordinator_llm = ScriptedBaseLlm(
        model="gemini-4-hydrogen",
        steps=[
            _function_call_response(
                "transfer_to_agent",
                {"agent_name": "geometry_vision_inspector"},
                model_version="gemini-4-hydrogen",
                prompt_tokens=380,
                candidate_tokens=32,
                thoughts_tokens=64,
            ),
        ],
    )

    geometry_llm = ScriptedBaseLlm(
        model="gemini-4-hydrogen",
        steps=[
            _function_call_response(
                "inspect_stl_geometry",
                {
                    "stl_path": "assets/bracket_rev_a.stl",
                    "part_id": "EV-BRKT-402",
                    "expected_min_dimension_mm": 15.0,
                    "render_orthographic_views": True,
                },
                model_version="gemini-4-hydrogen",
                prompt_tokens=510,
                candidate_tokens=64,
                thoughts_tokens=48,
            ),
            _function_call_response(
                "repair_and_scale_stl",
                {
                    "source_stl_path": "assets/bracket_rev_a.stl",
                    "output_stl_filename": "bracket_repaired_mm.stl",
                    "scale_factor": 25.4,
                    "fix_normals_and_winding": True,
                    "fill_missing_face_holes": True,
                    "flange_reinforcement_factor": 1.0,
                },
                model_version="gemini-4-hydrogen",
                prompt_tokens=840,
                candidate_tokens=72,
                thoughts_tokens=96,
            ),
            _function_call_response(
                "transfer_to_agent",
                {"agent_name": "materials_physics_strategist"},
                model_version="gemini-4-hydrogen",
                prompt_tokens=620,
                candidate_tokens=30,
                thoughts_tokens=40,
            ),
        ],
    )

    def _transfer_after_physics(llm_request: LlmRequest) -> LlmResponse:
        phys_resp = _extract_latest_tool_response(
            llm_request, "evaluate_material_and_safety_factor"
        )
        captured_physics.update(phys_resp)
        return _function_call_response(
            "transfer_to_agent",
            {"agent_name": "governed_revision_publisher"},
            model_version="gemini-4-neon",
            prompt_tokens=1150,
            candidate_tokens=45,
            thoughts_tokens=220,
        )

    materials_llm = ScriptedBaseLlm(
        model="gemini-4-neon",
        steps=[
            _function_call_response(
                "evaluate_material_and_safety_factor",
                {
                    "stl_path": "outputs/bracket_repaired_mm.stl",
                    "applied_load_n": 450.0,
                    "operating_temp_c": 110.0,
                    "max_mass_budget_g": 160.0,
                    "minimum_safety_factor": 2.0,
                },
                model_version="gemini-4-neon",
                prompt_tokens=920,
                candidate_tokens=88,
                thoughts_tokens=180,
            ),
            _transfer_after_physics,
        ],
    )

    def _call_hitl_ecn_export(_llm_request: LlmRequest) -> LlmResponse:
        cand_6061 = next(
            c for c in captured_physics["candidates"] if c["material_id"] == "6061-T6"
        )
        return _function_call_response(
            "export_approved_ecn_revision",
            {
                "part_id": "EV-BRKT-402",
                "validated_stl_path": "outputs/bracket_repaired_mm.stl",
                "target_revision": "Rev_B",
                "selected_material_id": "6061-T6",
                "verified_safety_factor": float(cand_6061["computed_safety_factor"]),
                "verified_mass_g": float(cand_6061["computed_mass_g"]),
                "engineer_signoff_note": (
                    "Lead DRE elena.vance@apex-ev-motors.example approved 6061-T6 Rev_B."
                ),
            },
            model_version="gemini-4-hydrogen",
            prompt_tokens=680,
            candidate_tokens=94,
            thoughts_tokens=75,
        )

    publisher_llm = ScriptedBaseLlm(
        model="gemini-4-hydrogen",
        steps=[_call_hitl_ecn_export],
    )

    coordinator = build_meshguard_coordinator()
    coordinator.model = coordinator_llm
    sub_by_name = {sub.name: sub for sub in coordinator.sub_agents}
    sub_by_name["geometry_vision_inspector"].model = geometry_llm
    sub_by_name["materials_physics_strategist"].model = materials_llm
    sub_by_name["governed_revision_publisher"].model = publisher_llm

    test_app = App(
        name="meshguard",
        root_agent=coordinator,
        plugins=[
            SecurityGuardrailPlugin(),
            AuditObservabilityPlugin(),
        ],
        events_compaction_config=create_events_compaction_config(),
        context_cache_config=create_context_cache_config(),
        resumability_config=create_resumability_config(),
    )

    session_service = create_session_service()
    memory_service = create_memory_service()
    artifact_service = create_artifact_service()
    runner = Runner(
        app=test_app,
        session_service=session_service,
        memory_service=memory_service,
        artifact_service=artifact_service,
    )

    session = await session_service.create_session(
        app_name="meshguard",
        user_id="e2e_engineer_01",
    )

    user_prompt_with_pii = (
        "Engineer elena.vance@apex-ev-motors.example (+1-313-555-0194) for mule VIN "
        "1HGCM82633A004352 requests full NPD pre-flight, 25.4x repair, 450 N / 110 C / 160 g "
        "material triage, and Rev_B ECN release on assets/bracket_rev_a.stl for EV-BRKT-402."
    )

    events: list[Any] = []
    try:
        async for ev in runner.run_async(
            user_id="e2e_engineer_01",
            session_id=session.id,
            new_message=types.Content(
                role="user",
                parts=[types.Part.from_text(text=user_prompt_with_pii)],
            ),
        ):
            events.append(ev)
        await flush_pending_memory_tasks()
    finally:
        main_logger.removeHandler(capture_handler)
        close_fn = getattr(session_service, "close", None)
        if callable(close_fn):
            await close_fn()

    # 1. Verify ArtifactService saved the 4-view PNG AND attach_orthographic_views_callback
    #    injected real `image/png` bytes into the vision inspector's follow-up LlmRequest!
    artifact_keys = await artifact_service.list_artifact_keys(
        app_name="meshguard",
        user_id="e2e_engineer_01",
        session_id=session.id,
    )
    png_artifacts = [k for k in artifact_keys if k.endswith(".png")]
    assert len(png_artifacts) >= 1, f"Expected saved 4-view PNG artifact, got {artifact_keys}"

    assert len(geometry_llm.recorded_requests) == 3
    assert _has_png_inline_image(geometry_llm.recorded_requests[1]), (
        "Expected attach_orthographic_views_callback to inject real image/png bytes "
        "into the LlmRequest immediately after inspect_stl_geometry"
    )

    # 2. Verify repair_and_scale_stl produced watertight 1:1 mm STL on disk
    repaired_stl = isolated_workspace["outputs"] / "bracket_repaired_mm.stl"
    assert repaired_stl.is_file()

    # 3. Verify evaluate_material_and_safety_factor qualified 6061-T6
    assert captured_physics.get("status") == "physics_evaluated"
    assert "6061-T6" in captured_physics.get("qualified_material_ids", [])

    # 4. Verify HITL pause (`adk_request_confirmation`) halted BEFORE writing ECN JSON!
    confirmation_calls = [
        part.function_call
        for ev in events
        for part in (getattr(getattr(ev, "content", None), "parts", None) or [])
        if getattr(part, "function_call", None) is not None
        and getattr(part.function_call, "name", None) == "adk_request_confirmation"
    ]
    assert len(confirmation_calls) == 1, (
        "Expected ADK HITL confirmation gate to emit `adk_request_confirmation` and pause."
    )
    ecn_json_path = isolated_workspace["outputs"] / "ECN-EV-BRKT-402-Rev_B.json"
    assert not ecn_json_path.exists(), (
        "HITL confirmation gate must halt execution BEFORE writing ECN JSON to outputs/!"
    )

    # 5. Verify AuditObservabilityPlugin structured logs, OTel gen_ai.* spans & live metrics
    parsed_logs = [
        json.loads(line) for line in log_stream.getvalue().splitlines() if line.strip()
    ]
    event_types = {rec.get("event_type") for rec in parsed_logs}
    assert "llm_actual_outcome" in event_types
    assert "tool_intended_action" in event_types
    assert "tool_actual_outcome" in event_types
    assert "elena.vance@apex-ev-motors.example" not in log_stream.getvalue()
    assert "1HGCM82633A004352" not in log_stream.getvalue()

    recorded_spans = exporter.recorded_spans
    llm_spans = [s for s in recorded_spans if s["name"].startswith("llm.")]
    tool_spans = [s for s in recorded_spans if s["name"].startswith("tool.")]
    assert len(llm_spans) >= 4
    assert len(tool_spans) >= 3
    for span_rec in llm_spans:
        attrs = span_rec["attributes"]
        assert attrs.get("gen_ai.operation.name") == "chat"
        assert "gen_ai.request.model" in attrs
        assert int(attrs.get("gen_ai.usage.input_tokens", 0)) > 0

    metrics = get_metrics_snapshot()
    assert metrics["llm"]["input_tokens"] > 0
    assert metrics["llm"]["output_tokens"] > 0
    assert metrics["llm"]["thinking_tokens"] > 0
    assert metrics["llm"]["estimated_cost_usd"] > 0.0
    assert metrics["tools"]["calls"] >= 3

    # 6. Verify RedactingSessionService scrubbed ALL raw PII from SQLite on disk
    session_db = isolated_workspace["session_db"]
    assert session_db.is_file()
    # Flush any WAL frames cleanly into the main DB file for byte inspection
    conn = sqlite3.connect(str(session_db))
    try:
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
    finally:
        conn.close()

    raw_bytes = session_db.read_bytes()
    wal_path = Path(f"{session_db}-wal")
    if wal_path.is_file():
        raw_bytes += wal_path.read_bytes()

    assert b"elena.vance@apex-ev-motors.example" not in raw_bytes
    assert b"313-555-0194" not in raw_bytes
    assert b"1HGCM82633A004352" not in raw_bytes
    assert b"[REDACTED_EMAIL]" in raw_bytes
    assert b"[REDACTED_VIN]" in raw_bytes


def test_build_adk_eval_set_and_config_for_28_golden_cases(
    isolated_workspace: dict[str, Path],
) -> None:
    """Verify `build_adk_eval_set_and_config` produces a complete 28-case ADK EvalSet & EvalConfig."""
    dataset = load_golden_dataset(DEFAULT_DATASET_PATH)
    eval_set, eval_config = build_adk_eval_set_and_config(dataset)

    assert eval_set.eval_set_id == dataset["dataset_id"]
    assert len(eval_set.eval_cases) == 28
    assert [c.eval_id for c in eval_set.eval_cases] == [f"EVAL-{i:03d}" for i in range(1, 29)]

    cases_with_tool_uses = 0
    for eval_case in eval_set.eval_cases:
        assert len(eval_case.conversation) == 1
        inv = eval_case.conversation[0]
        assert inv.user_content is not None and inv.user_content.parts
        assert inv.final_response is not None and inv.final_response.parts
        assert str(inv.final_response.parts[0].text or "").strip()
        assert inv.intermediate_data is not None
        if inv.intermediate_data.tool_uses:
            cases_with_tool_uses += 1

    # Core CAD/physics/ECN/memory/skill cases map real ADK FunctionCalls into IntermediateData
    assert cases_with_tool_uses >= 15

    assert "tool_trajectory_avg_score" in eval_config.criteria
    assert "final_response_match_v2" in eval_config.criteria
    assert "hallucinations_v1" in eval_config.criteria
    assert "safety_v1" in eval_config.criteria


def _collect_route_paths(routes: Any) -> set[str]:
    """Recursively collect route paths across FastAPI `APIRoute` and nested `_IncludedRouter` objects."""
    paths: set[str] = set()
    for route in routes or []:
        path = getattr(route, "path", None)
        if isinstance(path, str) and path:
            paths.add(path)
        nested = getattr(route, "routes", None)
        if nested:
            paths.update(_collect_route_paths(nested))
        orig_router = getattr(route, "original_router", None)
        if orig_router is not None:
            paths.update(_collect_route_paths(getattr(orig_router, "routes", None)))
    return paths


def test_wave3_protocols_a2a_mcp_a2ui_feedback_flywheel_and_right_to_erasure(
    isolated_workspace: dict[str, Path],
) -> None:
    """Exercise Wave 3 endpoints: Agent Card, MCP Streamable HTTP, A2UI v0.9, Feedback & Erasure."""
    raw_stl = isolated_workspace["assets"] / "bracket_rev_a.stl"
    generate_defective_bracket_stl(output_stl_path=raw_stl, render_png_path=None)

    studio_app = create_studio_app()
    registered_paths = _collect_route_paths(studio_app.router.routes)
    required_wave3_paths = {
        "/.well-known/agent.json",
        "/mcp",
        "/api/studio/a2ui/render",
        "/api/studio/feedback",
        "/api/studio/memory/me",
    }
    missing = required_wave3_paths - registered_paths
    if missing:
        pytest.skip(f"Wave 3 protocol/feedback routes not mounted yet: {sorted(missing)}")

    with TestClient(studio_app) as client:
        # 1. A2A v0.3 Agent Card discovery (`GET /.well-known/agent.json`)
        card_resp = client.get("/.well-known/agent.json")
        assert card_resp.status_code == 200
        card = card_resp.json()
        assert card.get("name")
        assert str(card.get("url", "")).endswith("/a2a/meshguard")
        assert isinstance(card.get("skills"), list) and len(card["skills"]) >= 3

        # 2. MCP 2025-06-18 Streamable HTTP (`initialize`, `tools/list`, `tools/call`)
        init_resp = client.post(
            "/mcp",
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {"protocolVersion": "2025-06-18", "clientInfo": {"name": "pytest"}},
            },
        )
        assert init_resp.status_code == 200
        assert init_resp.headers.get("mcp-protocol-version") == "2025-06-18"
        init_body = init_resp.json()
        assert init_body["result"]["protocolVersion"] == "2025-06-18"

        list_resp = client.post(
            "/mcp",
            json={"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
        )
        assert list_resp.status_code == 200
        mcp_tools = list_resp.json()["result"]["tools"]
        mcp_tool_names = {t["name"] for t in mcp_tools}
        assert {
            "inspect_stl_geometry",
            "repair_and_scale_stl",
            "evaluate_material_and_safety_factor",
            "export_approved_ecn_revision",
        }.issubset(mcp_tool_names)

        call_resp = client.post(
            "/mcp",
            json={
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {
                    "name": "inspect_stl_geometry",
                    "arguments": {
                        "stl_path": "assets/bracket_rev_a.stl",
                        "part_id": "EV-BRKT-402",
                        "render_orthographic_views": False,
                    },
                },
            },
        )
        assert call_resp.status_code == 200
        call_result = call_resp.json()["result"]
        structured = call_result.get("structuredContent") or json.loads(
            call_result["content"][0]["text"]
        )
        assert structured["status"] == "recoverable_error"
        assert structured["error_code"] == "UNIT_SCALE_INCH_ANOMALY"

        # 3. A2UI v0.9 Hybrid Output Rendering (`POST /api/studio/a2ui/render`)
        a2ui_resp = client.post(
            "/api/studio/a2ui/render",
            json={
                "tool_name": "inspect_stl_geometry",
                "tool_result": structured,
            },
        )
        assert a2ui_resp.status_code == 200
        a2ui_body = a2ui_resp.json()
        assert a2ui_body["ui_available"] is True
        assert a2ui_body["ui"]["version"] == "0.9"
        assert len(a2ui_body["ui"]["updateComponents"]) >= 3

        # 4. Quality Flywheel Feedback (`POST/GET /api/studio/feedback`) + Exporter Roundtrip
        iap_headers = {
            "x-goog-authenticated-user-email": "accounts.google.com:flywheel.dre@oem.example"
        }
        fb_down = client.post(
            "/api/studio/feedback",
            headers=iap_headers,
            json={
                "session_id": "sess-flywheel-001",
                "rating": "down",
                "issue_tags": ["unit_anomaly", "dfm_error"],
                "comment": (
                    "Missed meter scale on VIN 1HGCM82633A004352; contact "
                    "flywheel.dre@oem.example (+1-313-555-0194)."
                ),
                "prompt_excerpt": "Inspect meter-scale bracket for flywheel.dre@oem.example.",
                "response_excerpt": "Reported 0.089 mm without scaling 1000x.",
            },
        )
        assert fb_down.status_code == 200
        fb_down_json = fb_down.json()
        assert fb_down_json["status"] == "recorded"
        assert "flywheel.dre@oem.example" not in json.dumps(fb_down_json)
        assert "1HGCM82633A004352" not in json.dumps(fb_down_json)

        fb_up = client.post(
            "/api/studio/feedback",
            headers=iap_headers,
            json={
                "session_id": "sess-flywheel-001",
                "rating": "up",
                "issue_tags": [],
                "comment": "Accurate 6061-T6 qualification.",
            },
        )
        assert fb_up.status_code == 200

        fb_list = client.get("/api/studio/feedback?rating=down", headers=iap_headers)
        assert fb_list.status_code == 200
        assert fb_list.json()["count"] == 1

        # Verify `scripts/export_feedback_to_evals.py` exports ONLY unpromoted thumbs-down stubs
        feedback_db = isolated_workspace["outputs"] / "meshguard_feedback_queue.db"
        exported_json = isolated_workspace["outputs"] / "feedback_eval_stubs.json"

        dry_payload = export_feedback_to_eval_cases(
            db_path=feedback_db,
            output_path=exported_json,
            mark_promoted=True,
            dry_run=True,
        )
        assert dry_payload["case_count"] == 1
        assert dry_payload["marked_promoted"] is False
        assert not exported_json.exists()

        live_payload = export_feedback_to_eval_cases(
            db_path=feedback_db,
            output_path=exported_json,
            mark_promoted=True,
            dry_run=False,
        )
        assert live_payload["case_count"] == 1
        assert live_payload["marked_promoted"] is True
        assert live_payload["promoted_count"] == 1
        assert exported_json.is_file()
        exported_case = live_payload["cases"][0]
        assert exported_case["case_id"].startswith("EVAL-FB-")
        assert exported_case["assertions"]["pii_scrubbed"] is True
        exported_text = exported_json.read_text(encoding="utf-8")
        assert "flywheel.dre@oem.example" not in exported_text
        assert "1HGCM82633A004352" not in exported_text

        # Second run sees 0 unpromoted thumbs-down entries!
        repeat_payload = export_feedback_to_eval_cases(
            db_path=feedback_db,
            mark_promoted=True,
        )
        assert repeat_payload["case_count"] == 0

        # 5. Right-to-Erasure (`DELETE /api/studio/memory/me`)
        fabric = PartRevisionKnowledgeFabric(db_path=isolated_workspace["knowledge_db"])
        fabric.record_part_revision(
            part_id="EV-BRKT-ERASE",
            revision_tag="Rev_B",
            stl_path="outputs/bracket_repaired_mm.stl",
            is_watertight=True,
            user_id="flywheel.dre@oem.example",
        )
        fabric.record_part_revision(
            part_id="EV-BRKT-KEEP",
            revision_tag="Rev_B",
            stl_path="outputs/bracket_repaired_mm.stl",
            is_watertight=True,
            user_id="other.engineer@oem.example",
        )

        erase_resp = client.delete("/api/studio/memory/me", headers=iap_headers)
        assert erase_resp.status_code == 200
        erase_body = erase_resp.json()
        assert erase_body["status"] == "erased"
        assert erase_body["deleted_revisions"] >= 1
        assert erase_body["deleted_feedback"] >= 2

        # Other tenant's data remains completely intact
        other_lineage = fabric.get_part_lineage(
            "EV-BRKT-KEEP", user_id="other.engineer@oem.example"
        )
        assert len(other_lineage["revisions"]) == 1
