"""Studio Runtime Configuration, Google AI Stack Architecture Inspector & Live OTel Metrics Router.

Serves:
- `GET /api/studio/config`: Active 3-tier Gemini 4 routing table and operating profiles.
- `GET /api/studio/architecture`: 5-topic Google AI Stack & ADK AgentOps deep-dive payload.
- `GET /api/studio/metrics`: Live OpenTelemetry metrics snapshot via `get_metrics_snapshot()`
  with a resilient fallback structure.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Response

from meshguard.api.catalog import _load_operating_profiles
from meshguard.api.storage import _resolve_adk_session_uri
from meshguard.config.model_router import describe_routing_table
from meshguard.config.settings import MeshGuardSettings, get_settings

router = APIRouter(tags=["MeshGuard Studio"])


def _get_live_metrics_snapshot(settings: MeshGuardSettings) -> dict[str, Any]:
    """Fetch live OpenTelemetry metrics from `meshguard.observability.metrics` with safe fallback."""
    now_iso = datetime.now(timezone.utc).isoformat()
    try:
        from meshguard.observability.metrics import get_metrics_snapshot

        snapshot = get_metrics_snapshot()
        if isinstance(snapshot, dict):
            return {
                "status": "ok",
                "app_name": "meshguard",
                "source": "opentelemetry",
                "timestamp_utc": now_iso,
                **snapshot,
            }
    except Exception:
        pass

    return {
        "status": "ok",
        "app_name": "meshguard",
        "source": "fallback",
        "timestamp_utc": now_iso,
        "service_name": settings.otel_service_name,
        "llm": {
            "calls": 0,
            "errors": 0,
            "input_tokens": 0,
            "output_tokens": 0,
            "thinking_tokens": 0,
            "total_tokens": 0,
            "estimated_cost_usd": 0.0,
            "total_duration_ms": 0.0,
            "avg_duration_ms": 0.0,
            "max_duration_ms": 0.0,
            "by_model": {},
            "by_agent": {},
        },
        "tools": {
            "calls": 0,
            "errors": 0,
            "matched_intent_calls": 0,
            "total_duration_ms": 0.0,
            "avg_duration_ms": 0.0,
            "by_tool": {},
            "errors_by_code": {},
        },
        "guardrails": {
            "blocks": 0,
            "by_stage": {},
            "by_rule_code": {},
            "by_agent": {},
        },
        "otel_instruments": {},
    }


def _build_studio_architecture_payload(settings: MeshGuardSettings) -> dict[str, Any]:
    """Assemble live Google AI Stack runtime metadata and 5 technical deep-dive topics."""
    session_uri = _resolve_adk_session_uri(settings)
    session_backend = (
        "sqlite_or_cloud_sql"
        if "sqlite" in session_uri or "postgresql" in session_uri
        else "in_memory"
    )
    return {
        "app_name": "meshguard",
        "runtime": {
            "framework": "Google Cloud ADK + Gemini Enterprise (SSE + A2UI)",
            "project": settings.google_cloud_project or "local-adc",
            "vertex_location": settings.google_cloud_location,
            "gemini_enterprise_location": settings.google_cloud_location,
            "session_backend": session_backend,
            "models": {
                "fast": {
                    "model": settings.model_fast,
                    "thinking_level": settings.thinking_level_fast,
                },
                "vision": {
                    "model": settings.model_vision,
                    "thinking_level": settings.thinking_level_vision,
                },
                "reasoning": {
                    "model": settings.model_reasoning,
                    "thinking_level": settings.thinking_level_reasoning,
                },
            },
        },
        "topics": {
            "overview": {
                "id": "overview",
                "badge": "Google Cloud ADK + Gemini Enterprise",
                "title": "End-to-End Multi-Agent NPD Pre-Flight & DFM Gatekeeper",
                "summary": (
                    "MeshGuard NPD unifies a Three.js 3D CAD workbench with an official Google ADK "
                    "hierarchical multi-agent system powered by Gemini Enterprise inside a single IAM-governed "
                    f"Cloud Run ASGI container. A root coordinator ({settings.model_vision}) orchestrates "
                    "three specialist sub-agents over real-time `/run_sse` token + A2UI tool-event streams."
                ),
                "pipeline_steps": [
                    "1. 3D CAD Ingest & Topology Scan — Three.js renders raw STL meshes while `/api/stl/defects` highlights open boundary holes, inverted normals, and 25.4x inch / 1000x meter scale anomalies.",
                    "2. Multimodal Geometry Gatekeeping — `geometry_vision_inspector` executes `inspect_stl_geometry` + 4-view orthographic PNG synthesis and `repair_and_scale_stl` to enforce 1:1 millimeter watertight CAD.",
                    f"3. Deterministic Thermo-Mechanical Triage — `materials_physics_strategist` ({settings.model_reasoning}) invokes `evaluate_material_and_safety_factor` across metals and polymers without hallucinating numbers.",
                    "4. HITL Engineering Change Notice (ECN) — `governed_revision_publisher` pauses at `FunctionTool(require_confirmation=True)` until a human engineer approves SHA-256 signed `Rev_B` release.",
                    "5. Async Knowledge Consolidation — `after_agent_consolidation_callback` persists PII-scrubbed Part-Revision-Material DFM lessons to SQLite WAL & Gemini Enterprise Memory Bank off the critical path.",
                ],
                "stack_components": [
                    {
                        "layer": "ASGI Runtime & Modular API Routers",
                        "tech": "Google ADK get_fast_api_app + FastAPI APIRouter + CSP Security Headers",
                        "module": "src/meshguard/server.py + src/meshguard/api/",
                        "detail": "Mounts `/studio`, modular governed STL/ECN/Metrics routers, `/run_sse` streaming, and `/dev-ui/` trace graph in one container.",
                    },
                    {
                        "layer": "App Compaction & Plugins",
                        "tech": "ADK App + EventsCompactionConfig + LlmEventSummarizer",
                        "module": "src/meshguard/agent.py",
                        "detail": "Configures sliding-window history compaction (interval=3, overlap=1) plus global security and OpenTelemetry audit plugins.",
                    },
                    {
                        "layer": "Hierarchical Multi-Agent Graph",
                        "tech": "ADK LlmAgent Coordinator + 3 Domain Specialists",
                        "module": "src/meshguard/agents/coordinator.py",
                        "detail": "Delegates across `geometry_vision_inspector`, `materials_physics_strategist`, and `governed_revision_publisher`.",
                    },
                    {
                        "layer": "Zero-Secret Cloud Credentials",
                        "tech": "Google Cloud Secret Manager + ADC Fallback",
                        "module": "src/meshguard/security/secrets.py",
                        "detail": "Resolves runtime credentials dynamically via `SecretResolver` with zero hardcoded keys in source or IaC.",
                    },
                ],
                "code_snippet": (
                    "def create_meshguard_app() -> App:\n"
                    "    return App(\n"
                    '        name="meshguard",\n'
                    "        root_agent=build_meshguard_coordinator(),\n"
                    "        plugins=[SecurityGuardrailPlugin(), AuditObservabilityPlugin()],\n"
                    "        events_compaction_config=EventsCompactionConfig(\n"
                    "            compaction_interval=3,\n"
                    "            overlap_size=1,\n"
                    "            summarizer=LlmEventSummarizer(llm=get_fast_model()),\n"
                    "        ),\n"
                    "    )"
                ),
                "demo_talking_points": [
                    "Single-origin Cloud Run deployment serves both the executive 3D Generative Studio (`/studio`) and Google ADK's native developer trace graph (`/dev-ui/`).",
                    "Every engineering number—bounding boxes, section modulus, peak fillet stress, thermal knockdown, and mass—comes strictly from typed Python tools, never LLM guesswork.",
                    "Guided error recovery (`GuidedErrorResponse`) turns CAD defects like 25.4x inch-scale exports or open boundary edges into deterministic self-healing tool loops.",
                ],
            },
            "vision_sizing": {
                "id": "vision_sizing",
                "badge": "Multimodal CAD + Beam Mechanics",
                "title": "3D Mesh Topology, 4-View Vision & Shape-to-Spec Sizing",
                "summary": (
                    "Combines deterministic `trimesh` + `numpy` half-edge topology analysis with "
                    f"4-view orthographic projection sheets inspected by `{settings.model_vision}` "
                    f"(`ThinkingLevel.{settings.thinking_level_vision}`) on Gemini Enterprise to verify CAD defects "
                    "and correlate part geometry directly to realistic vehicle boundary conditions."
                ),
                "pipeline_steps": [
                    "1. Half-Edge Defect Extraction — Welds raw STL vertices and identifies open boundary loops (`u_counts == 1`), non-manifold edges (`u_counts > 2`), and conflicted winding normals.",
                    "2. World-Law Scale Detection — Flags `0.8..15.0` max-extent meshes as `UNIT_SCALE_INCH_ANOMALY` (25.4x) and `<0.8` meshes as `UNIT_SCALE_METER_ANOMALY` (1000x).",
                    "3. 4-View Orthographic Rendering — `render_stl_orthographic_views` generates isometric, front, top, and right projections annotated with physical dimension callouts.",
                    "4. Closed-Form Section Modulus Baseline — Computes `Z = (b * t^2) / 6` over effective lever arm `0.6 * span` plus PA66 / Al-6061 / DP600 reference masses from solid `cm³` volume.",
                    f"5. Gemini Enterprise Vision Synthesis — `{settings.model_vision}` inspects the 4-view PNG + measured `mm` envelope under strict `SpecAdvisorAiOutput` JSON schema with deterministic fallback.",
                ],
                "stack_components": [
                    {
                        "layer": "3D Topology & Pre-Flight Gate",
                        "tech": "trimesh + NumPy Half-Edge Graph",
                        "module": "src/meshguard/tools/inspect_stl_geometry.py",
                        "detail": "Computes watertightness, winding consistency, flange thickness/width estimates, and unit-scale anomalies.",
                    },
                    {
                        "layer": "Multimodal Orthographic Renderer",
                        "tech": "Matplotlib Agg + Pillow 4-View CAD Sheet",
                        "module": "src/meshguard/tools/render_views.py",
                        "detail": "Synthesizes high-contrast engineering projection PNGs for Gemini multimodal visual inspection.",
                    },
                    {
                        "layer": "Deterministic Mesh Remediation",
                        "tech": "1:1 mm Scaling + Hole Filling + Normal Winding",
                        "module": "src/meshguard/tools/repair_and_scale_stl.py",
                        "detail": "Applies exact 25.4x or 1000x coordinate scaling, repairs open boundary loops, and writes governed `outputs/` STL.",
                    },
                    {
                        "layer": "Coupled Thermo-Mechanical Solver",
                        "tech": "Cantilever Bending + Cyclic Fatigue + Thermal Knockdown",
                        "module": "src/meshguard/tools/evaluate_material_safety.py",
                        "detail": "Evaluates `sigma_peak = K_t * (F * L_eff * K_cyclic) / Z` against thermally derated yield strength across candidate alloys/polymers.",
                    },
                ],
                "code_snippet": (
                    "section_mod_mm3 = (width_mm * (wall_mm ** 2)) / 6.0\n"
                    "lever_arm_mm = max(0.60 * span_mm, 12.0)\n"
                    "ai_resp = client.models.generate_content(\n"
                    "    model=settings.model_vision,\n"
                    "    contents=[types.Part.from_bytes(data=png_bytes, mime_type='image/png'), prompt],\n"
                    "    config=types.GenerateContentConfig(\n"
                    "        response_mime_type='application/json',\n"
                    "        response_schema=SpecAdvisorAiOutput,\n"
                    "        thinking_config=types.ThinkingConfig(thinking_level=types.ThinkingLevel.LOW),\n"
                    "    ),\n"
                    ")"
                ),
                "demo_talking_points": [
                    "Uploading any custom `.stl` immediately correlates measured span, critical wall thickness, and solid volume (`cm³`) to SAE under-hood or cabin thermal/load envelopes.",
                    "3D viewport red hole beacons and amber inverted-normal overlays come from exact vertex BFS clustering on the mesh's half-edge incidence matrix.",
                    "If Gemini Enterprise cloud credentials are offline in local air-gapped testing, Spec Advisor seamlessly falls back to closed-form cantilever beam mechanics.",
                ],
            },
            "model_routing": {
                "id": "model_routing",
                "badge": "3-Tier Gemini Enterprise Router",
                "title": "Strategic Gemini Enterprise Model Routing & ThinkingLevel Planner",
                "summary": (
                    "Optimizes latency, token cost, and engineering reasoning depth across three dedicated "
                    f"Gemini Enterprise capability tiers—routing multimodal triage to `{settings.model_vision}` "
                    f"(`{settings.thinking_level_vision}`), deep multi-objective DFM trade-offs to "
                    f"`{settings.model_reasoning}` (`{settings.thinking_level_reasoning}`), and compaction/ECN "
                    f"serialization to `{settings.model_fast}` (`{settings.thinking_level_fast}`)."
                ),
                "pipeline_steps": [
                    f"1. MULTIMODAL_VISION Tier (`{settings.model_vision}`, `{settings.thinking_level_vision}`) — Powers `meshguard_coordinator` and `geometry_vision_inspector` for sub-second routing and 4-view PNG inspection.",
                    f"2. DEEP_REASONING Tier (`{settings.model_reasoning}`, `{settings.thinking_level_reasoning}`) — Powers `materials_physics_strategist` to synthesize coupled stress, thermal ceiling, mass, and wall-thickness trade-offs.",
                    f"3. FAST_HIGH_THROUGHPUT Tier (`{settings.model_fast}`, `{settings.thinking_level_fast}`) — Powers `governed_revision_publisher` and `LlmEventSummarizer` sliding-window event compaction.",
                    "4. Strict Gemini 4 ThinkingConfig Enforcement — `TieredGemini` and `BuiltInPlanner` inject `types.ThinkingConfig(thinking_level=...)` and never emit deprecated integer `thinking_budget` fields.",
                ],
                "stack_components": [
                    {
                        "layer": "Tiered Model & Planner Factory",
                        "tech": "TieredGemini + ADK BuiltInPlanner + ThinkingLevel",
                        "module": "src/meshguard/config/model_router.py",
                        "detail": "Centralizes `ModelTier` resolution, `ThinkingLevel` enum parsing, and auditable `describe_routing_table()` telemetry.",
                    },
                    {
                        "layer": "Multimodal Vision Inspector",
                        "tech": f"{settings.model_vision} ({settings.thinking_level_vision})",
                        "module": "src/meshguard/agents/geometry_vision_inspector.py",
                        "detail": "Executes CAD pre-flight topology checks, orthographic rendering, and deterministic unit-scale/manifold repair.",
                    },
                    {
                        "layer": "Deep Reasoning Strategist",
                        "tech": f"{settings.model_reasoning} ({settings.thinking_level_reasoning})",
                        "module": "src/meshguard/agents/materials_physics_strategist.py",
                        "detail": "Synthesizes multi-material structural safety factors, thermal derating margins, and DFM process constraints.",
                    },
                    {
                        "layer": "Typed Environment Settings",
                        "tech": "Pydantic Settings + Gemini Enterprise Global Endpoint",
                        "module": "src/meshguard/config/settings.py",
                        "detail": "Binds Gemini 4 publisher models on Gemini Enterprise to `location='global'` with per-tier env overrides.",
                    },
                ],
                "code_snippet": (
                    "class TieredGemini(Gemini):\n"
                    '    thinking_level: str = "MEDIUM"\n\n'
                    "    async def generate_content_async(self, llm_request: LlmRequest, stream: bool = False):\n"
                    "        if llm_request.config is None or llm_request.config.thinking_config is None:\n"
                    "            llm_request.config = llm_request.config or types.GenerateContentConfig()\n"
                    "            llm_request.config.thinking_config = types.ThinkingConfig(\n"
                    "                thinking_level=parse_thinking_level(self.thinking_level),\n"
                    "            )\n"
                    "        async with aclosing(super().generate_content_async(llm_request, stream=stream)) as gen:\n"
                    "            async for resp in gen:\n"
                    "                yield resp"
                ),
                "demo_talking_points": [
                    "Every model instantiation emits a structured `model_tier_routed` JSON log event recording tier, model name, `ThinkingLevel`, and Gemini Enterprise location.",
                    "`TieredGemini` subclasses `google.adk.models.Gemini` so even internal ADK `LlmEventSummarizer` compaction calls obey Gemini 4 `ThinkingConfig` invariants.",
                    "Separating fast multimodal triage from deep thermo-mechanical reasoning keeps interactive Studio turn latency snappy while preserving full engineering rigor.",
                ],
            },
            "guardrails": {
                "id": "guardrails",
                "badge": "Zero-Hallucination Defense",
                "title": "3-Stage Callbacks, Self-Eval Physics Verification & DLP Redaction",
                "summary": (
                    "Enforces defense-in-depth across every model turn, tool invocation, log line, and "
                    "catalog write: screening adversarial prompts via Model Armor + regex rules, confining "
                    "all file I/O to governed directories, mathematically auditing cited safety factors, "
                    "and scrubbing PII/VINs before storage."
                ),
                "pipeline_steps": [
                    "1. `before_model_callback` Prompt Shield — Screens user turns with Google Cloud Model Armor (when configured) plus deterministic rules blocking safety-factor overrides, prompt exfiltration, and HITL bypasses.",
                    "2. `before_tool_callback` Path Confinement — Blocks `..` traversal, null bytes, `~` expansion, `/etc/` prefixes, and any path escaping governed `assets/` or `outputs/` roots.",
                    "3. `after_model_callback` Self-Eval Physics Audit — Extracts every safety factor (`SF`) claimed in assistant prose and verifies it within `±0.08` against `state['latest_physics_evaluation']`.",
                    "4. Active Cloud DLP + Regex PII Redaction — Scrubs engineer emails, phone numbers, 17-char ISO-3779 VINs, supplier contract IDs, and API keys across logs, ECN notes, and custom catalog saves.",
                ],
                "stack_components": [
                    {
                        "layer": "3-Callback Guardrail Plugin",
                        "tech": "ADK BasePlugin + Model Armor + Self-Eval SF Audit",
                        "module": "src/meshguard/plugins/security_guardrail_plugin.py",
                        "detail": "Intercepts adversarial prompts, blocks path traversal with `GuidedErrorResponse`, and rewrites hallucinated safety factors.",
                    },
                    {
                        "layer": "Active PII & VIN Redactor",
                        "tech": "Google Cloud DLP v2 + Deterministic Regex Fallback",
                        "module": "src/meshguard/security/pii_redactor.py",
                        "detail": "De-identifies emails, phones, ISO-3779 VINs, `SUP-CNTR-*` contracts, and bearer/API tokens.",
                    },
                    {
                        "layer": "OpenTelemetry Traces & Metrics",
                        "tech": "Single-Line JSON Logger + OTel Spans + /api/studio/metrics",
                        "module": "src/meshguard/observability/metrics.py",
                        "detail": "Emits trace-correlated `trace_id`/`span_id` JSON records and live OTel token/cost/latency metrics with zero `print()` calls.",
                    },
                    {
                        "layer": "API Confinement & CSP Boundary",
                        "tech": "Strict Pydantic v2 (`extra='forbid'`) + `_resolve_confined_file` + CSP",
                        "module": "src/meshguard/api/storage.py",
                        "detail": "Enforces extension allowlists (`.stl`, `.png`, `.json`), 50 MB upload caps, CSP security headers, and directory confinement.",
                    },
                ],
                "code_snippet": (
                    "for claimed in claimed_sfs:\n"
                    "    if not any(abs(claimed - verified_sf) <= self._sf_tolerance for _, verified_sf in verified_pairs):\n"
                    "        hallucinated.append(claimed)\n"
                    "if hallucinated:\n"
                    "    log_structured_event(event_type='physics_hallucination_blocked', ...)\n"
                    "    return LlmResponse(content=types.Content(role='model', parts=[types.Part.from_text(text=corrected_text)]))"
                ),
                "demo_talking_points": [
                    "Even if an adversarial prompt tries to coax an optimistic safety factor, `after_model_callback` cross-checks prose numbers against session tool state (`±0.08`) before rendering.",
                    "Try entering an email or 17-character automotive VIN in a custom part name or ECN sign-off note—`PIIRedactor` scrubs it to `[REDACTED_EMAIL]` / `[REDACTED_VIN]` prior to disk write.",
                    "AST unit tests enforce zero `print()` statements across the entire `src/meshguard/` package so every event is Cloud Logging compliant.",
                ],
            },
            "hitl_memory": {
                "id": "hitl_memory",
                "badge": "HITL ECN + Memory Fabric",
                "title": "Human-in-the-Loop ECN Release & Async Knowledge Fabric",
                "summary": (
                    "Governs irreversible Engineering Change Notice (`Rev_B`) releases behind Google ADK's "
                    "native `adk_request_confirmation` protocol while continuously consolidating PII-scrubbed "
                    "part-revision-material lineage into SQLite WAL and Gemini Enterprise Memory Bank."
                ),
                "pipeline_steps": [
                    "1. Native ADK HITL Pause — `export_approved_ecn_revision` is wrapped in `FunctionTool(..., require_confirmation=True)`, emitting an `adk_request_confirmation` SSE event to the Studio A2UI card.",
                    "2. Engineer Sign-Off & Cryptographic Manifest — Upon human approval, the tool verifies `SF >= 2.0` and watertight 1:1 mm geometry, writing `outputs/{part_id}_Rev_B.stl` + SHA-256 signed ECN JSON.",
                    "3. Persistent Session Continuity — `DatabaseSessionService` / `SqliteSessionService` persists full multi-turn ADK state and HITL resumption tokens across restarts.",
                    "4. Non-Blocking `after_agent_callback` Consolidation — `asyncio.create_task` extracts DFM lessons into `PartRevisionKnowledgeFabric` (SQLite WAL + Gemini Enterprise Memory Bank) with zero turn-latency penalty.",
                ],
                "stack_components": [
                    {
                        "layer": "HITL Revision Publisher Agent",
                        "tech": "ADK FunctionTool(require_confirmation=True)",
                        "module": "src/meshguard/agents/governed_revision_publisher.py",
                        "detail": "Compiles before/after geometry & mass/SF sign-off summaries and pauses execution until human confirmation.",
                    },
                    {
                        "layer": "Cryptographic ECN Exporter",
                        "tech": "SHA-256 STL Digest + PII-Scrubbed Release Manifest",
                        "module": "src/meshguard/tools/export_approved_ecn.py",
                        "detail": "Enforces final release gates (`watertight`, `mm`, `SF >= 2.0`, catalog material) before writing `ECN-*.json`.",
                    },
                    {
                        "layer": "Relational Knowledge Fabric",
                        "tech": "SQLite WAL Lineage + Gemini Enterprise Memory Bank",
                        "module": "src/meshguard/memory/knowledge_fabric.py",
                        "detail": "Stores `parts -> revisions -> dfm_lessons` lineage and syncs consolidated memories via Gemini Enterprise Memory Bank.",
                    },
                    {
                        "layer": "Background Memory Consolidation",
                        "tech": "Asyncio Task + OpenTelemetry Context Propagation",
                        "module": "src/meshguard/memory/async_consolidation.py",
                        "detail": "Runs post-turn DFM lesson synthesis asynchronously under child span `memory.async_consolidation`.",
                    },
                ],
                "code_snippet": (
                    "def build_ecn_export_hitl_tool() -> FunctionTool:\n"
                    '    """Pause irreversible Rev_B ECN release until human engineer sign-off."""\n'
                    "    return FunctionTool(\n"
                    "        export_approved_ecn_revision,\n"
                    "        require_confirmation=True,\n"
                    "    )"
                ),
                "demo_talking_points": [
                    "Uses Google ADK's built-in `FunctionTool(require_confirmation=True)` confirmation handshake over `/run_sse` rather than brittle custom prompt loops.",
                    "Every approved ECN JSON artifact embeds a cryptographic SHA-256 digest of the repaired 1:1 mm STL mesh for downstream PLM auditability.",
                    "Asynchronous consolidation propagates the active OpenTelemetry `trace_id` into background SQLite WAL and Gemini Enterprise Memory Bank writes without slowing the UI.",
                ],
            },
        },
    }


@router.get("/api/studio/config")
async def get_studio_config() -> dict[str, Any]:
    """Return active 3-tier Gemini 4 routing configuration and Studio operating profiles."""
    curr = get_settings()
    profiles, _, _, default_profile = _load_operating_profiles(curr)
    return {
        "app_name": "meshguard",
        "project_id": curr.google_cloud_project,
        "location": curr.google_cloud_location,
        "use_vertexai": curr.google_genai_use_vertexai,
        "models": {
            "fast": {
                "model": curr.model_fast,
                "thinking_level": curr.thinking_level_fast,
            },
            "vision": {
                "model": curr.model_vision,
                "thinking_level": curr.thinking_level_vision,
            },
            "reasoning": {
                "model": curr.model_reasoning,
                "thinking_level": curr.thinking_level_reasoning,
            },
        },
        "routing_matrix": describe_routing_table(curr),
        "operating_profiles": profiles,
        "default_operating_profile": default_profile,
        "dev_ui_path": "/dev-ui/",
    }


@router.get("/api/studio/architecture")
async def get_studio_architecture() -> dict[str, Any]:
    """Return 5-topic Google AI Stack runtime metadata and technical deep-dive payload."""
    curr = get_settings()
    return _build_studio_architecture_payload(curr)


@router.get("/api/studio/metrics")
async def get_studio_metrics(response: Response) -> dict[str, Any]:
    """Return live OpenTelemetry LLM token, cost, latency, tool, and guardrail metrics."""
    curr = get_settings()
    response.headers["Cache-Control"] = "no-store, max-age=0"
    return _get_live_metrics_snapshot(curr)
