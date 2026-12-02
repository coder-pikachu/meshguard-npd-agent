# MeshGuard NPD — Enterprise Automotive 3D CAD Pre-Flight, DFM Gatekeeping & Physics-Grounded Material Triage Agent

[![Google Cloud ADK](https://img.shields.io/badge/Google_Cloud_ADK-%3E%3D2.7.0-4285F4?logo=googlecloud&logoColor=white)](https://google.github.io/adk-docs/)
[![Gemini Enterprise](https://img.shields.io/badge/Gemini_Enterprise-Gemini_4_Neon_%26_Hydrogen-8AB4F8?logo=google&logoColor=white)](src/meshguard/config/model_router.py)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![Golden Evals](https://img.shields.io/badge/Golden_Dataset-28%2F28_Passing-10B981)](tests/evals/golden_dataset.json)
[![Pytest Suite](https://img.shields.io/badge/Pytest-95%2F95_Passing-10B981)](tests/)
[![Architecture](https://img.shields.io/badge/AgentOps-95%2F95_Rubric_Verified-6366F1)](AGENTS.md)
[![Demo Video](https://img.shields.io/badge/YouTube-Architecture_%26_Live_Demo-FF0000?logo=youtube&logoColor=white)](https://youtu.be/sHGEptOcCm0)

**MeshGuard NPD** is a production-grade Enterprise Multi-Agent Platform built on **Google Cloud Agent Development Kit (`google-adk>=2.7.0`)** and **Gemini Enterprise (`gemini-4-neon` & `gemini-4-hydrogen`)** that automates **Automotive New Product Development (NPD)** 3D CAD (`STL`) pre-flight gatekeeping, `1:1 mm` coordinate normalization, true multimodal 4-view orthographic ADK artifact inspection, deterministic cantilever stress & Design-for-Manufacturing (DFM) material qualification, and Human-in-the-Loop (HITL) Engineering Change Notice (ECN) release—complete with **MeshGuard 3D Generative Studio** (`src/meshguard/server.py` + `src/meshguard/api/` + `src/meshguard/ui/`), progressive-disclosure **ADK `SkillToolset` (`skills/`)**, **MCP `2025-06-18` Streamable HTTP & `stdio`**, **A2A v0.3 Agent Card (`/.well-known/agent.json`)**, and **A2UI v0.9 Hybrid Output** cards hosted on **Google Cloud Run**.

---

## Architecture & Live Demo Video

[![MeshGuard NPD — Technical Architecture & Live Demo](https://img.youtube.com/vi/sHGEptOcCm0/maxresdefault.jpg)](https://youtu.be/sHGEptOcCm0)

> **Watch the 6-Minute Technical Architecture & Live Demo Walkthrough on YouTube:** [https://youtu.be/sHGEptOcCm0](https://youtu.be/sHGEptOcCm0)
>
> Demonstrates the live 4-agent Google Cloud ADK pipeline inside MeshGuard 3D Generative Studio—covering `1:1 mm` CAD pre-flight inspection, 4-view multimodal artifact vision, deterministic cantilever stress & thermal DFM triage, HITL ECN sign-off, defense-in-depth guardrails, 3-pillar Cloud Observability, and Terraform Cloud Run deployment.

---

## 1. Problem & Solution Statement

### The Problem
In automotive EV powertrain, ADAS sensor mounting, and chassis programs, Design Release Engineers (DREs) lose days of prototype lead time when Tier-1/Tier-2 supplier CAD drops (`STL` meshes) enter DFM review with silent geometry and material defects:
1. **25.4× Inch & 1000× Meter Coordinate Anomalies:** Supplier exports saved in inches (`3.52 × 1.60 × 2.56 in`) or meters (`0.044 × 0.014 × 0.047 m`) are misinterpreted as millimeters instead of `89.41 × 40.64 × 65.02 mm`, invalidating packaging clearances and mass rollups.
2. **Non-Manifold Mesh Topology:** Missing triangle facets (open boundary holes) and inverted face normals break downstream FEA meshing, 5-axis CNC toolpaths, and injection-molding flow checks.
3. **LLM Physics Hallucination Risk:** Generic chat assistants guess structural safety factors, thermal limits, and part masses instead of computing closed-form mechanics from verified mesh geometry.
4. **Ungoverned ECN Releases & Sensitive Data Exposure:** Releasing a `Rev_B` engineering change without human sign-off—or leaking prototype `VIN`s, supplier contract IDs, and DRE contact PII into session DBs, logs, and long-term memory—violates automotive quality and compliance gates.

### The Solution: MeshGuard NPD + 3D Generative Studio
MeshGuard NPD pairs a **hierarchical 4-agent Google Cloud ADK architecture** with **non-blocking deterministic computational geometry (`trimesh` + `manifold3d` + `numpy`)**, **ADK `ArtifactService` 4-view orthographic multimodal vision**, **5 lazy-loaded `SKILL.md` playbooks**, and **MeshGuard 3D Generative Studio**:
- **Strategic Gemini Enterprise Model Routing (`location="global"` + regional `MESHGUARD_MEMORY_BANK_LOCATION`):**
  - **`gemini-4-neon` (`thinking_level=MEDIUM`):** Powers `materials_physics_strategist` for multi-constraint thermo-mechanical cantilever trade-off synthesis across 5 automotive alloys and polymers.
  - **`gemini-4-hydrogen` (`thinking_level=MEDIUM`):** Powers `meshguard_coordinator` planning/delegation (`get_coordinator_model`) and `governed_revision_publisher` ECN formatting (`get_fast_model`).
  - **`gemini-4-hydrogen` (`thinking_level=LOW`):** Powers `geometry_vision_inspector` multimodal 4-view inspection (`get_vision_model`) and high-throughput `EngineeringEventSummarizer` sliding-window compaction (`get_compaction_model`).
- **Zero Hallucinated Physics & Material-Attributed Self-Eval:** Every dimension, volume, mass, cantilever bending stress ($\sigma_{\text{peak}}$), and thermal-derated yield safety factor ($SF$) is computed deterministically in **1:1 millimeter (`mm`, `N`, `MPa`, `g`, `°C`)** tools, cross-checked post-model for material-attributed `(material_id, SF, stress, mass)` fidelity, and authoritatively enforced inside `export_approved_ecn_revision`.
- **Open Standards Interoperability:** Exposes governed **MCP `2025-06-18`** (`POST /mcp` & `stdio` with `inputSchema`, `outputSchema`, behavior annotations, HITL gate, and client SHA-256 schema pinning), **A2A v0.3 Agent Card** (`GET /.well-known/agent.json`), and `jsonschema`-validated **A2UI v0.9 Hybrid Output** (`POST /api/studio/a2ui/render`).

---

## 2. Multi-Agent Architecture & Data Flow

```mermaid
flowchart TB
    Engineer["Automotive NPD Release Engineer<br/>(MeshGuard 3D Generative Studio / ADK Dev UI / MCP / A2A Clients)"]

    subgraph StudioServer["Modular ADK + 3D Studio Server (server.py + src/meshguard/api/*.py)"]
        Viewport["Three.js WebGL 3D STL Viewport + 9-Part Catalog + Drag-Drop Upload"]
        Protocols["A2UI v0.9 Templates + MCP /mcp + A2A /.well-known/agent.json + Feedback Queue"]
    end

    subgraph AppRuntime["Google Cloud ADK App (src/meshguard/agent.py)"]
        direction TB
        Compaction["EngineeringEventSummarizer (5-Mat Lossless, interval=3, token_threshold=12000)<br/>+ ContextCacheConfig + ResumabilityConfig(is_resumable=True)"]
        SecPlugin["SecurityGuardrailPlugin (BasePlugin)<br/>Model Armor + Direct/Indirect Injection + Path Sandbox + Output PII + Material-Attributed SF/Stress/Mass Self-Eval"]
        ObsPlugin["AuditObservabilityPlugin (BasePlugin)<br/>LLM/Tool Intent-vs-Outcome Logs + OTel gen_ai.* Spans + OTel Metrics Pillar 3"]

        Coord["meshguard_coordinator<br/>(gemini-4-hydrogen MEDIUM + PreloadMemoryTool + SkillToolset)"]

        Inspector["geometry_vision_inspector<br/>(gemini-4-hydrogen LOW + LoadArtifactsTool + 4-View PNG Callback + Scoped Skills)"]
        Strategist["materials_physics_strategist<br/>(gemini-4-neon MEDIUM + PreloadMemoryTool + Scoped Skills)"]
        Publisher["governed_revision_publisher<br/>(gemini-4-hydrogen MEDIUM + Scoped ECN Skill)"]

        Coord -->|"Phase 1: CAD Audit, Repair & Flange Reinforcement"| Inspector
        Coord -->|"Phase 2: Thermo-Mechanical Triage & Recall"| Strategist
        Coord -->|"Phase 3: HITL Brief & Governed ECN Sign-Off"| Publisher
    end

    subgraph Tools["Deterministic 1:1 mm Engineering Tools & ADK Artifacts (src/meshguard/tools/)"]
        T1["inspect_stl_geometry (+ save_artifact 4-View PNG)"]
        T2["repair_and_scale_stl & reinforce_stl_flange (scale_factor=1.0 safe default)"]
        T3["evaluate_material_and_safety_factor (Cantilever Bending, Thermal Derating & Mass)"]
        T4["prepare_hitl_ecn_brief & export_approved_ecn_revision (HITL + State Cross-Check + SHA-256)"]
        T5["recall_part_dfm_history (Multi-Tenant SQLite Ranked + Vertex Memory Bank search_memory)"]
    end

    subgraph DataAndCloud["Persistence, Security & 3-Pillar Observability Plane"]
        Redactor["PIIRedactor (Cloud DLP + Regex + HMAC Pseudonymization) + SecretResolver"]
        SessionDB[("RedactingSessionService -> DatabaseSessionService / SqliteSessionService<br/>(SQLite Local / Cloud SQL PG15 + TTL)")]
        FabricDB[("PartRevisionKnowledgeFabric (ADD/UPDATE/INVALIDATE/NOOP)<br/>(Vertex AI Memory Bank enable_consolidation=True + SQLite WAL)")]
        Telemetry["Cloud Logging (trace/spanId) + Cloud Trace (GCP/ADC OTLP) + Cloud Monitoring Metrics"]
    end

    Engineer <--> StudioServer <-->|"/run_sse + /apps/meshguard + /dev-ui"| AppRuntime
    Inspector --> T1 & T2 & T5
    Strategist --> T3 & T5
    Publisher -->|"Halts for adk_request_confirmation"| T4

    ObsPlugin --> Redactor --> Telemetry
    Coord -.->|"after_agent_callback: state_hash NOOP + asyncio.create_task()"| Redactor
    Redactor --> SessionDB & FabricDB
```

---

## 3. Real-World Automotive & CNC 3D STL Catalog (`9` Parts)

MeshGuard NPD ships with a **25,193-triangle boolean CSG sculpted EV E-Axle Inverter & NVH Isolator Bracket** (`scripts/generate_demo_stl.py`) plus **8 real-world MIT-licensed automotive & CNC `.stl` models** (`data/real_world_stl_catalog.json` + `make fetch-stls`):

| Asset ID | File (`assets/`) | Engineering Domain | Native Pre-Flight Behavior |
| :--- | :--- | :--- | :--- |
| `EV-BRKT-402-SYNTH` | `bracket_rev_a.stl` | EV E-Axle Inverter & NVH Isolator Bracket (`25,193` faces) | Intentional `25.4×` inch export + missing facet hole + inverted normal |
| `COMMA-C3X-MNT-8DEG` | `c3x_mount_8deg.stl` | Comma 3X Automotive ADAS Windshield Cantilever Mount | Production `1:1 mm` (`64.6 × 13.3 × 24.7 mm`) |
| `COMMA-FOUR-MNT` | `four_mount.stl` | Comma Four Quick-Release Windshield Bracket | Production `1:1 mm` automotive cabin mount |
| `COMMA-C2-INJ-MOLD` | `c2_injection_molded_mount.stl` | Comma Two High-Volume Injection-Molded Bracket | Polymer rib & draft DFM benchmark |
| `HYUNDAI-GIRAFFE-ADAS` | `hyundai_giraffe_enclosure.stl` | Hyundai LKAS/SCC ADAS Camera-Radar Harness Housing | OEM electronics enclosure packaging |
| `RAM-HARNESS-CAP` | `ram_harness_connector_cap.stl` | RAM Truck ADAS Wiring Harness Connector Cap | Heavy-duty truck retention cap |
| `ADI-ADIS16480-IMU` | `adis16480_imu_housing.stl` | Analog Devices ADIS16480 10-DOF Autonomous IMU Chassis | Authentic `1000×` **meter-scale** CAD export (`0.044 × 0.014 × 0.047 m`) |
| `SW-CNC-DATUM-BLOCK` | `solidworks_featuretype_datum.stl` | SolidWorks 5-Axis CNC Datum, Boss & Counterbore Block | Authentic `25.4×` **inch-scale** SolidWorks export (`5.0 × 2.5 × 1.375 in`) |
| `SUPPLIER-BUSTED-CAD` | `busted_supplier_export.stl` | Defective Non-Manifold Supplier CAD Export Benchmark | Broken multi-shell non-watertight stress test |

---

## 4. Quickstart: Local Studio, Cloud Run Proxy & CLI Walkthrough

### Option A: Launch MeshGuard 3D Generative Studio Locally
```bash
# 1. Provision environment & pull real-world STL catalog
make setup
make demo-asset && make fetch-stls

# 2. Configure Gemini Enterprise (Gemini 4) or GEMINI_API_KEY in .env
cp .env.example .env

# 3. Start unified 3D Generative Studio + ADK Trace UI + MCP/A2A/A2UI on http://127.0.0.1:8080/studio
make studio
```

### Option B: Deploy & Connect to Hosted Google Cloud Run Service (`IAM-Authenticated`)
Deploy `meshguard-npd-studio` to your configured Google Cloud project (`export GOOGLE_CLOUD_PROJECT=<your-gcp-project-id>`) with `--no-allow-unauthenticated --no-cpu-throttling --session-affinity` and access it locally via authenticated OIDC proxy:
```bash
# Build image (all 9 STLs + skills/) via Cloud Build and deploy to Cloud Run
export GOOGLE_CLOUD_PROJECT=<your-gcp-project-id>
make deploy-cloud-run

# Open authenticated local tunnel -> http://127.0.0.1:8080/studio (auto-falls back to :8081 if busy)
make proxy-cloud-run
```

### Option C: Offline Walkthrough, Pytest (`95/95`), 28-Case Golden Evals & Static Gates
```bash
make demo                                       # 6-stage deterministic terminal NPD walkthrough
make test                                       # 95/95 pytest (unit, Studio API, Mocked-LLM ADK E2E trajectory & 28 golden evals)
make eval                                       # 28/28 Golden Dataset CLI regression scorecard
make lint && make secret-scan && make tf-check  # Zero-print() AST gate, 0-leak scan & 5-module Terraform HCL policy validator
```

---

## 5. Enterprise AgentOps Architecture Index

Every production AgentOps capability is isolated in dedicated modules and verified by automated tests:

| Layer | Capability | Exact Repository File(s) | Key Implementation & Test Verification |
| :--- | :--- | :--- | :--- |
| **Tool & Interface Design** | **Comprehensive Tool Docstrings** | `src/meshguard/tools/*.py`<br/>`src/meshguard/memory/knowledge_fabric.py`<br/>`src/meshguard/agents/governed_revision_publisher.py` | Full Google-style docstrings with physical units (`mm`, `N`, `MPa`, `g`, `°C`), explicit return keys, worked examples, and zero internal `tool_context` leakage (`tests/unit/test_tools_geometry_physics.py`). |
| | **Descriptive Naming & Granularity** | `src/meshguard/tools/__init__.py`<br/>`src/meshguard/tools/reinforce_stl_flange.py` | Specific single-responsibility verbs & nouns: `inspect_stl_geometry`, `repair_and_scale_stl` (safe default `scale_factor=1.0`), `reinforce_stl_flange`, `evaluate_material_and_safety_factor`, `prepare_hitl_ecn_brief`, `export_approved_ecn_revision`, `recall_part_dfm_history`, with non-blocking `asyncio.to_thread` `*_adk` wrappers. |
| | **Explicit JSON Schemas** | `src/meshguard/schemas/domain.py`<br/>`src/meshguard/schemas/errors.py`<br/>`src/meshguard/schemas/state_keys.py` | Strict Pydantic v2 (`extra="forbid"`) **AND** `Annotated[..., Field(...)]` + `MaterialIdLiteral` exposed directly in ADK `FunctionTool._get_declaration().parameters_json_schema`, plus canonical `temp:`/`user:`/`app:` state key contracts. |
| | **Guided Error Handling** | `src/meshguard/schemas/errors.py`<br/>`src/meshguard/tools/*.py` | `GuidedErrorResponse` (`recoverable_error`/`policy_blocked`, `error_code`, `diagnosis`, `recommended_next_tool`, `suggested_parameters`) across all tools including corrupt/empty STLs, `NON_IDEMPOTENT_INPLACE_MUTATION`, `ECN_PHYSICS_STATE_MISMATCH`, and `ECN_REVISION_ALREADY_RELEASED` (`EVAL-001..008`, `EVAL-013`, `EVAL-028`). |
| **Context & Memory** | **Robust System Instructions & ADK Skills** | `src/meshguard/prompts/constitution.py`<br/>`src/meshguard/skills_loader.py`<br/>`skills/*/SKILL.md` | Lean, rationale-backed constitutions with few-shot examples + 5 versioned `SKILL.md` skills & L3 `references/*.md` loaded lazily via ADK `SkillToolset(SkillDiscoveryMode.LAZY)` (`368`-token L1 co-loaded budget, `100%` trigger/anti-trigger accuracy — `EVAL-018..023`). |
| | **History Compaction & Caching** | `src/meshguard/memory/compaction.py`<br/>`src/meshguard/agent.py` | `EngineeringEventSummarizer` (`_MAX_TOOL_CONTENT_CHARS=12000` + automotive DFM prompt) preserves all 5 materials untruncated (`EVAL-017`), wired with `token_threshold=12000`, `ContextCacheConfig`, and `ResumabilityConfig(is_resumable=True)` (`tests/unit/test_memory_and_compaction.py`). |
| | **Persistent Session State & Knowledge Fabric** | `src/meshguard/memory/session_store.py`<br/>`src/meshguard/memory/knowledge_fabric.py`<br/>`src/meshguard/agent.py` | `RedactingSessionService` scrubs PII prior to SQLite / Cloud SQL PG15 persistence (`inject_db_password`, TTL); `PartRevisionKnowledgeFabric` provides multi-tenant HMAC `user_id` isolation, bidirectional `VertexAiMemoryBankService` (`enable_consolidation=True` + `search_memory`), ranked cross-part recall, `PreloadMemoryTool`, and `DELETE /api/studio/memory/me` right-to-erasure (`EVAL-014..016`). |
| | **Async Memory Consolidation** | `src/meshguard/memory/async_consolidation.py`<br/>`src/meshguard/server.py` | Non-blocking `asyncio.create_task(...)` with `state_hash` `NOOP` watermark, `ADD`/`UPDATE`/`INVALIDATE` conflict superseding, memory-poisoning screening (`EVAL-025`), structured error done-callback, exponential retry, Cloud Run `--no-cpu-throttling`, and FastAPI `lifespan` `flush_pending_memory_tasks()`. |
| **Orchestration & Logic** | **Multi-Agent Patterns & Real Multimodal Vision** | `src/meshguard/agents/coordinator.py`<br/>`src/meshguard/agents/geometry_vision_inspector.py`<br/>`src/meshguard/agents/materials_physics_strategist.py`<br/>`src/meshguard/agents/governed_revision_publisher.py` | Hierarchical 4-agent ADK Coordinator with lazy PEP 562 initialization; `geometry_vision_inspector` saves 4-view PNGs to `ArtifactService` (`save_artifact`) and injects actual `image/png` bytes into `LlmRequest` via `attach_orthographic_views_callback` + `LoadArtifactsTool` (`tests/unit/test_adk_e2e_trajectory.py`). |
| | **Strategic Model Routing** | `src/meshguard/config/model_router.py`<br/>`src/meshguard/config/settings.py` | Centralized `TieredGemini` + `BuiltInPlanner` router: `gemini-4-neon` (`MEDIUM`) for physics strategist, `gemini-4-hydrogen` (`MEDIUM`) for coordinator planning & ECN governance, `gemini-4-hydrogen` (`LOW`) for 4-view vision & event compaction. |
| | **Guardrails & Policy Plugins** | `src/meshguard/plugins/security_guardrail_plugin.py` | Runner-level `SecurityGuardrailPlugin` with logged Model Armor hook (`sanitize_user_prompt` + `sanitize_model_response`), direct + indirect (`function_response`) injection defense (`EVAL-024`), symlink-safe path confinement, `after_tool_callback` HTML/PII sanitization, `check_output_pii`, and material-attributed `(material_id, SF, stress, mass)` + no-tool SF self-eval (`EVAL-009..011`, `EVAL-026..027`). |
| | **Human-in-the-Loop Hooks** | `src/meshguard/agents/governed_revision_publisher.py`<br/>`src/meshguard/tools/export_approved_ecn.py`<br/>`src/meshguard/ui/studio.js` | Deterministic `prepare_hitl_ecn_brief` tool + `FunctionTool(export_approved_ecn_revision_adk, require_confirmation=True)` enforcing authoritative physics state cross-check & revision immutability (`EVAL-012`, `EVAL-028`, `test_adk_e2e_trajectory.py`). |
| **Open Protocols & Studio** | **MCP, A2A, A2UI v0.9 & Feedback Flywheel** | `src/meshguard/mcp/cad_physics_server.py`<br/>`src/meshguard/mcp/client_factory.py`<br/>`src/meshguard/agent.json`<br/>`src/meshguard/api/a2ui_templates.py`<br/>`src/meshguard/api/feedback.py`<br/>`scripts/export_feedback_to_evals.py` | MCP `2025-06-18` Streamable HTTP (`POST /mcp`) & `stdio` server + client SHA-256 pinning/shadowing guard; A2A v0.3 Agent Card (`GET /.well-known/agent.json`); `jsonschema`-validated A2UI v0.9 Hybrid Output (`POST /api/studio/a2ui/render`); Studio thumbs up/down + issue tags (`POST/GET /api/studio/feedback`) exporting to golden evals. |
| **Observability & Tracing** | **3-Pillar Observability (Logs, Traces, Metrics)** | `src/meshguard/observability/logging.py`<br/>`src/meshguard/observability/tracing.py`<br/>`src/meshguard/observability/metrics.py`<br/>`src/meshguard/plugins/audit_observability_plugin.py` | Cloud Logging single-line JSON with `logging.googleapis.com/trace` & `spanId`; bounded `deque(maxlen=500)` OTel tracing + `CloudTraceSpanExporter` / ADC-authenticated Google OTLP; **OTel Pillar 3 Metrics** (`gen_ai.client.token.usage`, `meshguard.estimated_cost_usd`, `GET /api/studio/metrics`); paired LLM & tool intent-vs-outcome logging with `gen_ai.*` conventions (`tests/unit/test_observability_and_security.py`, `test_adk_e2e_trajectory.py`). |
| | **PII Redaction & Tenant Pseudonymization** | `src/meshguard/security/pii_redactor.py` | `PIIRedactor` (`google-cloud-dlp` + regex for emails, US/intl phones, ISO VINs, supplier contracts, API/GitHub/AWS/PEM secrets + HMAC `pseudonymize_user_id`) active across logs, traces, SessionDB, Knowledge Fabric, Feedback Queue, and ECN manifests (`EVAL-012`, `EVAL-016`). |
| **Infrastructure & CI/CD** | **Golden Eval & E2E Trajectory Suites** | `tests/evals/golden_dataset.json`<br/>`tests/evals/test_golden_evals.py`<br/>`tests/unit/test_adk_e2e_trajectory.py`<br/>`scripts/run_evals.py` | 28-case Golden Dataset + offline `ScriptedBaseLlm` ADK `Runner` E2E trajectory suite + live ADK `AgentEvaluator` (`EvalConfig`, `IntermediateData`, `num_runs=3` `pass^k`). |
| | **Infrastructure as Code & SDLC Harness** | `infra/terraform/*.tf` (`main`, `monitoring`, `variables`, `outputs`, `versions`)<br/>`Dockerfile`, `Makefile`, `.pre-commit-config.yaml`<br/>`.github/workflows/{ci,deploy-cloud-run}.yml`<br/>`.github/{CODEOWNERS,PULL_REQUEST_TEMPLATE.md}` | Terraform HCL (Cloud Run v2 `cpu_idle=false`, `GOOGLE_CLOUD_LOCATION=global`, Cloud SQL IAM `google_sql_user`, GCS Artifacts, Secret Manager shells, Model Armor IAM, Operational + Quality Cloud Monitoring dashboards & alerts) + clean-clone CI (`ruff`, `T20`, `mypy`, `pytest --cov`, `28` golden evals) + Canary WIF CD (`--no-traffic --tag=canary` -> OIDC check -> promote). |
| | **Secure Secret Management** | `src/meshguard/security/secrets.py`<br/>`.env.example` | `SecretResolver` fetches runtime credentials from Google Cloud Secret Manager with ADC/env fallback; zero hardcoded keys or private project IDs verified by `make secret-scan`. |

---

## 6. Repository Structure (Root-Level Layout)

```text
meshguard-npd-agent/
├── AGENTS.md                                  # Workspace invariants, developer commands & Skills Catalog Router
├── README.md                                  # Architecture, 3D Studio guide, Open Protocols & AgentOps Index
├── pyproject.toml                             # Python >=3.11 + google-adk>=2.7.0 + cloud/eval/protocol deps + Ruff/Mypy
├── .pre-commit-config.yaml                    # Local ruff, T20 zero-print, mypy, secret-scan & tf-check hooks
├── .env.example                               # Documented environment template (zero secrets)
├── Dockerfile & .dockerignore                 # Hardened multi-stage uv + non-root (UID 10001) image with skills/ & assets/
├── Makefile                                   # setup, demo-asset, fetch-stls, studio, demo, web, test, eval, lint, secret-scan, tf-check
├── skills/                                    # 5 ADK SkillToolset progressive-disclosure SKILL.md bundles + references/
│   ├── inspecting-stl-topology/
│   ├── healing-non-manifold-meshes/
│   ├── qualifying-automotive-polymers/
│   ├── qualifying-automotive-metals/
│   └── publishing-governed-ecn/
├── data/
│   ├── materials_knowledge_fabric.json        # Calibrated alloys/polymers & DFM wall/thermal rules
│   ├── operating_profiles.json                # Domain-agnostic Operating Condition profiles
│   └── real_world_stl_catalog.json            # 9 reference STL models
├── scripts/
│   ├── generate_demo_stl.py                   # 25k-face manifold3d boolean CSG EV bracket + crease 4-view PNG
│   ├── fetch_real_world_stls.py               # Pulls 8 MIT real-world automotive & CNC STL models into assets/
│   ├── deploy_cloud_run.sh                    # Cloud Build + IAM-governed (--no-allow-unauthenticated --no-cpu-throttling) deploy
│   ├── start_cloud_run_proxy.sh               # Local authenticated gcloud OIDC proxy launcher (:8080/:8081)
│   ├── run_demo_walkthrough.py                # 6-stage deterministic terminal NPD walkthrough
│   ├── run_evals.py                           # 28-case Golden Dataset CLI harness (deterministic + adk-live pass^k)
│   └── export_feedback_to_evals.py            # Production feedback queue -> golden dataset flywheel exporter
├── src/meshguard/
│   ├── agent.py                               # ADK App (EngineeringEventSummarizer, ContextCache, Resumability, Plugins)
│   ├── agent.json                             # Formal A2A v0.3 Agent Card (served at /.well-known/agent.json)
│   ├── skills_loader.py                       # Lazy ADK SkillToolset loader & L1 trigger/anti-trigger router
│   ├── server.py                              # Lean ASGI factory (<350 LOC) with lifespan flush & CSP security headers
│   ├── api/                                   # Modular FastAPI routers (storage, catalog, defects, spec_advisor, executions, architecture, auth, feedback, a2ui_templates)
│   ├── mcp/                                   # MCP 2025-06-18 Streamable HTTP & stdio server + SHA-256 pinned client factory
│   ├── ui/                                    # Material 3 + Three.js WebGL 3D Viewport + A2UI v0.9 + Feedback Bar
│   ├── config/                                # MeshGuardSettings + Gemini 4 Model & ThinkingLevel Router
│   ├── prompts/                               # Lean rationale-backed constitutions + few-shot scenarios
│   ├── schemas/                               # Strict Pydantic v2 contracts, GuidedErrorResponse & canonical state_keys
│   ├── tools/                                 # 5 deterministic CAD/physics tools (+ async *_adk ArtifactService wrappers)
│   ├── agents/                                # Coordinator + Vision Inspector + Physics Strategist + HITL Publisher
│   ├── memory/                                # RedactingSessionService, EngineeringEventSummarizer, KnowledgeFabric & async consolidation
│   ├── plugins/                               # SecurityGuardrailPlugin & AuditObservabilityPlugin (gen_ai.* + Metrics)
│   ├── observability/                         # Cloud Logging JSON formatter, bounded Cloud Trace OTLP & OTel Pillar 3 Metrics
│   └── security/                              # Cloud DLP + regex + HMAC PIIRedactor & Secret Manager SecretResolver
├── infra/terraform/                           # Cloud Run v2, Cloud SQL PG15 IAM, GCS, Secret Manager, IAM & Cloud Monitoring dashboards/alerts
├── tests/
│   ├── unit/                                  # Unit, modular Studio API, Mocked-LLM ADK E2E trajectory & security tests
│   └── evals/                                 # 28-case golden_dataset.json + parametrized regression suite
└── .github/
    ├── CODEOWNERS                             # Domain team code ownership
    ├── PULL_REQUEST_TEMPLATE.md               # AgentOps & AI-generated code review checklist
    └── workflows/
        ├── ci.yml                             # Clean-clone fixture fetch, Ruff T20, mypy, secret scan, pytest --cov, 28 evals & TF check
        └── deploy-cloud-run.yml               # CI-gated Keyless WIF Canary Rollout CD to Google Cloud Run
```
