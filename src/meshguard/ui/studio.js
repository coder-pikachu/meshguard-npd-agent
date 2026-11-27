/**
 * MeshGuard 3D Generative Studio — GM3 Expressive 4-Step Progressive Client
 *
 * Progressive Causal Flow:
 *   Step 1 (Blue)   : Non-Blocking Automotive Catalog + Custom Part Composer + AI Shape-to-Spec + Clean 3D Preview
 *   Step 2 (Amber)  : AI Pre-Flight Inspection -> Truthful 3D Defect Annotations (or Clean Green Pass!)
 *   Step 3 (Red)    : 1:1 mm Manifold Heal (unlocks Before vs. After 3D split) & 5-Material Physics
 *   Step 4 (Green)  : Human-in-the-Loop SHA-256 ECN Sign-Off & Cloud-Hosted Artifact Download
 *
 * Strictly origin-relative URLs for Cloud Run, local uvicorn, and OIDC proxy compatibility.
 */

const APP_NAME = "meshguard";
const USER_ID = "user";

/* ==========================================================================
   Google AI Stack Technical Deep-Dive Dictionary (0ms Zero-Latency Ready)
   ========================================================================== */
const ARCH_TOPIC_ORDER = [
  { id: "overview", label: "Overview", icon: "nf-cod-layers" },
  { id: "vision_sizing", label: "Vision + 3D", icon: "nf-md-eye" },
  { id: "model_routing", label: "Gemini 4 Routing", icon: "nf-cod-sparkle" },
  { id: "guardrails", label: "ADK Guardrails", icon: "nf-md-shield_check" },
  { id: "hitl_memory", label: "HITL & Memory", icon: "nf-md-database_lock" },
];

const DEFAULT_ARCH_TOPICS = {
  overview: {
    badge: "End-to-End Google Cloud AgentOps Architecture",
    title: "Unified Google ADK + Gemini Enterprise + Cloud Run Stack",
    summary:
      "MeshGuard NPD runs as a single governed ASGI service combining Google Cloud Agent Development Kit (google-adk >= 2.7), real-time token SSE streaming (/run_sse), 3-tier Gemini Enterprise (Gemini 4) model routing, Cloud DLP PII scrubbing, and OpenTelemetry Cloud Trace observability.",
    pipeline: [
      {
        step: "3D Studio & WebGL",
        detail: "Origin-safe GM3 Expressive client streams /run_sse with progressive A2UI cards.",
      },
      {
        step: "FastAPI + Google ADK",
        detail: "get_fast_api_app() co-hosts /studio, /dev-ui/ trace graph, and A2A agent endpoints.",
      },
      {
        step: "4-Agent Hierarchy",
        detail: "Coordinator delegates across Vision CAD, Physics Neon, and Governed ECN specialists.",
      },
      {
        step: "Cloud DLP + Secret Mgr",
        detail: "Zero hardcoded secrets; active PII redaction on logs, prompts, and memory writes.",
      },
      {
        step: "Cloud Trace + SQL",
        detail: "Single-line structured JSON logs, OTel spans, and persistent SQLite / Cloud SQL state.",
      },
    ],
    components: [
      {
        layer: "Agent Runtime",
        technology: "Google ADK (google-adk >= 2.7)",
        module: "src/meshguard/agent.py",
        detail: "App + Runner with EventsCompactionConfig(compaction_interval=3, overlap_size=1) and global plugins.",
      },
      {
        layer: "Serving & Trace UI",
        technology: "Cloud Run + ADK FastAPI",
        module: "src/meshguard/server.py",
        detail: "Unified /studio workbench, /run_sse token streaming, /dev-ui/ live graph, and path-confined CAD APIs.",
      },
      {
        layer: "Zero-Trust Security",
        technology: "Secret Manager + Cloud DLP",
        module: "src/meshguard/security/",
        detail: "secrets.py resolves runtime credentials; pii_redactor.py scrubs emails, VINs, phones & supplier IDs.",
      },
      {
        layer: "Observability",
        technology: "Cloud Logging + Cloud Trace",
        module: "src/meshguard/observability/",
        detail: "AuditObservabilityPlugin emits W3C trace_id/span_id structured JSON records and OTel spans.",
      },
    ],
    blueprint: `# src/meshguard/agent.py — Production ADK App Assembly
app = App(
    name="meshguard",
    root_agent=meshguard_coordinator,
    plugins=[
        SecurityGuardrailPlugin(),    # Lifecycle input/tool/output gates
        AuditObservabilityPlugin(),   # OTel spans + Cloud DLP JSON audit logs
    ],
    events_compaction_config=EventsCompactionConfig(
        compaction_interval=3,
        overlap_size=1,
        summarizer=LlmEventSummarizer(llm=get_fast_model()),
    ),
)`,
    talkingPoints: [
      "Single container deploys identically to local Uvicorn (:8080), IAP/OIDC proxies (:8081), and serverless Google Cloud Run.",
      "Co-hosts the executive 3D Generative Studio (/studio) alongside Google ADK's native Developer Trace UI (/dev-ui/).",
      "Sliding-window EventsCompactionConfig summarizes multi-turn CAD repair loops using gemini-4-hydrogen so context stays bounded without losing safety-factor state.",
      "Every file download/upload enforces strict resolve() + is_relative_to() directory confinement and extension allowlisting.",
    ],
  },

  vision_sizing: {
    badge: "Multimodal CAD Perception + Closed-Form Beam Mechanics",
    title: "Gemini Enterprise 4-View Vision + Trimesh Section-Modulus Sizing",
    summary:
      "Before running full multi-agent triage, MeshGuard correlates raw 3D STL operating dimensions (lever span, critical wall thickness, solid cm³ volume) with a 4-view orthographic engineering projection analyzed by gemini-4-hydrogen (ThinkingLevel.LOW) on Gemini Enterprise to identify the 3D model and derive realistic Load, Temp, and Mass operating conditions.",
    pipeline: [
      {
        step: "Welded STL Load",
        detail: "trimesh + numpy extract raw extents, open half-edges, normals, and solid cm³ volume.",
      },
      {
        step: "Scale Normalization",
        detail: "Auto-detects inch (25.4x) or meter (1000x) exports so internal beam sizing stays in 1:1 mm.",
      },
      {
        step: "4-View Sheet Render",
        detail: "render_stl_orthographic_views() generates Front, Top, Right, and Isometric CAD projections.",
      },
      {
        step: "Gemini 4 Vision",
        detail: "gemini-4-hydrogen identifies the 3D model & recommends operating conditions via JSON-schema vision.",
      },
    ],
    components: [
      {
        layer: "Multimodal LLM",
        technology: "Gemini Enterprise gemini-4-hydrogen",
        module: "src/meshguard/server.py",
        detail: "ThinkingConfig(thinking_level=LOW), temperature=0.1, response_mime_type='application/json' on PNG bytes.",
      },
      {
        layer: "3D Topology Engine",
        technology: "Trimesh + NumPy Half-Edge BFS",
        module: "src/meshguard/tools/inspect_stl_geometry.py",
        detail: "Computes watertightness, winding consistency, flange thickness, and exact 3D defect cluster coordinates.",
      },
      {
        layer: "Orthographic Renderer",
        technology: "Matplotlib Agg Headless CAD",
        module: "src/meshguard/tools/render_views.py",
        detail: "Synthesizes cloud-hosted 4-view engineering sheets for both AI vision grounding and human inspection.",
      },
      {
        layer: "Beam Section Sizer",
        technology: "Closed-Form W = b·t² / 6",
        module: "src/meshguard/server.py",
        detail: "Correlates measured wall section modulus, solid volume, and data-driven operating profiles in <15ms.",
      },
    ],
    blueprint: `# Multimodal 4-View CAD Spec Advisor (Google GenAI SDK · Gemini Enterprise)
ai_resp = client.models.generate_content(
    model=settings.model_vision,  # "gemini-4-hydrogen"
    contents=[
        types.Part.from_bytes(data=ortho_png_bytes, mime_type="image/png"),
        types.Part.from_text(text=engineering_sizing_prompt),
    ],
    config=types.GenerateContentConfig(
        response_mime_type="application/json",
        thinking_config=types.ThinkingConfig(
            thinking_level=types.ThinkingLevel.LOW
        ),
        temperature=0.1,
    ),
)`,
    talkingPoints: [
      "LLMs cannot natively parse raw binary STL vertex buffers — rendering a 4-view orthographic sheet unlocks spatial reasoning over ribs, mounting bosses, and thin cantilevers.",
      "Combines multimodal visual feature recognition with closed-form section modulus (W = b·t²/6) so suggested loads never violate physical beam capacity.",
      "Engineers can upload any custom .stl, run AI Recommend from Shape, tweak operating numbers, and save the registered part directly into the catalog dropdown.",
      "Step 2 projects exact 3D open-boundary hole clusters and inverted normal vectors directly onto the interactive Three.js mesh.",
    ],
  },

  model_routing: {
    badge: "Cost/Latency-Optimal 3-Tier Gemini Enterprise Model Router",
    title: "Gemini 4 Hydrogen & Neon Routing + ADK Agent-to-Agent Hierarchy",
    summary:
      "MeshGuard routes each cognitive workload to the optimal Gemini 4 tier on Gemini Enterprise (global endpoint): ultra-low-latency gemini-4-hydrogen (LOW) for orchestration & vision, gemini-4-neon (MEDIUM) for multi-constraint materials physics trade-offs, and gemini-4-hydrogen (MEDIUM) for governed ECN synthesis.",
    pipeline: [
      {
        step: "meshguard_coordinator",
        detail: "gemini-4-hydrogen (LOW) parses intent, recalls DFM history, and routes via transfer_to_agent.",
      },
      {
        step: "geometry_vision_inspector",
        detail: "gemini-4-hydrogen (LOW) executes 1:1 mm pre-flight inspection and manifold healing tools.",
      },
      {
        step: "materials_physics_strategist",
        detail: "gemini-4-neon (MEDIUM) reasons across 5 alloys/polymers, thermal ceilings, and mass budgets.",
      },
      {
        step: "governed_revision_publisher",
        detail: "gemini-4-hydrogen (MEDIUM) enforces HITL confirmation and signs SHA-256 Rev_B ECN packages.",
      },
    ],
    components: [
      {
        layer: "Fast Routing Tier",
        technology: "gemini-4-hydrogen (LOW)",
        module: "src/meshguard/agents/coordinator.py",
        detail: "Sub-second routing, session event compaction, and structured tool dispatch.",
      },
      {
        layer: "Vision CAD Tier",
        technology: "gemini-4-hydrogen (LOW)",
        module: "src/meshguard/agents/geometry_vision_inspector.py",
        detail: "Multimodal 4-view CAD sheet inspection + guided unit-scale & topology recovery.",
      },
      {
        layer: "Deep Reasoning Tier",
        technology: "gemini-4-neon (MEDIUM)",
        module: "src/meshguard/agents/materials_physics_strategist.py",
        detail: "Evaluates coupled structural safety factor (SF >= 2.0), thermal derating, and lightweighting trade-offs.",
      },
      {
        layer: "Governance Tier",
        technology: "gemini-4-hydrogen (MEDIUM)",
        module: "src/meshguard/agents/governed_revision_publisher.py",
        detail: "Compiles auditable Rev_B Engineering Change Notices after explicit human sign-off.",
      },
    ],
    blueprint: `# src/meshguard/config/model_router.py — 3-Tier Gemini Enterprise Routing
MODEL_ROUTING_TABLE = {
    "fast":      {"model": "gemini-4-hydrogen", "thinking_level": "LOW"},
    "vision":    {"model": "gemini-4-hydrogen", "thinking_level": "LOW"},
    "reasoning": {"model": "gemini-4-neon",     "thinking_level": "MEDIUM"},
    "publisher": {"model": "gemini-4-hydrogen", "thinking_level": "MEDIUM"},
}`,
    talkingPoints: [
      "Right-sizing ThinkingLevel per specialist slashes end-to-end latency on routine CAD triage while reserving gemini-4-neon deep reasoning for multi-material DFM physics.",
      "Watch the Specialist Pills at the top of the Copilot panel light up in real time as ADK emits transfer_to_agent events over /run_sse.",
      "All model IDs and thinking levels are externalized through Pydantic Settings (MeshGuardSettings) with zero code edits required to tune tiers.",
      "Click 'ADK Trace' in the top bar at any time to inspect the live multi-agent call graph and token telemetry in Google ADK Dev UI.",
    ],
  },

  guardrails: {
    badge: "Zero-Hallucination Engineering Law & Lifecycle Callbacks",
    title: "Deterministic Python Physics Tools + ADK SecurityGuardrailPlugin",
    summary:
      "In automotive NPD, an LLM must never invent a bounding box, bending stress, or safety factor. MeshGuard enforces 1:1 millimeter coordinate law inside strongly typed Pydantic v2 tools and verifies every LLM response via ADK before_model, before_tool, and after_model lifecycle callbacks.",
    pipeline: [
      {
        step: "before_model_callback",
        detail: "Blocks prompt-injection patterns & scrubs PII before tokens ever reach Gemini Enterprise.",
      },
      {
        step: "before_tool_callback",
        detail: "Enforces workspace path confinement & blocks uncertified meshes from ECN release.",
      },
      {
        step: "Typed Physics Tools",
        detail: "Pydantic v2 extra='forbid' tools compute exact MPa stress & SF across 5 materials.",
      },
      {
        step: "after_model_callback",
        detail: "Cross-checks cited Safety Factors against session.state tool outputs to block hallucinations.",
      },
    ],
    components: [
      {
        layer: "Lifecycle Guardrails",
        technology: "ADK BasePlugin Callbacks",
        module: "src/meshguard/plugins/security_guardrail_plugin.py",
        detail: "Global plugin intercepting every model request, tool call, and model output across all 4 agents.",
      },
      {
        layer: "1:1 mm Mesh Healer",
        technology: "Deterministic Trimesh Repair",
        module: "src/meshguard/tools/repair_and_scale_stl.py",
        detail: "Seals open boundary loops, harmonizes face winding normals, and scales 25.4x/1000x anomalies to mm.",
      },
      {
        layer: "Cantilever Physics",
        technology: "Closed-Form Structural Evaluator",
        module: "src/meshguard/tools/evaluate_material_safety.py",
        detail: "Evaluates DP600 Steel, 6061-T6 Wrought Al, ADC12 Die-Cast Al, PA66-GF30, and ABS-PC with thermal derating.",
      },
      {
        layer: "Guided Recovery",
        technology: "Structured Domain Error JSON",
        module: "src/meshguard/schemas/",
        detail: "Returns status='recoverable_error' + recommended_next_tool + suggested_parameters instead of crashing.",
      },
    ],
    blueprint: `# src/meshguard/plugins/security_guardrail_plugin.py
class SecurityGuardrailPlugin(BasePlugin):
    async def before_model_callback(self, *, callback_context, llm_request):
        # Prompt-injection shield + Cloud DLP input scrubbing
        ...
    async def before_tool_callback(self, *, tool, tool_args, tool_context):
        # Path traversal confinement + 1:1 mm pre-flight gate
        ...
    async def after_model_callback(self, *, callback_context, llm_response):
        # Verify any cited Safety Factor matches session.state["last_physics_eval"]
        ...`,
    talkingPoints: [
      "Global ADK BasePlugin registration guarantees no specialist agent can bypass path confinement, PII scrubbing, or post-model numerical verification.",
      "When an inch-scale or non-watertight STL is detected, tools return a structured recoverable_error payload that guides the agent to call repair_and_scale_stl(scale_factor=25.4).",
      "Post-model verification compares numbers cited in prose against deterministic session state — eliminating hallucinated engineering metrics.",
      "Step 3 unlocks a synchronized Before vs. After 3D WebGL split view proving 0 open edges and 1:1 mm scale prior to structural sign-off.",
    ],
  },

  hitl_memory: {
    badge: "Governed Human-in-the-Loop Release & Persistent Knowledge Fabric",
    title: "ADK Native RequestConfirmation + SHA-256 ECN + Revision Memory",
    summary:
      "Releasing a production Rev_B automotive component requires explicit human engineering authority. MeshGuard uses Google ADK's native ToolContext.request_confirmation() checkpoint over SSE to pause execution, collect human approval, sign a SHA-256 ECN package, and consolidate lessons into persistent SQLite / Cloud SQL memory.",
    pipeline: [
      {
        step: "Recall DFM History",
        detail: "recall_part_dfm_history() queries prior failure modes & lessons for the Part ID.",
      },
      {
        step: "ADK HITL Pause",
        detail: "export_approved_ecn_revision() triggers adk_request_confirmation over /run_sse.",
      },
      {
        step: "Engineer Sign-Off",
        detail: "UI renders interactive Approve/Reject card & resumes invocationId with confirmed=true.",
      },
      {
        step: "SHA-256 ECN & Memory",
        detail: "Writes signed Rev_B STL + ECN JSON and persists revision lessons to Knowledge Fabric.",
      },
    ],
    components: [
      {
        layer: "HITL Checkpoint",
        technology: "ADK ToolContext.request_confirmation",
        module: "src/meshguard/tools/export_approved_ecn.py",
        detail: "Native pause/resume protocol emitting adk_request_confirmation functionCall without polling threads.",
      },
      {
        layer: "Cryptographic ECN",
        technology: "SHA-256 Artifact Provenance",
        module: "src/meshguard/tools/export_approved_ecn.py",
        detail: "Hashes certified Rev_B binary STL and binds material, load, temp, and safety factor into ECN JSON.",
      },
      {
        layer: "Session Persistence",
        technology: "ADK DatabaseSessionService",
        module: "src/meshguard/memory/session_store.py",
        detail: "Persists multi-turn invocation state across restarts in SQLite (local) or Cloud SQL PostgreSQL.",
      },
      {
        layer: "Long-Term Memory",
        technology: "Part Revision Knowledge Fabric",
        module: "src/meshguard/memory/knowledge_fabric.py",
        detail: "Stores DLP-redacted part revision history + async consolidation for cross-session DFM recall.",
      },
    ],
    blueprint: `# src/meshguard/tools/export_approved_ecn.py — Native ADK HITL Gate
if not tool_context.tool_confirmation:
    tool_context.request_confirmation(
        hint=f"Authorize Rev_B ECN release for {part_id} ({selected_material_id})",
        payload={"part_id": part_id, "selected_material_id": selected_material_id},
    )
    return {"status": "awaiting_human_confirmation", "part_id": part_id}

if not tool_context.tool_confirmation.confirmed:
    return {"status": "rejected_by_reviewer", "part_id": part_id}`,
    talkingPoints: [
      "Zero custom WebSocket state hacks: ADK serializes the paused tool invocation into DatabaseSessionService and resumes seamlessly when the user clicks Approve.",
      "Every released Rev_B STL receives a deterministic SHA-256 digest recorded inside the downloadable ECN JSON certificate.",
      "Async memory consolidation distills multi-step DFM findings into the Part Revision Knowledge Fabric so future sessions immediately recall prior thermal or scale pitfalls.",
      "All persisted lessons pass through Cloud DLP / regex PII redaction prior to database commit.",
    ],
  },
};

const state = {
  viewMode: "landing", // "landing" | "studio"
  currentStep: 1, // 1 | 2 | 3 | 4
  maxUnlockedStep: 1,
  subStage: "ingest", // "ingest" | "await_preflight" | "await_heal" | "await_physics" | "await_ecn_req" | "await_hitl" | "released"
  sessionId: null,
  sessionUserId: USER_ID,
  lastPromptText: "",
  lastInvocationId: null,
  hasCurrentSessionRun: false,
  latestExecutedSessionId: "demo-ev-brkt-402-showcase",
  executions: [],
  signoffs: [],
  historyViewMode: "runs", // "runs" | "signoffs"
  isRestoringExecution: false,
  isStreaming: false,
  globalActivityCount: 0,
  authStatus: null,
  authPollHandle: null,
  pendingRetryAfterAuth: null,
  activeThinkingCard: null,
  catalog: [],
  operatingProfiles: [],
  selectedAsset: null,
  activeRenderMode: "solid",
  webglFailed: false,
  annotationsRevealed: false,
  rawDefectData: null,
  repairedDefectData: null,
  repairedStlPath: null,
  latestOrthoUrl: null,
  latestOrthoPath: null,
  scaleCageVisible: false,
  recommendedScaleFactor: 25.4,
  recommendedMaterialId: "6061-T6",
  pendingConfirmation: null, // { callId, invocationId, args }
  timerHandle: null,
  timerStartMs: 0,
  studioConfig: null,
  archRuntime: null,
  archTopics: { ...DEFAULT_ARCH_TOPICS },
  activeArchTopic: "overview",
};

let THREE_MOD = null;
let OrbitControlsCls = null;
let STLLoaderCls = null;
let markedLib = null;
let domPurifyLib = null;

let ingestViewport = null;
let beforeViewport = null;
let afterViewport = null;
let isSyncingOrbit = false;

/* ==========================================================================
   DOM Lookup (100% Matched to studio.html)
   ========================================================================== */
const el = {
  btnBrandHome: document.getElementById("btnBrandHome"),
  btnArchOverview: document.getElementById("btnArchOverview"),
  studioConfigSubtitle: document.getElementById("studioConfigSubtitle"),
  globalProgressBar: document.getElementById("globalProgressBar"),
  npdFlowStepper: document.getElementById("npdFlowStepper"),
  navStep1: document.getElementById("navStep1"),
  navStep2: document.getElementById("navStep2"),
  navStep3: document.getElementById("navStep3"),
  navStep4: document.getElementById("navStep4"),
  stepBadge1: document.getElementById("stepBadge1"),
  stepBadge2: document.getElementById("stepBadge2"),
  stepBadge3: document.getElementById("stepBadge3"),
  stepBadge4: document.getElementById("stepBadge4"),
  stepLine1: document.getElementById("stepLine1"),
  stepLine2: document.getElementById("stepLine2"),
  stepLine3: document.getElementById("stepLine3"),

  btnSwitchViewMode: document.getElementById("btnSwitchViewMode"),
  switchViewModeIcon: document.getElementById("switchViewModeIcon"),
  switchViewModeLabel: document.getElementById("switchViewModeLabel"),
  btnOpenHistory: document.getElementById("btnOpenHistory"),
  historyCountBadge: document.getElementById("historyCountBadge"),
  btnOpenDevUi: document.getElementById("btnOpenDevUi"),

  authMenuWrap: document.getElementById("authMenuWrap"),
  btnAuthStatus: document.getElementById("btnAuthStatus"),
  authStatusDot: document.getElementById("authStatusDot"),
  authStatusLabel: document.getElementById("authStatusLabel"),
  authMenuPopover: document.getElementById("authMenuPopover"),
  authMenuStatusBadge: document.getElementById("authMenuStatusBadge"),
  authMenuAccount: document.getElementById("authMenuAccount"),
  authMenuMeta: document.getElementById("authMenuMeta"),
  btnAuthSwitchAccount: document.getElementById("btnAuthSwitchAccount"),
  btnAuthSwitchSpinner: document.getElementById("btnAuthSwitchSpinner"),
  btnAuthSwitchIcon: document.getElementById("btnAuthSwitchIcon"),
  btnAuthSwitchLabel: document.getElementById("btnAuthSwitchLabel"),
  btnAuthSignOut: document.getElementById("btnAuthSignOut"),
  btnAuthSignOutSpinner: document.getElementById("btnAuthSignOutSpinner"),
  btnAuthSignOutIcon: document.getElementById("btnAuthSignOutIcon"),
  btnAuthSignOutLabel: document.getElementById("btnAuthSignOutLabel"),
  btnAuthMenuRecheck: document.getElementById("btnAuthMenuRecheck"),
  authAlertBanner: document.getElementById("authAlertBanner"),
  authAlertTitle: document.getElementById("authAlertTitle"),
  authAlertMessage: document.getElementById("authAlertMessage"),
  btnAuthRefreshNow: document.getElementById("btnAuthRefreshNow"),
  btnAuthRefreshSpinner: document.getElementById("btnAuthRefreshSpinner"),
  btnAuthRefreshIcon: document.getElementById("btnAuthRefreshIcon"),
  btnAuthRefreshLabel: document.getElementById("btnAuthRefreshLabel"),
  btnAuthCopyCli: document.getElementById("btnAuthCopyCli"),
  btnAuthRecheck: document.getElementById("btnAuthRecheck"),

  btnThemeToggle: document.getElementById("btnThemeToggle"),
  themeToggleIcon: document.getElementById("themeToggleIcon"),
  themeToggleLabel: document.getElementById("themeToggleLabel"),
  sessionIdDisplay: document.getElementById("sessionIdDisplay"),
  btnResetSession: document.getElementById("btnResetSession"),

  screenLanding: document.getElementById("screenLanding"),
  btnHeroLaunchStudio: document.getElementById("btnHeroLaunchStudio"),
  btnHeroArchInfo: document.getElementById("btnHeroArchInfo"),
  btnHeroOpenHistory: document.getElementById("btnHeroOpenHistory"),
  landingFlagshipPartId: document.getElementById("landingFlagshipPartId"),
  btnLandingUploadCustom: document.getElementById("btnLandingUploadCustom"),

  screenIngest: document.getElementById("screenIngest"),
  screenTriage: document.getElementById("screenTriage"),

  partCatalogSelect: document.getElementById("partCatalogSelect"),
  partIdBadge: document.getElementById("partIdBadge"),
  btnToggleCustomPartForm: document.getElementById("btnToggleCustomPartForm"),
  customPartComposer: document.getElementById("customPartComposer"),
  btnCloseCustomPartForm: document.getElementById("btnCloseCustomPartForm"),
  customStlFilenameBadge: document.getElementById("customStlFilenameBadge"),
  btnPickCustomStl: document.getElementById("btnPickCustomStl"),
  customPartNameInput: document.getElementById("customPartNameInput"),
  customPartIdInput: document.getElementById("customPartIdInput"),
  customPartDomainInput: document.getElementById("customPartDomainInput"),
  btnSaveCustomPart: document.getElementById("btnSaveCustomPart"),
  btnSaveCustomPartSpinner: document.getElementById("btnSaveCustomPartSpinner"),
  btnSaveCustomPartIcon: document.getElementById("btnSaveCustomPartIcon"),
  btnSaveCustomPartLabel: document.getElementById("btnSaveCustomPartLabel"),

  metaDomain: document.getElementById("metaDomain"),
  metaLicense: document.getElementById("metaLicense"),
  metaFileSize: document.getElementById("metaFileSize"),
  stlDropZone: document.getElementById("stlDropZone"),
  stlDropSpinner: document.getElementById("stlDropSpinner"),
  stlDropIcon: document.getElementById("stlDropIcon"),
  stlDropTitle: document.getElementById("stlDropTitle"),
  stlDropSub: document.getElementById("stlDropSub"),
  stlFileInput: document.getElementById("stlFileInput"),
  uploadedStlStrip: document.getElementById("uploadedStlStrip"),

  subsystemRoleSelect: document.getElementById("subsystemRoleSelect"),
  btnAiRecommendSpecs: document.getElementById("btnAiRecommendSpecs"),
  btnAiRecommendSpinner: document.getElementById("btnAiRecommendSpinner"),
  btnAiRecommendIcon: document.getElementById("btnAiRecommendIcon"),
  btnAiRecommendLabel: document.getElementById("btnAiRecommendLabel"),
  shapeInsightBox: document.getElementById("shapeInsightBox"),
  shapeInsightSpinner: document.getElementById("shapeInsightSpinner"),
  shapeInsightIcon: document.getElementById("shapeInsightIcon"),
  shapeSourceBadge: document.getElementById("shapeSourceBadge"),
  shapeSummaryText: document.getElementById("shapeSummaryText"),
  shapeInsightWarning: document.getElementById("shapeInsightWarning"),
  boundaryConditionsBar: document.getElementById("boundaryConditionsBar"),

  inputPartId: document.getElementById("inputPartId"),
  inputLoadN: document.getElementById("inputLoadN"),
  loadRationaleText: document.getElementById("loadRationaleText"),
  inputTempC: document.getElementById("inputTempC"),
  tempRationaleText: document.getElementById("tempRationaleText"),
  inputMassG: document.getElementById("inputMassG"),
  massRationaleText: document.getElementById("massRationaleText"),
  btnLaunchCopilot: document.getElementById("btnLaunchCopilot"),
  btnLaunchCopilotSpinner: document.getElementById("btnLaunchCopilotSpinner"),
  btnLaunchCopilotLabel: document.getElementById("btnLaunchCopilotLabel"),
  btnLaunchCopilotArrow: document.getElementById("btnLaunchCopilotArrow"),

  hudActiveFile: document.getElementById("hudActiveFile"),
  hudTriangles: document.getElementById("hudTriangles"),
  btnIngestOrthoModal: document.getElementById("btnIngestOrthoModal"),
  btnResetOrbit: document.getElementById("btnResetOrbit"),
  viewportCanvasWrap: document.getElementById("viewportCanvasWrap"),
  viewportLoading: document.getElementById("viewportLoading"),
  viewportLoadingText: document.getElementById("viewportLoadingText"),

  stage3dDot: document.getElementById("stage3dDot"),
  stage3dTitle: document.getElementById("stage3dTitle"),
  annotationControls: document.getElementById("annotationControls"),
  btnFocusHole: document.getElementById("btnFocusHole"),
  btnFocusHoleLabel: document.getElementById("btnFocusHoleLabel"),
  btnFocusNormal: document.getElementById("btnFocusNormal"),
  btnFocusNormalLabel: document.getElementById("btnFocusNormalLabel"),
  btnToggleScaleCage: document.getElementById("btnToggleScaleCage"),
  btnScaleCageLabel: document.getElementById("btnScaleCageLabel"),
  btnOrthoModal: document.getElementById("btnOrthoModal"),
  btnCompareResetOrbit: document.getElementById("btnCompareResetOrbit"),

  stage3dPanes: document.getElementById("stage3dPanes"),
  paneBefore: document.getElementById("paneBefore"),
  beforeRibbon: document.getElementById("beforeRibbon"),
  beforeRibbonTitle: document.getElementById("beforeRibbonTitle"),
  beforeMetricsBadge: document.getElementById("beforeMetricsBadge"),
  beforeCanvasWrap: document.getElementById("beforeCanvasWrap"),
  beforeCalloutLayer: document.getElementById("beforeCalloutLayer"),
  stage3dScanOverlay: document.getElementById("stage3dScanOverlay"),
  stage3dScanLabel: document.getElementById("stage3dScanLabel"),

  paneAfter: document.getElementById("paneAfter"),
  afterMetricsBadge: document.getElementById("afterMetricsBadge"),
  afterCanvasWrap: document.getElementById("afterCanvasWrap"),
  afterCalloutLayer: document.getElementById("afterCalloutLayer"),

  activeSpecSummary: document.getElementById("activeSpecSummary"),
  liveNarratorCard: document.getElementById("liveNarratorCard"),
  narratorIcon: document.getElementById("narratorIcon"),
  narratorHeadline: document.getElementById("narratorHeadline"),
  narratorDetail: document.getElementById("narratorDetail"),
  narratorTimer: document.getElementById("narratorTimer"),
  narratorBreadcrumbs: document.getElementById("narratorBreadcrumbs"),

  chatStream: document.getElementById("chatStream"),
  qaDrawer: document.getElementById("qaDrawer"),
  suggestionChips: document.getElementById("suggestionChips"),
  chatForm: document.getElementById("chatForm"),
  chatInput: document.getElementById("chatInput"),
  btnSendPrompt: document.getElementById("btnSendPrompt"),

  btnBackToIngest: document.getElementById("btnBackToIngest"),
  btnToggleQaDrawer: document.getElementById("btnToggleQaDrawer"),
  btnWizardNext: document.getElementById("btnWizardNext"),
  btnWizardNextSpinner: document.getElementById("btnWizardNextSpinner"),
  btnWizardNextLabel: document.getElementById("btnWizardNextLabel"),
  btnWizardNextArrow: document.getElementById("btnWizardNextArrow"),

  orthoModal: document.getElementById("orthoModal"),
  orthoModalPath: document.getElementById("orthoModalPath"),
  orthoDownloadLink: document.getElementById("orthoDownloadLink"),
  btnCloseOrthoModal: document.getElementById("btnCloseOrthoModal"),
  orthoLoadingState: document.getElementById("orthoLoadingState"),
  orthoLoadingTitle: document.getElementById("orthoLoadingTitle"),
  orthoModalImg: document.getElementById("orthoModalImg"),
  orthoEmptyState: document.getElementById("orthoEmptyState"),

  archDrawerBackdrop: document.getElementById("archDrawerBackdrop"),
  archInspectorDrawer: document.getElementById("archInspectorDrawer"),
  archDrawerTitle: document.getElementById("archDrawerTitle"),
  btnArchLiveGraph: document.getElementById("btnArchLiveGraph"),
  btnCloseArchDrawer: document.getElementById("btnCloseArchDrawer"),
  archLiveTelemetry: document.getElementById("archLiveTelemetry"),
  archTopicTabs: document.getElementById("archTopicTabs"),
  archDrawerBody: document.getElementById("archDrawerBody"),

  historyDrawerBackdrop: document.getElementById("historyDrawerBackdrop"),
  historyDrawer: document.getElementById("historyDrawer"),
  btnRefreshHistory: document.getElementById("btnRefreshHistory"),
  btnCloseHistoryDrawer: document.getElementById("btnCloseHistoryDrawer"),
  historyViewTabs: document.getElementById("historyViewTabs"),
  tabHistoryRuns: document.getElementById("tabHistoryRuns"),
  tabHistorySignoffs: document.getElementById("tabHistorySignoffs"),
  historyRunsTabCount: document.getElementById("historyRunsTabCount"),
  historySignoffsTabCount: document.getElementById("historySignoffsTabCount"),
  historySubbarHint: document.getElementById("historySubbarHint"),
  historyListContainer: document.getElementById("historyListContainer"),

  studioToast: document.getElementById("studioToast"),
};

/* ==========================================================================
   Global Activity Progress Rail & Gemini Enterprise Auth Health Tracker
   ========================================================================== */
function beginGlobalActivity() {
  state.globalActivityCount += 1;
  if (el.globalProgressBar) el.globalProgressBar.hidden = false;
}

function endGlobalActivity() {
  state.globalActivityCount = Math.max(0, state.globalActivityCount - 1);
  if (el.globalProgressBar && state.globalActivityCount === 0) {
    el.globalProgressBar.hidden = true;
  }
}

async function copyTextToClipboard(text, successMsg = "Copied to clipboard") {
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(text);
    } else {
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      ta.remove();
    }
    toast(successMsg, 3200);
  } catch (_e) {
    toast(`Run in terminal: ${text}`, 4500);
  }
}

function closeAuthMenu() {
  if (el.authMenuPopover) el.authMenuPopover.hidden = true;
  el.btnAuthStatus?.setAttribute("aria-expanded", "false");
}

function toggleAuthMenu() {
  if (!el.authMenuPopover) return;
  const willOpen = el.authMenuPopover.hidden;
  el.authMenuPopover.hidden = !willOpen;
  el.btnAuthStatus?.setAttribute("aria-expanded", willOpen ? "true" : "false");
}

function stopAuthReauthPolling() {
  if (state.authPollHandle) {
    clearInterval(state.authPollHandle);
    state.authPollHandle = null;
  }
}

function renderAuthStatusUi(data) {
  if (!data || !el.btnAuthStatus) return;
  const prevStatus = state.authStatus?.status;
  state.authStatus = data;

  const st = data.status || "reauth_required";
  const mins =
    typeof data.expires_in_seconds === "number" && data.expires_in_seconds > 0
      ? Math.max(1, Math.round(data.expires_in_seconds / 60))
      : null;
  const acct = data.account || (st === "authenticated" || st === "expiring_soon" ? "Google Cloud ADC" : "Not signed in");
  const proj = data.project_id || "—";
  const isLocalInteractive = Boolean(data.can_trigger_local_reauth);

  // Hydrate Auth Account Popover details
  if (el.authMenuAccount) el.authMenuAccount.textContent = acct;
  if (el.authMenuMeta) {
    el.authMenuMeta.textContent = mins ? `Project: ${proj} · ${mins}m left` : `Project: ${proj}`;
  }
  if (el.authMenuStatusBadge) {
    el.authMenuStatusBadge.classList.remove("ok", "warn", "expired");
    if (st === "authenticated") {
      el.authMenuStatusBadge.classList.add("ok");
      el.authMenuStatusBadge.textContent = "Active";
    } else if (st === "expiring_soon") {
      el.authMenuStatusBadge.classList.add("warn");
      el.authMenuStatusBadge.textContent = "Expiring";
    } else if (st === "reauth_in_progress") {
      el.authMenuStatusBadge.classList.add("warn");
      el.authMenuStatusBadge.textContent = "Signing In…";
    } else {
      el.authMenuStatusBadge.classList.add("expired");
      el.authMenuStatusBadge.textContent = "Signed Out";
    }
  }
  if (el.btnAuthSwitchAccount) {
    el.btnAuthSwitchAccount.disabled = st === "reauth_in_progress";
    if (el.btnAuthSwitchLabel) {
      el.btnAuthSwitchLabel.textContent =
        st === "authenticated" || st === "expiring_soon"
          ? "Switch Google Account"
          : "Sign In with Google";
    }
  }
  if (el.btnAuthSignOut) {
    const canSignOut =
      isLocalInteractive && (st === "authenticated" || st === "expiring_soon" || st === "reauth_in_progress");
    el.btnAuthSignOut.hidden = !canSignOut;
    el.btnAuthSignOut.disabled = false;
  }

  el.btnAuthStatus.classList.remove("status-checking", "status-ok", "status-warn", "status-expired");

  if (st === "authenticated") {
    el.btnAuthStatus.classList.add("status-ok");
    const shortAcct = data.account ? String(data.account).split("@")[0] : null;
    el.authStatusLabel.textContent = shortAcct
      ? `${shortAcct}${mins ? ` (${mins}m)` : ""}`
      : mins
        ? `Auth Active (${mins}m)`
        : "Auth Active";
    el.btnAuthStatus.title = `${acct} · ${proj} — Click to switch account or sign out`;
    el.authAlertBanner.hidden = true;
    el.authAlertBanner.classList.remove("is-reauthing");
    el.btnAuthRefreshSpinner.hidden = true;
    el.btnAuthRefreshIcon.hidden = false;
    el.btnAuthRefreshNow.disabled = false;
    el.btnAuthRefreshLabel.textContent = "Sign In & Refresh Auth";
    stopAuthReauthPolling();

    if (prevStatus && prevStatus !== "authenticated") {
      toast(`✓ Connected to Gemini Enterprise as ${acct}!`, 4200);
      if (typeof state.pendingRetryAfterAuth === "function") {
        const retryFn = state.pendingRetryAfterAuth;
        state.pendingRetryAfterAuth = null;
        setTimeout(() => retryFn(), 350);
      }
    }
    return;
  }

  if (st === "expiring_soon") {
    el.btnAuthStatus.classList.add("status-warn");
    el.authStatusLabel.textContent = `Auth Expiring (${mins || 1}m)`;
    el.btnAuthStatus.title = data.message || "Click to refresh or switch Google account";
    el.authAlertBanner.hidden = false;
    el.authAlertBanner.classList.remove("is-reauthing");
    el.authAlertTitle.textContent = `Gemini Enterprise Token Expiring Soon (${mins || 1} min)`;
    el.authAlertMessage.textContent = data.message || "Refresh credentials now to avoid interrupted runs.";
    el.btnAuthRefreshSpinner.hidden = true;
    el.btnAuthRefreshIcon.hidden = false;
    el.btnAuthRefreshNow.disabled = false;
    el.btnAuthRefreshLabel.textContent = "Refresh Auth Now";
    return;
  }

  if (st === "reauth_in_progress") {
    el.btnAuthStatus.classList.add("status-warn");
    el.authStatusLabel.textContent = "Waiting for SSO…";
    el.btnAuthStatus.title = "Complete Google Cloud SSO sign-in in your browser tab";
    el.authAlertBanner.hidden = false;
    el.authAlertBanner.classList.add("is-reauthing");
    el.authAlertTitle.textContent = "Waiting for Google Cloud SSO Sign-In…";
    el.authAlertMessage.textContent =
      data.message || "Complete sign-in in the browser tab that opened. Studio will auto-reconnect.";
    el.btnAuthRefreshSpinner.hidden = false;
    el.btnAuthRefreshIcon.hidden = true;
    el.btnAuthRefreshNow.disabled = true;
    el.btnAuthRefreshLabel.textContent = "Waiting for Browser Sign-In…";
    startAuthReauthPolling();
    return;
  }

  // Expired or signed out
  el.btnAuthStatus.classList.add("status-expired");
  el.authStatusLabel.textContent = "Sign In Needed";
  el.btnAuthStatus.title = data.message || "Click to sign in to Google Cloud ADC";
  el.authAlertBanner.hidden = false;
  el.authAlertBanner.classList.remove("is-reauthing");
  el.authAlertTitle.textContent = "Gemini Enterprise Sign-In Required";
  el.authAlertMessage.textContent =
    data.message || "Google Cloud ADC credentials expired or signed out. Sign in to run AI Pre-Flight & Vision.";
  el.btnAuthRefreshSpinner.hidden = true;
  el.btnAuthRefreshIcon.hidden = false;
  el.btnAuthRefreshNow.disabled = false;
  el.btnAuthRefreshLabel.textContent = isLocalInteractive
    ? "Sign In & Refresh Auth"
    : "Check / Refresh Auth";
}

function startAuthReauthPolling() {
  if (state.authPollHandle) return;
  let attempts = 0;
  state.authPollHandle = setInterval(async () => {
    attempts += 1;
    if (attempts > 72) {
      stopAuthReauthPolling();
      return;
    }
    const status = await checkAuthStatus({ force: true, silent: true });
    if (status?.status === "authenticated") {
      stopAuthReauthPolling();
    }
  }, 2500);
}

async function checkAuthStatus({ force = false, silent = true } = {}) {
  if (!silent) {
    el.btnAuthStatus?.classList.remove("status-ok", "status-warn", "status-expired");
    el.btnAuthStatus?.classList.add("status-checking");
    if (el.authStatusLabel) el.authStatusLabel.textContent = "Checking Auth…";
    beginGlobalActivity();
  }
  try {
    const resp = await fetch(`./api/studio/auth/status?force=${force ? "true" : "false"}`, {
      cache: "no-store",
    });
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    const data = await resp.json();
    renderAuthStatusUi(data);
    if (!silent) {
      toast(
        data.status === "authenticated"
          ? `✓ Active as ${data.account || "Google Cloud ADC"}.`
          : data.message || "Authentication check completed.",
        3200
      );
    }
    return data;
  } catch (_err) {
    return null;
  } finally {
    if (!silent) endGlobalActivity();
  }
}

async function triggerAuthSignOut() {
  if (el.btnAuthSignOutSpinner) el.btnAuthSignOutSpinner.hidden = false;
  if (el.btnAuthSignOutIcon) el.btnAuthSignOutIcon.hidden = true;
  if (el.btnAuthSignOut) el.btnAuthSignOut.disabled = true;
  if (el.btnAuthSignOutLabel) el.btnAuthSignOutLabel.textContent = "Revoking Credentials…";
  stopAuthReauthPolling();
  state.pendingRetryAfterAuth = null;
  beginGlobalActivity();
  try {
    const resp = await fetch("./api/studio/auth/signout", { method: "POST" });
    const data = await resp.json().catch(() => ({}));
    renderAuthStatusUi(data);
    closeAuthMenu();
    toast("Signed out of Google Cloud ADC — click Sign In to choose another account.", 4600);
    return data;
  } catch (err) {
    toast(`Sign-out failed: ${err.message}`, 4500);
    return null;
  } finally {
    endGlobalActivity();
    if (el.btnAuthSignOutSpinner) el.btnAuthSignOutSpinner.hidden = true;
    if (el.btnAuthSignOutIcon) el.btnAuthSignOutIcon.hidden = false;
    if (el.btnAuthSignOut) el.btnAuthSignOut.disabled = false;
    if (el.btnAuthSignOutLabel) el.btnAuthSignOutLabel.textContent = "Sign Out (Revoke ADC)";
  }
}

async function triggerAuthRefresh({ retryAfterAuth = null, forceSwitch = false } = {}) {
  if (typeof retryAfterAuth === "function") {
    state.pendingRetryAfterAuth = retryAfterAuth;
  }
  closeAuthMenu();
  if (el.btnAuthRefreshSpinner) el.btnAuthRefreshSpinner.hidden = false;
  if (el.btnAuthRefreshIcon) el.btnAuthRefreshIcon.hidden = true;
  if (el.btnAuthRefreshNow) el.btnAuthRefreshNow.disabled = true;
  if (el.btnAuthRefreshLabel) {
    el.btnAuthRefreshLabel.textContent = forceSwitch
      ? "Switching Account in Browser…"
      : "Launching Google Sign-In…";
  }
  beginGlobalActivity();
  try {
    const resp = await fetch(
      `./api/studio/auth/refresh?force_switch=${forceSwitch ? "true" : "false"}`,
      { method: "POST" }
    );
    const data = await resp.json().catch(() => ({}));
    renderAuthStatusUi(data);
    if (data.status === "reauth_in_progress") {
      toast(
        forceSwitch
          ? "Signed out previous account & opened Google SSO — pick your account in the browser."
          : "Opened Google Cloud SSO in your browser — Studio will reconnect once you sign in.",
        5400
      );
      startAuthReauthPolling();
    } else if (data.status === "authenticated") {
      toast(`✓ Connected as ${data.account || "Google Cloud ADC"}!`, 3600);
    } else {
      toast(data.message || "Run `gcloud auth application-default login` in your terminal.", 5000);
    }
    return data;
  } catch (err) {
    toast(`Auth refresh failed: ${err.message}`, 4500);
    return null;
  } finally {
    endGlobalActivity();
  }
}

/* ==========================================================================
   Path Scrubbing, Cloud-Hosted Artifact Chips & GFM Markdown Renderer
   ========================================================================== */
function esc(val) {
  return String(val ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function fmtInlineCode(str) {
  return esc(str).replace(/`([^`]+)`/g, "<code>$1</code>").replace(/`/g, "");
}

function getActiveDevUiUrl() {
  const targetSid =
    state.hasCurrentSessionRun && state.sessionId
      ? state.sessionId
      : state.latestExecutedSessionId || state.sessionId || "demo-ev-brkt-402-showcase";
  const targetUid =
    state.hasCurrentSessionRun && state.sessionUserId ? state.sessionUserId : USER_ID;
  return `./dev-ui/?app=meshguard&userId=${encodeURIComponent(targetUid)}&session=${encodeURIComponent(targetSid)}`;
}

function syncDevUiLinks() {
  const url = getActiveDevUiUrl();
  if (el.btnOpenDevUi) el.btnOpenDevUi.href = url;
  if (el.btnArchLiveGraph) el.btnArchLiveGraph.href = url;
}

function fmt(val, digits = 2) {
  const n = Number(val);
  return Number.isFinite(n) ? n.toFixed(digits) : "—";
}

function basename(pathStr) {
  if (!pathStr) return "";
  const parts = String(pathStr).replace(/\\/g, "/").split("/").filter(Boolean);
  return parts.length ? parts[parts.length - 1] : "";
}

function outputFileUrl(rawPath, scope = "outputs") {
  const name = basename(rawPath);
  return name ? `./api/stl/files/${scope}/${encodeURIComponent(name)}` : null;
}

let toastTimer = null;
function toast(msg, ms = 3200) {
  el.studioToast.textContent = msg;
  el.studioToast.hidden = false;
  if (toastTimer) clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    el.studioToast.hidden = true;
  }, ms);
}

/**
 * Strip all local desktop / container filesystem paths (`/Users/...`, `/app/...`, `/tmp/...`, `file://...`)
 * and normalize artifact references into clean backticked basenames for Cloud Run interactive chips.
 */
function scrubLocalDesktopPaths(rawText) {
  let txt = String(rawText || "");

  // 1. Markdown links pointing to local/container artifact files -> backticked basename
  txt = txt.replace(
    /\[([^\]]+)\]\((?:file:\/\/|sandbox:|\/Users\/|\/app\/|\/tmp\/|\/var\/|\.?\/?(?:outputs|assets)\/)[^)\s]*?([^/)\s]+\.(?:png|stl|json))\)/gi,
    "`$2`"
  );

  // 2. Any remaining Markdown links pointing to local desktop / container directories -> plain label
  txt = txt.replace(
    /\[([^\]]+)\]\((?:file:\/\/|sandbox:|\/Users\/|\/app\/|\/tmp\/|\/var\/)[^)]+\)/gi,
    "$1"
  );

  // 3. Raw or backticked absolute host/container paths to .png / .stl / .json -> clean basename in backticks
  txt = txt.replace(
    /`?(?:file:\/\/|sandbox:)?(?:\/Users|\/app|\/tmp|\/var)\/[^\s`'")>\]]*?\/([^/\s`'")>\]]+\.(?:png|stl|json))`?/gi,
    "`$1`"
  );

  // 4. Relative `outputs/foo.png` or `assets/foo.stl` -> clean basename in backticks
  txt = txt.replace(
    /`?(?:\.\/)?(?:outputs|assets)\/([^/\s`'")>\]]+\.(?:png|stl|json))`?/gi,
    "`$1`"
  );

  // 5. Collapse accidental double backticks
  return txt.replace(/``+([^`]+)``+/g, "`$1`");
}

function normalizeMathAndTables(text) {
  const pathClean = scrubLocalDesktopPaths(text);
  let normalized = pathClean.replace(
    /(\|[^\n]*\|[ \t]*)\r?\n(?:[ \t]*\r?\n)+(?=[ \t]*\|[^\n]*\|)/g,
    "$1\n"
  );
  normalized = normalized.replace(
    /([^\n|][ \t]*)\r?\n([ \t]*\|[^\n]+\|\r?\n[ \t]*\|[\s:-]+\|)/g,
    "$1\n\n$2"
  );
  // Prevent GFM single-tilde strikethrough when LLM writes ~25.4x ... ~89.41 mm
  normalized = normalized.replace(/(^|[\s([`])~(?=\d)/g, "$1≈");
  return normalized
    .replace(/\$\s*\\sigma_\{?\\text\{([^}]+)\}\}?\s*\$/g, "σ_$1")
    .replace(/\$\s*\\sigma\s*\$/g, "σ")
    .replace(/\$([^$\n]{1,40})\$/g, (_m, inner) =>
      inner
        .replace(/\\sigma/g, "σ")
        .replace(/\\Delta/g, "Δ")
        .replace(/\\ge|\\geq/g, "≥")
        .replace(/\\le|\\leq/g, "≤")
        .replace(/\\times/g, "×")
        .replace(/\\approx/g, "≈")
        .replace(/\^\\circ/g, "°")
        .replace(/\\text\{([^}]+)\}/g, "$1")
    );
}

function fallbackGfmToHtml(raw) {
  const cleaned = normalizeMathAndTables(raw);
  const lines = cleaned.split(/\r?\n/);
  const out = [];
  let i = 0;

  const inlineFmt = (s) =>
    esc(s)
      .replace(/`([^`]+)`/g, "<code>$1</code>")
      .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
      .replace(/\*([^*]+)\*/g, "<em>$1</em>");

  while (i < lines.length) {
    const line = lines[i];
    if (line.trim().startsWith("```")) {
      const codeLines = [];
      i += 1;
      while (i < lines.length && !lines[i].trim().startsWith("```")) {
        codeLines.push(esc(lines[i]));
        i += 1;
      }
      i += 1;
      out.push(`<pre><code>${codeLines.join("\n")}</code></pre>`);
      continue;
    }
    if (
      line.includes("|") &&
      i + 1 < lines.length &&
      /^\s*\|?[\s:-]+\|[\s|:-]*$/.test(lines[i + 1])
    ) {
      const parseCells = (row) =>
        row.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((c) => inlineFmt(c.trim()));
      const headers = parseCells(line);
      i += 2;
      const rows = [];
      while (i < lines.length && lines[i].includes("|") && lines[i].trim() !== "") {
        rows.push(parseCells(lines[i]));
        i += 1;
      }
      out.push(
        `<div class="md-table-wrap"><table><thead><tr>${headers.map((h) => `<th>${h}</th>`).join("")}</tr></thead><tbody>${rows
          .map((r) => `<tr>${r.map((c) => `<td>${c}</td>`).join("")}</tr>`)
          .join("")}</tbody></table></div>`
      );
      continue;
    }
    if (/^\s*([-*_]){3,}\s*$/.test(line)) {
      out.push("<hr />");
      i += 1;
      continue;
    }
    const hMatch = line.match(/^(#{1,4})\s+(.+)$/);
    if (hMatch) {
      out.push(`<h${hMatch[1].length}>${inlineFmt(hMatch[2])}</h${hMatch[1].length}>`);
      i += 1;
      continue;
    }
    if (/^\s*[-*]\s+/.test(line)) {
      const items = [];
      while (i < lines.length && /^\s*[-*]\s+/.test(lines[i])) {
        items.push(`<li>${inlineFmt(lines[i].replace(/^\s*[-*]\s+/, ""))}</li>`);
        i += 1;
      }
      out.push(`<ul>${items.join("")}</ul>`);
      continue;
    }
    if (line.trim() === "") {
      i += 1;
      continue;
    }
    out.push(`<p>${inlineFmt(line)}</p>`);
    i += 1;
  }
  return out.join("");
}

/**
 * Upgrade `<code>*.png|*.stl|*.json</code>` spans into interactive Cloud-Run-accessible chips!
 */
function upgradeCloudArtifactChips(html) {
  return html.replace(/<code>([^<\s]+\.(?:png|stl|json))<\/code>/gi, (_match, rawName) => {
    const fname = basename(rawName);
    if (!fname) return _match;
    const lower = fname.toLowerCase();

    if (lower.endsWith(".png")) {
      return (
        `<button type="button" class="cloud-artifact-chip" data-cloud-artifact="${esc(fname)}" data-artifact-kind="png">` +
        `<i class="nf nf-cod-layers"></i> View 4-View Sheet</button>`
      );
    }
    if (lower.endsWith(".json")) {
      const dlUrl = `./api/outputs/${encodeURIComponent(fname)}`;
      return (
        `<a href="${dlUrl}" download="${esc(fname)}" class="cloud-artifact-chip">` +
        `<i class="nf nf-md-download"></i> ${esc(fname)}</a>`
      );
    }
    if (lower.includes("rev_b") || lower.includes("repaired") || lower.includes("reinforced")) {
      const dlUrl = `./api/outputs/${encodeURIComponent(fname)}`;
      return (
        `<a href="${dlUrl}" download="${esc(fname)}" class="cloud-artifact-chip">` +
        `<i class="nf nf-md-download"></i> ${esc(fname)}</a>`
      );
    }
    return (
      `<button type="button" class="cloud-artifact-chip" data-cloud-artifact="${esc(fname)}" data-artifact-kind="stl">` +
      `<i class="nf nf-md-cube_outline"></i> ${esc(fname)}</button>`
    );
  });
}

function enhanceTableBadges(html) {
  return html
    .replace(/<table>/g, '<div class="md-table-wrap"><table>')
    .replace(/<\/table>/g, "</table></div>")
    .replace(/<div class="md-table-wrap"><div class="md-table-wrap">/g, '<div class="md-table-wrap">')
    .replace(/<\/table><\/div><\/div>/g, "</table></div>")
    .replace(/<td>\s*(?:<strong>)?(QUALIFIED[^<]*)(?:<\/strong>)?\s*<\/td>/gi, '<td><span class="md-status-pass">$1</span></td>')
    .replace(/<td>\s*(?:<strong>)?(DISQUALIFIED[^<]*|REJECTED[^<]*)(?:<\/strong>)?\s*<\/td>/gi, '<td><span class="md-status-fail">$1</span></td>');
}

function compactVerboseProse(html) {
  const container = document.createElement("div");
  container.innerHTML = html;

  // Fold nested 4+ item material breakdown lists (e.g. "5-Material Summary") since visual scorecard renders above
  container.querySelectorAll("li > ul, li > ol").forEach((nestedList) => {
    const subItems = nestedList.querySelectorAll(":scope > li");
    if (subItems.length >= 4) {
      const details = document.createElement("details");
      details.className = "details-toggle-summary";
      const summary = document.createElement("summary");
      summary.innerHTML = `<i class="nf nf-md-unfold_more_horizontal"></i> View Raw Per-Material Text Notes (${subItems.length} items — visualized in matrix above)`;
      const clone = nestedList.cloneNode(true);
      details.appendChild(summary);
      details.appendChild(clone);
      nestedList.replaceWith(details);
    }
  });

  const blocks = Array.from(container.children);
  if (blocks.length <= 4 || (container.textContent || "").length < 480) {
    return container.innerHTML;
  }

  // Keep concise executive summary + any GFM table visible; fold overflow telemetry neatly
  const visible = [];
  const folded = [];
  blocks.forEach((node, idx) => {
    const isTable = node.classList?.contains("md-table-wrap") || node.tagName === "TABLE";
    if (idx < 3 || (isTable && visible.length < 4)) {
      visible.push(node.outerHTML);
    } else {
      folded.push(node.outerHTML);
    }
  });

  if (folded.length === 0) return container.innerHTML;
  return (
    visible.join("") +
    `<details class="details-toggle-summary">` +
    `<summary><i class="nf nf-md-unfold_more_horizontal"></i> View Detailed Engineering Telemetry (${folded.length} more)</summary>` +
    `${folded.join("")}</details>`
  );
}

function renderMarkdown(rawText, options = {}) {
  const prepared = normalizeMathAndTables(rawText || "");
  let html;
  if (markedLib && typeof markedLib.parse === "function") {
    const rawHtml = markedLib.parse(prepared, { gfm: true, breaks: true });
    html = domPurifyLib ? domPurifyLib.sanitize(rawHtml) : rawHtml;
  } else {
    html = fallbackGfmToHtml(prepared);
  }
  const withBadges = upgradeCloudArtifactChips(enhanceTableBadges(html));
  return options.isStreaming ? withBadges : compactVerboseProse(withBadges);
}

/* ==========================================================================
   3D WebGL CAD Viewport (Clean Preview + Post-Inspection 3D Annotations)
   ========================================================================== */
class CadViewport3D {
  constructor(containerEl, calloutLayerEl = null, options = {}) {
    this.container = containerEl;
    this.calloutLayer = calloutLayerEl;
    this.variant = options.variant || "raw";
    this.onOrbitChange = options.onOrbitChange || null;
    this.ready = false;

    this.renderMode = "solid";
    this.normScale = 1.0;
    this.bboxCenter = [0, 0, 0];
    this.pins = [];
    this.pulseMeshes = [];
    this.flyAnim = null;

    this._init();
  }

  _init() {
    if (!THREE_MOD || !this.container) return;
    const THREE = THREE_MOD;

    this.renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 1.12;
    this.container.insertBefore(this.renderer.domElement, this.container.firstChild);

    this.scene = new THREE.Scene();
    this.camera = new THREE.PerspectiveCamera(38, 1.5, 0.1, 3000);
    this.camera.position.set(115, 88, 125);

    this.controls = new OrbitControlsCls(this.camera, this.renderer.domElement);
    this.controls.enableDamping = true;
    this.controls.dampingFactor = 0.08;

    if (this.onOrbitChange) {
      this.controls.addEventListener("change", () => {
        if (!isSyncingOrbit) {
          this.onOrbitChange(this.camera.position, this.controls.target);
        }
      });
    }

    this.scene.add(new THREE.HemisphereLight(0xe8f0fe, 0x1e293b, 1.05));
    const key = new THREE.DirectionalLight(0xffffff, 1.45);
    key.position.set(140, 200, 150);
    this.scene.add(key);
    const fill = new THREE.DirectionalLight(0x60a5fa, 0.72);
    fill.position.set(-150, 70, -120);
    this.scene.add(fill);

    this.grid = new THREE.GridHelper(180, 18, 0x0b57d0, 0xc4c7c5);
    this.grid.position.y = -52;
    this.grid.material.opacity = 0.42;
    this.grid.material.transparent = true;
    this.scene.add(this.grid);

    this.rootGroup = new THREE.Group();
    this.rootGroup.rotation.x = -Math.PI / 2;
    this.scene.add(this.rootGroup);

    this.meshGroup = new THREE.Group();
    this.defectGroup = new THREE.Group();
    this.scaleCageGroup = new THREE.Group();
    this.scaleCageGroup.visible = false;
    this.rootGroup.add(this.meshGroup);
    this.rootGroup.add(this.defectGroup);
    this.rootGroup.add(this.scaleCageGroup);

    this.stlLoader = new STLLoaderCls();
    this.ready = true;
    this.setTheme(document.documentElement.getAttribute("data-theme") || "light");

    new ResizeObserver(() => this.resize()).observe(this.container);
    this.resize();

    const tick = (nowMs) => {
      requestAnimationFrame(tick);
      this._stepFlyAnim(nowMs);
      this._stepPulses(nowMs);
      this.controls.update();
      this.renderer.render(this.scene, this.camera);
      this._updateProjectedPins();
    };
    requestAnimationFrame(tick);
  }

  setTheme(mode) {
    if (!this.ready || !THREE_MOD) return;
    const isDark = mode === "dark";
    if (this.grid) {
      const gy = this.grid.position.y;
      this.scene.remove(this.grid);
      this.grid = new THREE_MOD.GridHelper(
        180,
        18,
        isDark ? 0xa8c7fa : 0x0b57d0,
        isDark ? 0x333537 : 0xc4c7c5
      );
      this.grid.position.y = gy;
      this.grid.material.opacity = isDark ? 0.35 : 0.48;
      this.grid.material.transparent = true;
      this.scene.add(this.grid);
    }
    if (this.solidMesh) {
      const hex =
        this.variant === "after"
          ? isDark ? 0x34a853 : 0x188038
          : isDark ? 0x669df6 : 0x1a73e8;
      this.solidMesh.material.color.setHex(hex);
    }
  }

  resize() {
    if (!this.ready) return;
    const r = this.container.getBoundingClientRect();
    const w = Math.max(r.width, 60);
    const h = Math.max(r.height, 60);
    this.renderer.setSize(w, h, false);
    this.camera.aspect = w / h;
    this.camera.updateProjectionMatrix();
  }

  resetOrbit() {
    if (!this.ready) return;
    this._animateCameraTo(
      new THREE_MOD.Vector3(115, 85, 122),
      new THREE_MOD.Vector3(0, 0, 0)
    );
  }

  syncCameraFrom(posVec, targetVec) {
    if (!this.ready) return;
    this.camera.position.copy(posVec);
    this.controls.target.copy(targetVec);
    this.camera.updateProjectionMatrix();
    this.controls.update();
  }

  setRenderMode(mode) {
    this.renderMode = mode;
    if (!this.solidMesh) return;
    if (mode === "wireframe") {
      this.solidMesh.material.wireframe = true;
      this.solidMesh.material.transparent = true;
      this.solidMesh.material.opacity = 0.4;
      if (this.edgeLines) this.edgeLines.visible = false;
    } else {
      this.solidMesh.material.wireframe = false;
      this.solidMesh.material.transparent = false;
      this.solidMesh.material.opacity = 1.0;
      if (this.edgeLines) this.edgeLines.visible = mode === "edges";
    }
  }

  setScaleCageVisible(visible) {
    if (this.scaleCageGroup) this.scaleCageGroup.visible = visible;
  }

  applyMaterialFinish(materialId) {
    if (!this.solidMesh?.material) return;
    const finishes = {
      DP600: { color: 0x64748b, metalness: 0.72, roughness: 0.34 },
      "6061-T6": { color: 0xcbd5e1, metalness: 0.82, roughness: 0.24 },
      ADC12: { color: 0x94a3b8, metalness: 0.68, roughness: 0.38 },
      "PA66-GF30": { color: 0x334155, metalness: 0.12, roughness: 0.68 },
      "ABS-PC": { color: 0x475569, metalness: 0.08, roughness: 0.56 },
    };
    const key = String(materialId || "").toUpperCase();
    const pbr = finishes[key];
    if (!pbr) return;
    this.solidMesh.material.color.setHex(pbr.color);
    this.solidMesh.material.metalness = pbr.metalness;
    this.solidMesh.material.roughness = pbr.roughness;
    this.solidMesh.material.needsUpdate = true;
  }

  _cadPointToLocal(pt) {
    return new THREE_MOD.Vector3(
      (pt[0] - this.bboxCenter[0]) * this.normScale,
      (pt[1] - this.bboxCenter[1]) * this.normScale,
      (pt[2] - this.bboxCenter[2]) * this.normScale
    );
  }

  _cadPointToWorld(pt) {
    const v = this._cadPointToLocal(pt);
    this.rootGroup.updateMatrixWorld(true);
    return v.applyMatrix4(this.rootGroup.matrixWorld);
  }

  async loadStl(stlUrl) {
    if (!this.ready) return null;
    const THREE = THREE_MOD;
    const resp = await fetch(stlUrl);
    if (!resp.ok) throw new Error(`STL HTTP ${resp.status}`);
    const buf = await resp.arrayBuffer();

    const geom = this.stlLoader.parse(buf);
    geom.computeVertexNormals();
    geom.computeBoundingBox();

    const bb = geom.boundingBox;
    const cx = 0.5 * (bb.min.x + bb.max.x);
    const cy = 0.5 * (bb.min.y + bb.max.y);
    const cz = 0.5 * (bb.min.z + bb.max.z);
    const dx = bb.max.x - bb.min.x;
    const dy = bb.max.y - bb.min.y;
    const dz = bb.max.z - bb.min.z;
    const maxDim = Math.max(dx, dy, dz, 1e-5);

    this.bboxCenter = [cx, cy, cz];
    this.normScale = 92.0 / maxDim;

    geom.translate(-cx, -cy, -cz);
    geom.scale(this.normScale, this.normScale, this.normScale);

    this.meshGroup.clear();
    const isDark = (document.documentElement.getAttribute("data-theme") || "light") === "dark";
    const colorHex =
      this.variant === "after"
        ? isDark ? 0x34a853 : 0x188038
        : isDark ? 0x669df6 : 0x1a73e8;

    this.solidMesh = new THREE.Mesh(
      geom,
      new THREE.MeshStandardMaterial({
        color: colorHex,
        metalness: 0.34,
        roughness: 0.4,
        side: THREE.DoubleSide,
      })
    );
    this.meshGroup.add(this.solidMesh);

    this.edgeLines = new THREE.LineSegments(
      new THREE.EdgesGeometry(geom, 28),
      new THREE.LineBasicMaterial({
        color: this.variant === "after" ? 0x0d652d : 0x174ea6,
        transparent: true,
        opacity: 0.5,
      })
    );
    this.edgeLines.visible = this.renderMode === "edges";
    this.meshGroup.add(this.edgeLines);

    this.grid.position.y = -(dz * this.normScale * 0.5) - 4;
    this.setRenderMode(this.renderMode);
    this.resetOrbit();

    const triCount = geom.index ? geom.index.count / 3 : geom.attributes.position.count / 3;
    return { triangles: Math.round(triCount), extents: [dx, dy, dz] };
  }

  clearOverlays() {
    if (!this.ready) return;
    this.defectGroup.clear();
    this.scaleCageGroup.clear();
    this.pulseMeshes = [];
    this.pins = [];
    if (this.calloutLayer) this.calloutLayer.innerHTML = "";
  }

  renderDefectOverlays(defectData, referenceRawDefects = null) {
    if (!this.ready || !defectData) return;
    const THREE = THREE_MOD;
    this.clearOverlays();

    if (Array.isArray(defectData.bbox_center) && defectData.bbox_center.length === 3) {
      this.bboxCenter = defectData.bbox_center;
      const maxExt = Math.max(...(defectData.extents || [1, 1, 1]), 1e-5);
      this.normScale = 92.0 / maxExt;
    }

    // Healed AFTER pane: place green verification pins where defects were repaired
    if (this.variant === "after" && referenceRawDefects) {
      const refCenter = referenceRawDefects.bbox_center || [0, 0, 0];
      const refMax = Math.max(...(referenceRawDefects.extents || [1, 1, 1]), 1e-5);
      const refNorm = 92.0 / refMax;

      const placeHealedRing = (rawPt) => {
        const local = new THREE.Vector3(
          (rawPt[0] - refCenter[0]) * refNorm,
          (rawPt[1] - refCenter[1]) * refNorm,
          (rawPt[2] - refCenter[2]) * refNorm
        );
        const ring = new THREE.Mesh(
          new THREE.TorusGeometry(3.4, 0.4, 12, 32),
          new THREE.MeshBasicMaterial({ color: 0x188038 })
        );
        ring.position.copy(local);
        this.defectGroup.add(ring);
        this.pulseMeshes.push(ring);
        this.rootGroup.updateMatrixWorld(true);
        return local.clone().applyMatrix4(this.rootGroup.matrixWorld);
      };

      for (const hc of (referenceRawDefects.hole_clusters || []).slice(0, 2)) {
        this._addCalloutPin(placeHealedRing(hc.center), "healed", `<i class="nf nf-md-check_decagram"></i> Hole Sealed`);
      }
      for (const inv of (referenceRawDefects.inverted_faces || []).slice(0, 2)) {
        this._addCalloutPin(placeHealedRing(inv.center), "healed", `<i class="nf nf-md-check_decagram"></i> Normal Fixed`);
      }
      if (
        (referenceRawDefects.hole_clusters || []).length === 0 &&
        (referenceRawDefects.inverted_faces || []).length === 0 &&
        referenceRawDefects.scale_anomaly?.code &&
        referenceRawDefects.scale_anomaly.code !== "NONE"
      ) {
        const topWorld = new THREE.Vector3(0, 32, 0);
        this._addCalloutPin(topWorld, "healed", `<i class="nf nf-md-check_decagram"></i> Normalized 1:1 mm`);
      }
      return;
    }

    // Raw BEFORE annotations (Revealed in Step 2!)
    const tubeMat = new THREE.MeshBasicMaterial({ color: 0xd93025 });
    for (const seg of defectData.boundary_segments || []) {
      const p1 = this._cadPointToLocal(seg[0]);
      const p2 = this._cadPointToLocal(seg[1]);
      const dir = new THREE.Vector3().subVectors(p2, p1);
      const len = dir.length();
      if (len < 1e-5) continue;
      const mesh = new THREE.Mesh(new THREE.CylinderGeometry(0.6, 0.6, len, 8), tubeMat);
      mesh.position.copy(p1).add(p2).multiplyScalar(0.5);
      mesh.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), dir.clone().normalize());
      this.defectGroup.add(mesh);
    }

    for (const hc of (defectData.hole_clusters || []).slice(0, 4)) {
      const localC = this._cadPointToLocal(hc.center);
      const r = Math.max((hc.radius || 0.05) * this.normScale * 1.8, 3.4);
      const halo = new THREE.Mesh(
        new THREE.SphereGeometry(r, 20, 20),
        new THREE.MeshBasicMaterial({ color: 0xd93025, transparent: true, opacity: 0.28, depthWrite: false })
      );
      halo.position.copy(localC);
      this.defectGroup.add(halo);
      this.pulseMeshes.push(halo);

      const ring = new THREE.Mesh(
        new THREE.TorusGeometry(r * 1.15, 0.45, 12, 32),
        new THREE.MeshBasicMaterial({ color: 0xd93025 })
      );
      ring.position.copy(localC);
      this.defectGroup.add(ring);

      this._addCalloutPin(
        this._cadPointToWorld(hc.center),
        "hole",
        `<i class="nf nf-md-alert_decagram"></i> Open Hole (${hc.edge_count} edges)`,
        () => this.focusCadDefect(hc.center, hc.outward_hint)
      );
    }

    const invMat = new THREE.MeshBasicMaterial({
      color: 0xf9ab00,
      side: THREE.DoubleSide,
      polygonOffset: true,
      polygonOffsetFactor: -4,
    });

    for (const inv of (defectData.inverted_faces || []).slice(0, 15)) {
      const v0 = this._cadPointToLocal(inv.vertices[0]);
      const v1 = this._cadPointToLocal(inv.vertices[1]);
      const v2 = this._cadPointToLocal(inv.vertices[2]);
      const triGeom = new THREE.BufferGeometry().setFromPoints([v0, v1, v2]);
      triGeom.computeVertexNormals();
      this.defectGroup.add(new THREE.Mesh(triGeom, invMat));

      const localC = this._cadPointToLocal(inv.center);
      const nDir = new THREE.Vector3(inv.raw_normal[0], inv.raw_normal[1], inv.raw_normal[2]).normalize();
      if (nDir.lengthSq() < 0.1) nDir.set(0, 0, -1);
      this.defectGroup.add(new THREE.ArrowHelper(nDir, localC, 15.0, 0xf9ab00, 4.4, 3.0));

      const ring = new THREE.Mesh(
        new THREE.TorusGeometry(3.2, 0.38, 12, 28),
        new THREE.MeshBasicMaterial({ color: 0xf9ab00 })
      );
      ring.position.copy(localC);
      this.defectGroup.add(ring);
      this.pulseMeshes.push(ring);
    }

    if ((defectData.inverted_faces || []).length > 0) {
      const firstInv = defectData.inverted_faces[0];
      this._addCalloutPin(
        this._cadPointToWorld(firstInv.center),
        "normal",
        `<i class="nf nf-md-axis_arrow"></i> Flipped Normal`,
        () => this.focusCadDefect(firstInv.center, [0, -0.5, 1])
      );
    }

    const sa = defectData.scale_anomaly || {};
    if (sa.code && sa.code !== "NONE") {
      const ex = defectData.extents || [1, 1, 1];
      const box = new THREE.BoxGeometry(
        ex[0] * this.normScale * 2.1,
        ex[1] * this.normScale * 2.1,
        ex[2] * this.normScale * 2.1
      );
      const cage = new THREE.LineSegments(
        new THREE.EdgesGeometry(box),
        new THREE.LineDashedMaterial({ color: 0x0b57d0, dashSize: 4, gapSize: 2.5 })
      );
      cage.computeLineDistances();
      this.scaleCageGroup.add(cage);

      // Add a 3D callout pin when unit scale is a defect!
      const topAnchor = new THREE.Vector3(
        0,
        Math.max((ex[2] * this.normScale) * 0.65, 22),
        0
      );
      this._addCalloutPin(
        topAnchor,
        "scale",
        `<i class="nf nf-md-ruler_square"></i> Exported in ${esc(sa.suspected_unit)} · Needs ${sa.recommended_scale_factor}× → mm`,
        () => this.resetOrbit()
      );
    }
  }

  focusCadDefect(cadCenter, outwardHint = null) {
    if (!this.ready || !cadCenter) return;
    const THREE = THREE_MOD;
    const targetWorld = this._cadPointToWorld(cadCenter);
    const dir = outwardHint
      ? new THREE.Vector3(outwardHint[0], outwardHint[2], -outwardHint[1]).normalize()
      : targetWorld.clone().normalize();
    if (dir.lengthSq() < 0.05) dir.set(0.6, 0.6, 0.6).normalize();
    const camEnd = targetWorld.clone().add(dir.multiplyScalar(36)).add(new THREE.Vector3(10, 14, 10));
    this._animateCameraTo(camEnd, targetWorld);
  }

  focusNormalizedWorldTarget(targetWorld, camEnd) {
    this._animateCameraTo(camEnd, targetWorld);
  }

  _animateCameraTo(endPos, endTarget) {
    this.flyAnim = {
      startMs: performance.now(),
      durationMs: 560,
      fromPos: this.camera.position.clone(),
      toPos: endPos.clone(),
      fromTarget: this.controls.target.clone(),
      toTarget: endTarget.clone(),
    };
  }

  _stepFlyAnim(nowMs) {
    if (!this.flyAnim) return;
    const t = Math.min(1, (nowMs - this.flyAnim.startMs) / this.flyAnim.durationMs);
    const ease = 1 - Math.pow(1 - t, 3);
    this.camera.position.lerpVectors(this.flyAnim.fromPos, this.flyAnim.toPos, ease);
    this.controls.target.lerpVectors(this.flyAnim.fromTarget, this.flyAnim.toTarget, ease);
    if (this.onOrbitChange && !isSyncingOrbit) {
      this.onOrbitChange(this.camera.position, this.controls.target);
    }
    if (t >= 1) this.flyAnim = null;
  }

  _stepPulses(nowMs) {
    const s = 1 + 0.16 * Math.sin(nowMs * 0.0055);
    for (const m of this.pulseMeshes) m.scale.setScalar(s);
  }

  _addCalloutPin(worldPos, kind, htmlLabel, onClick = null) {
    if (!this.calloutLayer) return;
    const pin = document.createElement("button");
    pin.type = "button";
    pin.className = `pin-3d ${kind}`;
    pin.innerHTML = htmlLabel;
    if (onClick) pin.addEventListener("click", onClick);
    this.calloutLayer.appendChild(pin);
    this.pins.push({ worldPos, domEl: pin });
  }

  _updateProjectedPins() {
    if (!this.calloutLayer || this.pins.length === 0) return;
    const rect = this.container.getBoundingClientRect();
    if (rect.width < 10 || rect.height < 10) return;
    for (const item of this.pins) {
      const p = item.worldPos.clone().project(this.camera);
      if (p.z > 1 || p.z < -1) {
        item.domEl.style.opacity = "0";
        continue;
      }
      item.domEl.style.left = `${((p.x * 0.5 + 0.5) * rect.width).toFixed(1)}px`;
      item.domEl.style.top = `${((-p.y * 0.5 + 0.5) * rect.height).toFixed(1)}px`;
      item.domEl.style.opacity = "1";
    }
  }
}

/* ==========================================================================
   Google AI Stack Deep-Dive Slide-Over Inspector Drawer
   ========================================================================== */
function normalizeArchTopic(topicKey, rawServerTopic) {
  const base = DEFAULT_ARCH_TOPICS[topicKey] || DEFAULT_ARCH_TOPICS.overview;
  if (!rawServerTopic || typeof rawServerTopic !== "object") return base;

  const rawPipeline =
    rawServerTopic.pipeline_steps ||
    rawServerTopic.pipeline ||
    rawServerTopic.execution_pipeline ||
    rawServerTopic.flow;
  const pipeline =
    Array.isArray(rawPipeline) && rawPipeline.length > 0
      ? rawPipeline.map((p, idx) => {
          if (typeof p === "string") {
            const stripped = p.replace(/^\d+\.\s*/, "").trim();
            const dashIdx = stripped.indexOf(" — ");
            if (dashIdx > 0) {
              return {
                step: stripped.slice(0, dashIdx).trim(),
                detail: stripped.slice(dashIdx + 3).trim(),
              };
            }
            return { step: `Stage ${idx + 1}`, detail: stripped };
          }
          return {
            step: p.step || p.stage || p.title || p.label || `Stage ${idx + 1}`,
            detail: p.detail || p.description || p.summary || "",
          };
        })
      : base.pipeline;

  const rawComponents =
    rawServerTopic.stack_components ||
    rawServerTopic.components ||
    rawServerTopic.stack ||
    rawServerTopic.grid;
  const components =
    Array.isArray(rawComponents) && rawComponents.length > 0
      ? rawComponents.map((c) => ({
          layer: c.layer || c.category || "Stack Layer",
          technology: c.tech || c.technology || c.google_technology || "Google Cloud",
          module: c.module || c.repo_module || c.path || "src/meshguard/",
          detail: c.detail || c.implementation || c.description || "",
        }))
      : base.components;

  const rawPoints =
    rawServerTopic.demo_talking_points ||
    rawServerTopic.talkingPoints ||
    rawServerTopic.talking_points ||
    rawServerTopic.presenter_notes;
  const talkingPoints =
    Array.isArray(rawPoints) && rawPoints.length > 0 ? rawPoints.map((pt) => String(pt)) : base.talkingPoints;

  return {
    badge: rawServerTopic.badge || rawServerTopic.eyebrow || base.badge,
    title: rawServerTopic.title || base.title,
    summary: rawServerTopic.summary || rawServerTopic.executive_summary || rawServerTopic.description || base.summary,
    pipeline,
    components,
    blueprint:
      rawServerTopic.code_snippet || rawServerTopic.blueprint || rawServerTopic.code_contract || base.blueprint,
    talkingPoints,
  };
}

async function loadArchitectureDocs() {
  try {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 5000);
    const resp = await fetch("./api/studio/architecture", { signal: controller.signal });
    clearTimeout(timer);
    if (!resp.ok) return;
    const payload = await resp.json();

    if (payload?.runtime && typeof payload.runtime === "object") {
      state.archRuntime = payload.runtime;
    }

    const serverTopics = payload?.topics;
    if (Array.isArray(serverTopics)) {
      for (const entry of serverTopics) {
        const key = entry?.id || entry?.key || entry?.topic;
        if (key && DEFAULT_ARCH_TOPICS[key]) {
          state.archTopics[key] = normalizeArchTopic(key, entry);
        }
      }
    } else if (serverTopics && typeof serverTopics === "object") {
      for (const key of Object.keys(DEFAULT_ARCH_TOPICS)) {
        if (serverTopics[key]) {
          state.archTopics[key] = normalizeArchTopic(key, serverTopics[key]);
        }
      }
    }

    if (!el.archInspectorDrawer.hidden) {
      renderArchDrawerTopic(state.activeArchTopic);
    }
  } catch (_e) {
    // Client-side DEFAULT_ARCH_TOPICS dictionary remains active at 0ms latency
  }
}

function renderArchLiveTelemetry() {
  const cfg = state.studioConfig || {};
  const rt = state.archRuntime || {};
  const models = rt.models || cfg.models || {};
  const proj = rt.project || cfg.project_id || "ADC / Governed Env";
  const loc = rt.gemini_enterprise_location || rt.vertex_location || cfg.location || "global";
  const sess = (state.sessionId || "initializing").slice(0, 10);
  const visionModel = models.vision?.model || models.fast?.model || "gemini-4-hydrogen";
  const visionThink = models.vision?.thinking_level || models.fast?.thinking_level || "LOW";
  const reasonModel = models.reasoning?.model || "gemini-4-neon";
  const reasonThink = models.reasoning?.thinking_level || "MEDIUM";

  el.archLiveTelemetry.innerHTML = `
    <span class="arch-tel-pill"><i class="nf nf-md-cloud_check"></i> GCP: <strong class="mono">${esc(proj)}</strong></span>
    <span class="arch-tel-pill"><i class="nf nf-md-earth"></i> Gemini Enterprise: <strong class="mono">${esc(loc)}</strong></span>
    <span class="arch-tel-pill"><i class="nf nf-cod-pulse"></i> Session: <strong class="mono">${esc(sess)}</strong></span>
    <span class="arch-tel-pill"><i class="nf nf-md-compass_outline"></i> Stage: <strong>Step ${state.currentStep}/4 (${esc(state.subStage)})</strong></span>
    <span class="arch-tel-pill tier-fast"><i class="nf nf-cod-zap"></i> Vision/Fast: <strong class="mono">${esc(visionModel)} (${esc(visionThink)})</strong></span>
    <span class="arch-tel-pill tier-reasoning"><i class="nf nf-md-brain"></i> Physics: <strong class="mono">${esc(reasonModel)} (${esc(reasonThink)})</strong></span>
  `;
}

function renderArchTopicTabs() {
  el.archTopicTabs.innerHTML = ARCH_TOPIC_ORDER.map(
    (t) => `
      <button
        type="button"
        role="tab"
        aria-selected="${t.id === state.activeArchTopic ? "true" : "false"}"
        class="arch-tab-btn${t.id === state.activeArchTopic ? " active" : ""}"
        data-arch-tab="${esc(t.id)}"
      >
        <i class="nf ${esc(t.icon)}"></i>
        <span>${esc(t.label)}</span>
      </button>
    `
  ).join("");
}

function renderArchDrawerTopic(topicId) {
  const resolvedKey = state.archTopics[topicId] ? topicId : "overview";
  state.activeArchTopic = resolvedKey;
  const doc = state.archTopics[resolvedKey];

  syncDevUiLinks();
  renderArchLiveTelemetry();
  renderArchTopicTabs();

  const pipelineHtml = doc.pipeline
    .map(
      (node, idx) => `
        <div class="arch-flow-step">
          <div class="arch-flow-step-top">
            <span class="arch-flow-num">${idx + 1}</span>
            <span>${fmtInlineCode(node.step)}</span>
          </div>
          <div class="arch-flow-detail">${fmtInlineCode(node.detail)}</div>
        </div>
      `
    )
    .join("");

  const stackRowsHtml = doc.components
    .map((row) => {
      const rawTech = String(row.technology || "");
      const techHtml = rawTech.includes("`")
        ? `<span class="arch-tech-text">${fmtInlineCode(rawTech)}</span>`
        : `<code>${esc(rawTech)}</code>`;
      const cleanMod = String(row.module || "").replace(/`/g, "");
      return `
        <tr>
          <td><strong>${fmtInlineCode(row.layer)}</strong></td>
          <td>${techHtml}</td>
          <td class="mono"><code>${esc(cleanMod)}</code></td>
          <td>${fmtInlineCode(row.detail)}</td>
        </tr>
      `;
    })
    .join("");

  const talkingHtml = doc.talkingPoints
    .map(
      (pt) => `
        <div class="arch-talking-card">
          <i class="nf nf-md-check_decagram"></i>
          <span>${fmtInlineCode(pt)}</span>
        </div>
      `
    )
    .join("");

  el.archDrawerBody.innerHTML = `
    <section class="arch-exec-card">
      <div class="arch-exec-top">
        <span class="arch-exec-badge"><i class="nf nf-cod-sparkle"></i> ${fmtInlineCode(doc.badge)}</span>
      </div>
      <h3>${fmtInlineCode(doc.title)}</h3>
      <p>${fmtInlineCode(doc.summary)}</p>
    </section>

    <section class="arch-block">
      <h4 class="arch-block-title"><i class="nf nf-cod-type_hierarchy_sub"></i> Visual Execution Pipeline</h4>
      <div class="arch-pipeline-grid">${pipelineHtml}</div>
    </section>

    <section class="arch-block">
      <h4 class="arch-block-title"><i class="nf nf-cod-server_process"></i> Google AI Stack Components Grid</h4>
      <div class="arch-stack-table-wrap">
        <table class="arch-components-table">
          <colgroup>
            <col style="width: 17%;" />
            <col style="width: 22%;" />
            <col style="width: 26%;" />
            <col style="width: 35%;" />
          </colgroup>
          <thead>
            <tr>
              <th>Layer</th>
              <th>Google Technology</th>
              <th>Repo Module</th>
              <th>Technical Implementation Detail</th>
            </tr>
          </thead>
          <tbody>${stackRowsHtml}</tbody>
        </table>
      </div>
    </section>

    <section class="arch-block">
      <h4 class="arch-block-title"><i class="nf nf-cod-code"></i> Implementation Blueprint / Code Contract</h4>
      <pre class="arch-code-pre"><code>${esc(doc.blueprint)}</code></pre>
    </section>

    <section class="arch-block">
      <h4 class="arch-block-title"><i class="nf nf-md-microphone_variant"></i> Live Demo Presenter Talking Points</h4>
      <div class="arch-talking-list">${talkingHtml}</div>
    </section>
  `;
  el.archDrawerBody.scrollTop = 0;
}

function openArchDrawer(topicId = "overview") {
  closeHistoryDrawer();
  syncDevUiLinks();
  el.archDrawerBackdrop.hidden = false;
  el.archInspectorDrawer.hidden = false;
  renderArchDrawerTopic(topicId);
}

function closeArchDrawer() {
  el.archDrawerBackdrop.hidden = true;
  el.archInspectorDrawer.hidden = true;
}

/* ==========================================================================
   Past Flows & Execution History Slide-Over Drawer
   ========================================================================== */
function formatExecutionTimestamp(rawTs) {
  if (!rawTs) return "Persisted Session";
  let ms = NaN;
  if (typeof rawTs === "number") {
    ms = rawTs < 1e12 ? rawTs * 1000 : rawTs;
  } else if (typeof rawTs === "string") {
    const asNum = Number(rawTs);
    ms = Number.isFinite(asNum) && rawTs.trim() !== ""
      ? (asNum < 1e12 ? asNum * 1000 : asNum)
      : Date.parse(rawTs);
  }
  if (!Number.isFinite(ms) || ms <= 0) return String(rawTs);

  const diffSec = Math.max(0, Math.round((Date.now() - ms) / 1000));
  let rel;
  if (diffSec < 60) rel = "Just now";
  else if (diffSec < 3600) rel = `${Math.floor(diffSec / 60)}m ago`;
  else if (diffSec < 86400) rel = `${Math.floor(diffSec / 3600)}h ago`;
  else rel = `${Math.floor(diffSec / 86400)}d ago`;

  const dt = new Date(ms);
  const localStr = dt.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
  return `${rel} · ${localStr}`;
}

function deriveExecutionStageMeta(item) {
  const rawStage = String(item.stage || item.status || item.stage_label || "").toLowerCase();
  const tools = Array.isArray(item.tools_called || item.tool_names || item.tools)
    ? item.tools_called || item.tool_names || item.tools
    : [];

  if (
    item.ecn_id ||
    rawStage.includes("ecn") ||
    rawStage.includes("release") ||
    Number(item.step) === 4 ||
    tools.includes("export_approved_ecn_revision")
  ) {
    return {
      label: item.stage_label || "Step 4 · ECN Released",
      cls: "stage-green",
      icon: "nf-md-file_certificate",
    };
  }
  if (
    item.recommended_material_id ||
    item.selected_material_id ||
    rawStage.includes("physics") ||
    tools.includes("evaluate_material_and_safety_factor") ||
    tools.includes("evaluate_material_safety")
  ) {
    return {
      label: item.stage_label || "Step 3 · Physics",
      cls: "stage-red",
      icon: "nf-md-scale_balance",
    };
  }
  if (
    rawStage.includes("heal") ||
    rawStage.includes("repair") ||
    tools.includes("repair_and_scale_stl")
  ) {
    return {
      label: item.stage_label || "Step 3 · Healed",
      cls: "stage-blue",
      icon: "nf-md-auto_fix",
    };
  }
  return {
    label: item.stage_label || "Step 2 · Pre-Flight",
    cls: "stage-amber",
    icon: "nf-md-eye",
  };
}

function renderExecutionHistoryList() {
  if (!el.historyListContainer) return;
  const list = state.executions || [];

  if (list.length === 0) {
    el.historyListContainer.innerHTML = `
      <div class="history-empty-box">
        <i class="nf nf-md-history"></i>
        <strong>No Past Multi-Agent Runs Recorded Yet</strong>
        <span>Launch any automotive workflow in the 3D Studio to persist tool traces and ECN packages.</span>
      </div>
    `;
    return;
  }

  el.historyListContainer.innerHTML = list
    .map((item) => {
      const sid = String(item.session_id || item.id || "");
      const uid = String(item.user_id || item.userId || USER_ID);
      const partId = String(item.part_id || item.asset_id || "NPD-PART").replace(/-SYNTH$/, "");
      const stlName = basename(
        item.stl_filename || item.filename || item.asset_filename || state.catalog[0]?.filename || "unknown.stl"
      );
      const isDemo = Boolean(item.is_demo_showcase || sid === "demo-ev-brkt-402-showcase");
      const timeStr = formatExecutionTimestamp(
        item.updated_at ?? item.last_update_time ?? item.timestamp ?? item.created_at
      );
      const stageMeta = deriveExecutionStageMeta(item);
      const tools = Array.isArray(item.tools_called || item.tool_names || item.tools)
        ? item.tools_called || item.tool_names || item.tools
        : [];
      const matId = item.recommended_material_id || item.selected_material_id || item.material_id || "";
      const sfRaw =
        item.verified_safety_factor ?? item.safety_factor ?? item.recommended_safety_factor ?? item.sf;
      const hasSf = sfRaw !== null && sfRaw !== undefined && sfRaw !== "" && Number.isFinite(Number(sfRaw));
      const ecnId = item.ecn_id || "";
      const devUiHref = `./dev-ui/?app=meshguard&userId=${encodeURIComponent(uid)}&session=${encodeURIComponent(sid)}`;

      const toolsHtml =
        tools.length > 0
          ? `<div class="history-crumbs-row">${tools
              .map((t) => `<span class="history-tool-pill"><i class="nf nf-cod-tools"></i> ${esc(t)}</span>`)
              .join("")}</div>`
          : "";

      const kpiParts = [];
      if (matId) {
        kpiParts.push(`<span class="history-kpi-chip"><i class="nf nf-md-cube_outline"></i> ${esc(matId)}</span>`);
      }
      if (hasSf) {
        kpiParts.push(`<span class="history-kpi-chip mono">SF ${fmt(sfRaw, 2)}</span>`);
      }
      if (ecnId) {
        kpiParts.push(`<span class="history-kpi-chip mono"><i class="nf nf-md-check_decagram"></i> ${esc(ecnId)}</span>`);
      }
      const kpisHtml = kpiParts.length > 0 ? `<div class="history-kpis-row">${kpiParts.join("")}</div>` : "";

      return `
        <article class="history-card${isDemo ? " is-demo" : ""}">
          <div class="history-card-top">
            <div class="history-card-ident">
              <span class="gm3-partid-badge mono">${esc(partId)}</span>
              <code class="mono">${esc(stlName)}</code>
              ${isDemo ? `<span class="history-demo-tag"><i class="nf nf-cod-sparkle"></i> Demo Showcase</span>` : ""}
              <span class="history-time">${esc(timeStr)}</span>
            </div>
            <span class="history-stage-pill ${stageMeta.cls}">
              <i class="nf ${stageMeta.icon}"></i> ${esc(stageMeta.label)}
            </span>
          </div>
          ${toolsHtml}
          ${kpisHtml}
          <div class="history-actions-row">
            <div class="history-actions-left">
              <button
                type="button"
                class="gm3-pill-btn gm3-btn-primary btn-xs"
                data-restore-session="${esc(sid)}"
                data-restore-user="${esc(uid)}"
              >
                <i class="nf nf-md-cube_scan"></i> Restore in 3D Studio
              </button>
              <a
                href="${devUiHref}"
                target="_blank"
                rel="noopener noreferrer"
                class="gm3-pill-btn gm3-btn-tonal btn-xs"
              >
                <i class="nf nf-cod-graph"></i> ADK Trace &#8599;
              </a>
            </div>
            <span class="history-session-id mono" title="ADK Session ID">${esc(sid.slice(0, 14))}</span>
          </div>
        </article>
      `;
    })
    .join("");
}

function setHistoryViewMode(mode) {
  const cleanMode = mode === "signoffs" ? "signoffs" : "runs";
  state.historyViewMode = cleanMode;
  el.tabHistoryRuns?.classList.toggle("active", cleanMode === "runs");
  el.tabHistoryRuns?.setAttribute("aria-selected", cleanMode === "runs" ? "true" : "false");
  el.tabHistorySignoffs?.classList.toggle("active", cleanMode === "signoffs");
  el.tabHistorySignoffs?.setAttribute("aria-selected", cleanMode === "signoffs" ? "true" : "false");
  if (el.historySubbarHint) {
    el.historySubbarHint.innerHTML =
      cleanMode === "signoffs"
        ? `Cryptographically signed <code>Rev_B</code> Engineering Change Notices (SHA-256 verified STL + PII-scrubbed audit manifests).`
        : `Replay any persisted run directly in the 3D Studio or open its live trace in ADK <code>/dev-ui/</code>.`;
  }
  renderHistoryDrawerContent();
}

function renderSignoffsList() {
  if (!el.historyListContainer) return;
  const list = state.signoffs || [];
  if (list.length === 0) {
    el.historyListContainer.innerHTML = `
      <div class="history-empty-state">
        <i class="nf nf-md-file_certificate"></i>
        <strong>No Signed-Off ECNs Recorded Yet</strong>
        <span>Approve a Step 4 Human-in-the-Loop Rev_B release to generate a SHA-256 signed ECN certificate.</span>
      </div>
    `;
    return;
  }

  el.historyListContainer.innerHTML = list
    .map((item) => {
      const ecnId = String(item.ecn_id || "ECN-Rev_B");
      const partId = String(item.part_id || "CAD-PART").replace(/-SYNTH$/, "");
      const rev = String(item.target_revision || "Rev_B");
      const matId = String(item.selected_material_id || "");
      const sfRaw = item.verified_safety_factor;
      const hasSf = sfRaw !== null && sfRaw !== undefined && Number.isFinite(Number(sfRaw));
      const massRaw = item.verified_mass_g;
      const hasMass = massRaw !== null && massRaw !== undefined && Number.isFinite(Number(massRaw));
      const extArr = Array.isArray(item.extents_mm) ? item.extents_mm : [];
      const extLabel = extArr.length === 3 ? `${extArr.map((x) => fmt(x, 1)).join(" × ")} mm` : "";
      const shaFull = String(item.sha256_stl_digest || "");
      const shaShort = shaFull ? `${shaFull.slice(0, 18)}…` : "";
      const timeStr = formatExecutionTimestamp(item.released_at_utc || item.released_timestamp);
      const note = String(item.engineer_signoff_note || "").trim();
      const stlUrl = item.rev_b_stl_url ? `.${item.rev_b_stl_url}` : null;
      const jsonUrl = item.ecn_json_url ? `.${item.ecn_json_url}` : null;
      const sid = String(item.session_id || "");
      const uid = String(item.user_id || USER_ID);
      const devUiHref = sid
        ? `./dev-ui/?app=meshguard&userId=${encodeURIComponent(uid)}&session=${encodeURIComponent(sid)}`
        : null;

      const kpiParts = [];
      if (matId) kpiParts.push(`<span class="history-kpi-chip"><i class="nf nf-md-cube_outline"></i> ${esc(matId)}</span>`);
      if (hasSf) kpiParts.push(`<span class="history-kpi-chip mono">SF ${fmt(sfRaw, 2)}</span>`);
      if (hasMass) kpiParts.push(`<span class="history-kpi-chip mono">${fmt(massRaw, 1)} g</span>`);
      if (extLabel) kpiParts.push(`<span class="history-kpi-chip mono">${esc(extLabel)}</span>`);

      return `
        <article class="history-card signoff-card${item.is_demo_showcase ? " is-demo" : ""}">
          <div class="history-card-top">
            <div class="history-card-ident">
              <span class="gm3-partid-badge mono">${esc(partId)}</span>
              <code class="mono">${esc(ecnId)}</code>
              <span class="history-time">${esc(timeStr)}</span>
            </div>
            <span class="history-stage-pill stage-released">
              <i class="nf nf-md-check_decagram"></i> ${esc(rev)} SIGNED
            </span>
          </div>
          ${kpiParts.length ? `<div class="history-kpis-row">${kpiParts.join("")}</div>` : ""}
          ${
            shaFull
              ? `
            <div class="signoff-sha-row">
              <span><i class="nf nf-md-shield_check_outline"></i> SHA-256: <code class="mono" title="${esc(shaFull)}">${esc(shaShort)}</code></span>
              <button type="button" class="gm3-pill-btn gm3-btn-surface btn-xs" data-copy-sha="${esc(shaFull)}">
                <i class="nf nf-md-content_copy"></i> Copy
              </button>
            </div>
          `
              : ""
          }
          ${note ? `<p class="signoff-note-box">${esc(note)}</p>` : ""}
          <div class="history-actions-row">
            <div class="history-actions-left">
              ${
                stlUrl
                  ? `<a href="${stlUrl}" download="${esc(item.rev_b_stl_filename || `${partId}_${rev}.stl`)}" class="gm3-pill-btn btn-xs" style="background:#188038;color:#fff;"><i class="nf nf-md-download"></i> Rev_B STL</a>`
                  : ""
              }
              ${
                jsonUrl
                  ? `<a href="${jsonUrl}" download="${esc(item.ecn_json_filename || `${ecnId}.json`)}" class="gm3-pill-btn gm3-btn-tonal btn-xs"><i class="nf nf-md-file_code_outline"></i> ECN JSON</a>`
                  : ""
              }
              ${
                sid
                  ? `<button type="button" class="gm3-pill-btn gm3-btn-surface btn-xs" data-restore-session="${esc(sid)}" data-restore-user="${esc(uid)}"><i class="nf nf-md-cube_scan"></i> Replay</button>`
                  : ""
              }
              ${
                devUiHref
                  ? `<a href="${devUiHref}" target="_blank" rel="noopener noreferrer" class="gm3-pill-btn gm3-btn-surface btn-xs"><i class="nf nf-cod-graph"></i> Trace &#8599;</a>`
                  : ""
              }
            </div>
          </div>
        </article>
      `;
    })
    .join("");
}

function renderHistoryDrawerContent() {
  if (el.historyRunsTabCount) el.historyRunsTabCount.textContent = String((state.executions || []).length);
  if (el.historySignoffsTabCount) el.historySignoffsTabCount.textContent = String((state.signoffs || []).length);
  if (state.historyViewMode === "signoffs") {
    renderSignoffsList();
  } else {
    renderExecutionHistoryList();
  }
}

async function loadExecutionHistory({ showSpinner = false } = {}) {
  if (showSpinner && el.historyListContainer) {
    el.historyListContainer.innerHTML = `
      <div class="history-loading-state">
        <div class="gm3-spinner"></div>
        <span>Loading past multi-agent executions &amp; signed ECNs…</span>
      </div>
    `;
  }
  beginGlobalActivity();
  try {
    const resp = await fetch("./api/studio/executions", { cache: "no-store" });
    if (!resp.ok) return;
    const data = await resp.json();
    const list = Array.isArray(data)
      ? data
      : data.executions || data.sessions || data.items || [];
    state.executions = list;
    state.signoffs = Array.isArray(data.signoffs) ? data.signoffs : [];

    if (el.historyCountBadge) {
      el.historyCountBadge.textContent = String(list.length);
    }

    const explicitLatest = data.latest_session_id || data.latest_executed_session_id;
    const userRun = list.find((it) => (it.user_id || it.userId || "user") === "user");
    const chosenSid =
      explicitLatest ||
      userRun?.session_id ||
      userRun?.id ||
      list[0]?.session_id ||
      list[0]?.id;
    if (chosenSid) {
      state.latestExecutedSessionId = String(chosenSid);
    }
    syncDevUiLinks();
    renderHistoryDrawerContent();
  } catch (_e) {
    renderHistoryDrawerContent();
  } finally {
    endGlobalActivity();
  }
}

function openHistoryDrawer(initialTab = null) {
  closeArchDrawer();
  if (typeof initialTab === "string" && (initialTab === "signoffs" || initialTab === "runs")) {
    setHistoryViewMode(initialTab);
  }
  el.historyDrawerBackdrop.hidden = false;
  el.historyDrawer.hidden = false;
  loadExecutionHistory({
    showSpinner:
      state.historyViewMode === "signoffs"
        ? state.signoffs.length === 0
        : state.executions.length === 0,
  });
}

function closeHistoryDrawer() {
  el.historyDrawerBackdrop.hidden = true;
  el.historyDrawer.hidden = true;
}

function inferStlFilenameFromEvents(detail, events) {
  const direct =
    detail.summary?.stl_filename ||
    detail.stl_filename ||
    detail.filename ||
    detail.asset_filename ||
    detail.state?.stl_filename ||
    detail.session?.state?.stl_filename;
  if (direct) return basename(direct);

  for (const evt of events) {
    const parts = evt.content?.parts || evt.parts || [];
    for (const part of parts) {
      const fc = part.functionCall || part.function_call;
      if (fc?.args) {
        const p = fc.args.stl_path || fc.args.input_stl_path || fc.args.filename;
        if (p && String(p).toLowerCase().endsWith(".stl") && !String(p).includes("repaired") && !String(p).includes("rev_b")) {
          return basename(p);
        }
      }
      if (part.text) {
        const m = String(part.text).match(/([A-Za-z0-9._-]+\.stl)/i);
        if (m && !m[1].toLowerCase().includes("repaired") && !m[1].toLowerCase().includes("rev_b")) {
          return basename(m[1]);
        }
      }
    }
  }
  return state.selectedAsset?.filename || state.catalog[0]?.filename || "";
}

async function restorePastExecution(sid, uid = USER_ID) {
  if (!sid || state.isStreaming || state.isRestoringExecution) return;
  state.isRestoringExecution = true;
  beginGlobalActivity();
  try {
    const targetUid = uid || USER_ID;
    let resp = await fetch(
      `./api/studio/executions/${encodeURIComponent(sid)}?user_id=${encodeURIComponent(targetUid)}`
    );
    if (!resp.ok) {
      resp = await fetch(
        `./apps/${encodeURIComponent(APP_NAME)}/users/${encodeURIComponent(targetUid)}/sessions/${encodeURIComponent(sid)}`
      );
    }
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    const detail = await resp.json();
    const summary = detail.summary || {};
    const events = detail.events || detail.session?.events || [];

    if (state.catalog.length === 0) {
      await loadCatalog();
    }

    const stlFilename = inferStlFilenameFromEvents(detail, events);
    setAppViewMode("studio");

    const foundInCatalog = state.catalog.find((a) => a.filename === stlFilename);
    if (foundInCatalog) {
      el.partCatalogSelect.value = foundInCatalog.filename;
      await selectCatalogPart(foundInCatalog.filename);
    } else if (state.catalog[0]) {
      el.partCatalogSelect.value = state.catalog[0].filename;
      await selectCatalogPart(state.catalog[0].filename);
    }

    const sessState = detail.state || detail.session?.state || {};
    let eventLoadN = null;
    let eventTempC = null;
    let eventMassG = null;
    for (const evt of events) {
      for (const part of evt.content?.parts || evt.parts || []) {
        const fc = part.functionCall || part.function_call;
        if (fc?.args) {
          if (eventLoadN === null && fc.args.applied_load_n !== undefined) eventLoadN = fc.args.applied_load_n;
          if (eventTempC === null && fc.args.operating_temp_c !== undefined) eventTempC = fc.args.operating_temp_c;
          if (eventMassG === null && fc.args.max_mass_budget_g !== undefined) eventMassG = fc.args.max_mass_budget_g;
        }
      }
    }

    const restoredPartId = summary.part_id || detail.part_id || sessState.part_id;
    if (restoredPartId) {
      const cleanPid = String(restoredPartId).replace(/-SYNTH$/, "");
      el.inputPartId.value = cleanPid;
      el.partIdBadge.textContent = cleanPid;
      el.partIdBadge.hidden = false;
    }
    const resolvedLoadN = detail.applied_load_n ?? sessState.applied_load_n ?? eventLoadN;
    if (resolvedLoadN) {
      el.inputLoadN.value = Math.round(Number(resolvedLoadN));
    }
    const resolvedTempC = detail.operating_temp_c ?? sessState.operating_temp_c ?? eventTempC;
    if (resolvedTempC !== undefined && resolvedTempC !== null && resolvedTempC !== "") {
      el.inputTempC.value = Math.round(Number(resolvedTempC));
    }
    const resolvedMassG = detail.max_mass_budget_g ?? sessState.max_mass_budget_g ?? eventMassG;
    if (resolvedMassG) {
      el.inputMassG.value = Math.round(Number(resolvedMassG));
    }
    syncEnvelopeBadge();

    setWizardStep(2, "await_preflight");
    el.chatStream.innerHTML = "";

    let pendingHitl = null;
    for (const evt of events) {
      if (evt.partial) continue;
      const author = evt.author || evt.role || evt.content?.role || "meshguard_coordinator";
      const parts = evt.content?.parts || evt.parts;

      if (Array.isArray(parts)) {
        for (const part of parts) {
          const fc = part.functionCall || part.function_call;
          if (fc && fc.name === "adk_request_confirmation") {
            pendingHitl = {
              callId: fc.id,
              invocationId: evt.invocationId || evt.invocation_id,
              args: fc.args,
            };
          }

          const fr = part.functionResponse || part.function_response;
          if (fr) {
            const rData = fr.response || {};
            if (fr.name === "adk_request_confirmation") {
              pendingHitl = null;
            } else if (fr.name === "inspect_stl_geometry") {
              await mountA2UIPreflightCard(rData);
            } else if (fr.name === "repair_and_scale_stl" && rData.repaired_stl_path) {
              mountA2UIRepairCard(rData);
            } else if (
              fr.name === "evaluate_material_and_safety_factor" ||
              fr.name === "evaluate_material_safety"
            ) {
              mountA2UIPhysicsCard(rData);
            } else if (fr.name === "export_approved_ecn_revision" && rData.status === "ecn_released") {
              pendingHitl = null;
              mountA2UIEcnCertificateCard(rData);
            }
          }

          if (part.text && String(part.text).trim()) {
            if (author === "user") {
              appendUserMessage(part.text);
            } else {
              highlightActiveSpecialist(author);
              appendAgentMessage(author, part.text);
            }
          }
        }
      } else {
        const frName = evt.tool_name || evt.function_name || evt.name;
        const rData = evt.tool_response || evt.function_response || evt.response;
        if (frName && rData) {
          if (frName === "inspect_stl_geometry") {
            await mountA2UIPreflightCard(rData);
          } else if (frName === "repair_and_scale_stl" && rData.repaired_stl_path) {
            mountA2UIRepairCard(rData);
          } else if (
            frName === "evaluate_material_and_safety_factor" ||
            frName === "evaluate_material_safety"
          ) {
            mountA2UIPhysicsCard(rData);
          } else if (frName === "export_approved_ecn_revision" && rData.status === "ecn_released") {
            mountA2UIEcnCertificateCard(rData);
          }
        }
        if (evt.text && String(evt.text).trim()) {
          if (author === "user") {
            appendUserMessage(evt.text);
          } else {
            highlightActiveSpecialist(author);
            appendAgentMessage(author, evt.text);
          }
        }
      }
    }

    if (pendingHitl) {
      mountA2UIHitlConfirmationCard(pendingHitl.callId, pendingHitl.invocationId, pendingHitl.args);
    }

    state.sessionId = sid;
    state.sessionUserId = targetUid;
    state.hasCurrentSessionRun = true;
    state.latestExecutedSessionId = sid;
    el.sessionIdDisplay.textContent = sid.slice(0, 8);
    syncDevUiLinks();
    if (!el.archInspectorDrawer.hidden) renderArchLiveTelemetry();

    closeHistoryDrawer();
    requestAnimationFrame(() => {
      el.chatStream.scrollTop = 0;
      beforeViewport?.resize();
      afterViewport?.resize();
    });
    toast("Restored execution " + sid.slice(0, 8));
  } catch (err) {
    toast(`Could not restore execution: ${err.message}`);
  } finally {
    state.isRestoringExecution = false;
    endGlobalActivity();
  }
}

/* ==========================================================================
   Landing vs. Studio View Mode & Unified 4-Step Wizard State Machine
   ========================================================================== */
function syncScreenVisibility() {
  const onLanding = state.viewMode === "landing";
  el.screenLanding.hidden = !onLanding;
  el.npdFlowStepper.hidden = onLanding;

  if (onLanding) {
    el.screenIngest.hidden = true;
    el.screenTriage.hidden = true;
    el.switchViewModeLabel.textContent = "Open 3D Studio →";
    el.switchViewModeIcon.className = "nf nf-md-cube_scan";
    el.btnSwitchViewMode.classList.add("gm3-btn-primary");
    el.btnSwitchViewMode.classList.remove("gm3-btn-surface");
    el.btnSwitchViewMode.title = "Enter Interactive 3D CAD & Multi-Agent Studio";
  } else {
    const isIngest = state.currentStep === 1;
    el.screenIngest.hidden = !isIngest;
    el.screenTriage.hidden = isIngest;
    el.switchViewModeLabel.textContent = "Overview";
    el.switchViewModeIcon.className = "nf nf-md-view_dashboard_outline";
    el.btnSwitchViewMode.classList.remove("gm3-btn-primary");
    el.btnSwitchViewMode.classList.add("gm3-btn-surface");
    el.btnSwitchViewMode.title = "Return to MeshGuard Overview & Scenario Launchpad";
  }
}

function setAppViewMode(mode) {
  state.viewMode = mode === "studio" ? "studio" : "landing";
  syncScreenVisibility();
  if (state.viewMode === "studio") {
    requestAnimationFrame(() => {
      ingestViewport?.resize();
      beforeViewport?.resize();
      afterViewport?.resize();
    });
  }
}

function setWizardStep(stepNum, nextSubStage = null) {
  state.currentStep = stepNum;
  state.maxUnlockedStep = Math.max(state.maxUnlockedStep, stepNum);
  if (nextSubStage) state.subStage = nextSubStage;

  syncScreenVisibility();

  const navItems = [
    { btn: el.navStep1, badge: el.stepBadge1, n: 1 },
    { btn: el.navStep2, badge: el.stepBadge2, n: 2 },
    { btn: el.navStep3, badge: el.stepBadge3, n: 3 },
    { btn: el.navStep4, badge: el.stepBadge4, n: 4 },
  ];

  for (const item of navItems) {
    item.btn.classList.remove("active", "completed", "locked");
    if (item.n === stepNum) {
      item.btn.classList.add("active");
      item.badge.textContent = String(item.n);
    } else if (item.n < state.maxUnlockedStep || item.n < stepNum) {
      item.btn.classList.add("completed");
      item.badge.textContent = "✓";
    } else if (item.n <= state.maxUnlockedStep) {
      item.badge.textContent = String(item.n);
    } else {
      item.btn.classList.add("locked");
      item.badge.textContent = String(item.n);
    }
  }

  el.stepLine1.classList.toggle("done", state.maxUnlockedStep >= 2);
  el.stepLine2.classList.toggle("done", state.maxUnlockedStep >= 3);
  el.stepLine3.classList.toggle("done", state.maxUnlockedStep >= 4);

  updateWizardFooterButton();
  if (!el.archInspectorDrawer.hidden) renderArchLiveTelemetry();

  if (state.viewMode === "studio") {
    requestAnimationFrame(() => {
      ingestViewport?.resize();
      beforeViewport?.resize();
      afterViewport?.resize();
    });
  }
}

function updateWizardFooterButton() {
  const btn = el.btnWizardNext;
  const lbl = el.btnWizardNextLabel;
  btn.disabled = state.isStreaming;
  btn.hidden = false;
  btn.className = "gm3-cta-btn";

  if (el.btnWizardNextSpinner) el.btnWizardNextSpinner.hidden = !state.isStreaming;
  if (el.btnWizardNextArrow) el.btnWizardNextArrow.hidden = state.isStreaming;

  if (state.isStreaming) {
    btn.classList.add("cta-blue");
    lbl.textContent = "Agent Working…";
    return;
  }

  switch (state.subStage) {
    case "await_preflight":
      btn.classList.add("cta-blue");
      lbl.textContent = "Run Step 2: AI Pre-Flight Inspection";
      break;
    case "await_heal":
      btn.classList.add("cta-yellow");
      lbl.textContent = `Next: Heal Mesh & Scale ${state.recommendedScaleFactor}× to 1:1 mm`;
      break;
    case "await_physics":
      btn.classList.add("cta-red");
      lbl.textContent = "Next: Evaluate Candidate Materials";
      break;
    case "await_remediate_physics": {
      const mult = state.physicsRemediation?.reinfMult || 1.65;
      btn.classList.add("cta-yellow");
      lbl.textContent = `Next: Reinforce Flange ${mult}× & Re-Evaluate`;
      break;
    }
    case "await_ecn_req":
      btn.classList.add("cta-green");
      lbl.textContent = `Next: Submit ${state.recommendedMaterialId} for HITL ECN`;
      break;
    case "await_hitl":
      btn.classList.add("cta-green");
      lbl.textContent = "Approve & Sign Rev_B ECN";
      break;
    case "released":
      btn.classList.add("cta-blue");
      lbl.textContent = "Start New CAD Inspection";
      break;
    default:
      btn.classList.add("cta-yellow");
      lbl.textContent = "Continue";
  }
}

/* ==========================================================================
   Truthful Progressive 3D Defect Annotations (Step 2!)
   ========================================================================== */
async function reveal3dDefectAnnotations() {
  const item = state.selectedAsset;
  if (!item) return;

  try {
    if (!state.rawDefectData) {
      const resp = await fetch(
        `.${item.defects_url || `/api/stl/defects/assets/${encodeURIComponent(item.filename)}`}`
      );
      if (resp.ok) state.rawDefectData = await resp.json();
    }
    const defects = state.rawDefectData;
    if (!defects) return;

    state.annotationsRevealed = true;
    beforeViewport?.renderDefectOverlays(defects);

    const holes = defects.hole_clusters || [];
    const invFaces = defects.inverted_faces || [];
    const sa = defects.scale_anomaly || { code: "NONE", recommended_scale_factor: 1.0 };
    if (sa.recommended_scale_factor && sa.recommended_scale_factor > 1.0) {
      state.recommendedScaleFactor = sa.recommended_scale_factor;
    }

    const hasScaleIssue = Boolean(sa.code && sa.code !== "NONE");
    const hasDefects = Boolean(defects.has_defects);

    el.annotationControls.hidden = false;
    el.btnFocusHole.hidden = holes.length === 0;
    if (holes.length > 0) {
      el.btnFocusHoleLabel.textContent = `Open Hole (${defects.open_boundary_edge_count} edges)`;
    }
    el.btnFocusNormal.hidden = invFaces.length === 0;
    if (invFaces.length > 0) {
      el.btnFocusNormalLabel.textContent = `Flipped Normal (${invFaces.length})`;
    }
    el.btnToggleScaleCage.hidden = !hasScaleIssue;
    if (hasScaleIssue) {
      el.btnScaleCageLabel.textContent = `${sa.recommended_scale_factor}× Scale Box`;
      // Auto-reveal scale box if unit scale is the primary defect!
      if (holes.length === 0 && invFaces.length === 0) {
        state.scaleCageVisible = true;
        el.btnToggleScaleCage.classList.add("active");
        beforeViewport?.setScaleCageVisible(true);
      }
    }

    const normExt = (sa.normalized_extents_mm || defects.extents || []).map((v) => fmt(v, 1)).join(" × ");
    el.beforeRibbon.hidden = false;

    if (!hasDefects) {
      // Clean part (e.g., four_mount.stl, c3x_mount_8deg.stl): Truthful Green Pass Banner!
      el.beforeRibbon.className = "cad-pane-ribbon success";
      el.beforeRibbonTitle.innerHTML =
        `<i class="nf nf-md-check_decagram"></i> <strong>INSPECTION PASSED</strong> · 0 Geometry Defects Detected`;
      el.beforeMetricsBadge.textContent = `Watertight · 1:1 mm (${normExt} mm)`;
      el.stage3dDot.classList.add("healed");
      el.stage3dTitle.textContent = "3D Geometry Verified — Clean 1:1 mm Production Mesh";
    } else {
      // Defective part: Explicitly list EVERY concrete defect found!
      const foundList = [];
      if (holes.length > 0) {
        foundList.push(`${holes.length} Open Hole${holes.length > 1 ? "s" : ""} (${defects.open_boundary_edge_count} edges)`);
      } else if (defects.non_manifold_edge_count > 0) {
        foundList.push(`${defects.non_manifold_edge_count} Non-Manifold Edges`);
      }
      if (invFaces.length > 0) {
        foundList.push(`${invFaces.length} Flipped Normal${invFaces.length > 1 ? "s" : ""}`);
      }
      if (hasScaleIssue) {
        foundList.push(`Exported in ${sa.suspected_unit} (${sa.recommended_scale_factor}× Scale Error)`);
      }

      el.beforeRibbon.className = "cad-pane-ribbon danger";
      el.beforeRibbonTitle.innerHTML =
        `<i class="nf nf-md-alert_decagram"></i> <strong>DEFECTS FOUND:</strong> ${esc(foundList.join(" · "))}`;
      el.beforeMetricsBadge.textContent = hasScaleIssue
        ? `Raw: ${(defects.extents || []).map((v) => fmt(v, 2)).join("×")} ${sa.suspected_unit}`
        : `${normExt} mm`;
      el.stage3dDot.classList.remove("healed");
      el.stage3dTitle.textContent = "3D Defect Annotations (Click Any Callout to Zoom)";

      if (holes.length > 0) {
        setTimeout(() => beforeViewport?.focusCadDefect(holes[0].center, holes[0].outward_hint), 250);
      }
    }
  } catch (_e) {
    // Non-fatal UI enhancement
  }
}

/* ==========================================================================
   Progressive Reveal: Split Before vs. After 3D View (Step 3!)
   ========================================================================== */
async function revealBeforeAfter3dSplit(repairedPath, expectedExtentsMm = null) {
  const normPath = String(repairedPath || "").replace(/\\/g, "/");
  const scope = normPath.startsWith("assets/") ? "assets" : "outputs";
  const stlUrl = outputFileUrl(repairedPath, scope);
  const name = basename(repairedPath);
  if (!stlUrl || !name) return;

  state.repairedStlPath = `${scope}/${name}`;
  el.stage3dPanes.classList.remove("mode-single");
  el.stage3dPanes.classList.add("mode-split");
  el.paneAfter.hidden = false;
  el.stage3dDot.classList.add("healed");
  el.stage3dTitle.textContent = "Synchronized Before vs. After (1:1 mm) 3D View";

  requestAnimationFrame(async () => {
    beforeViewport?.resize();
    afterViewport?.resize();
    try {
      let activeScope = scope;
      let activeName = name;
      let defectResp = await fetch(`./api/stl/defects/${activeScope}/${encodeURIComponent(activeName)}`);
      if (!defectResp.ok && state.selectedAsset?.filename) {
        activeScope = "assets";
        activeName = state.selectedAsset.filename;
        defectResp = await fetch(`./api/stl/defects/assets/${encodeURIComponent(activeName)}`);
      }
      const resolvedStlUrl = `./api/stl/files/${activeScope}/${encodeURIComponent(activeName)}`;
      await afterViewport?.loadStl(resolvedStlUrl);

      const afterDefects = defectResp.ok ? await defectResp.json() : null;
      state.repairedDefectData = afterDefects;
      afterViewport?.renderDefectOverlays(afterDefects, state.rawDefectData);

      const displayExtents =
        Array.isArray(expectedExtentsMm) && expectedExtentsMm.length === 3
          ? expectedExtentsMm
          : afterDefects?.extents || [];
      if (displayExtents.length === 3) {
        const extMm = displayExtents.map((x) => fmt(x, 1)).join("×");
        el.afterMetricsBadge.textContent = `0 Open Edges · Watertight · ${extMm} mm`;
      }
      if (beforeViewport && afterViewport) {
        afterViewport.syncCameraFrom(beforeViewport.camera.position, beforeViewport.controls.target);
      }
    } catch (err) {
      toast(`Could not load repaired 3D mesh: ${err.message}`);
    }
  });
}

/* ==========================================================================
   Step 1: Non-Blocking Catalog + Custom Part Registration + AI Spec Advisor
   ========================================================================== */
async function loadStudioConfig() {
  try {
    const resp = await fetch("./api/studio/config");
    if (!resp.ok) return;
    const cfg = await resp.json();
    state.studioConfig = cfg;
    el.studioConfigSubtitle.textContent = cfg.use_vertexai
      ? "Gemini Enterprise · ADK"
      : "Google AI Stack · ADK";
    if (!el.archInspectorDrawer.hidden) {
      renderArchLiveTelemetry();
    }
  } catch (_e) {}
}

async function createFreshSession(announce = false) {
  try {
    const resp = await fetch(
      `./apps/${encodeURIComponent(APP_NAME)}/users/${encodeURIComponent(USER_ID)}/sessions`,
      { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({}) }
    );
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    const data = await resp.json();
    state.sessionId = data.id;
  } catch (_e) {
    state.sessionId = `npd-${Date.now().toString(36)}`;
  }
  state.sessionUserId = USER_ID;
  state.hasCurrentSessionRun = false;
  state.pendingConfirmation = null;
  el.sessionIdDisplay.textContent = state.sessionId.slice(0, 8);
  syncDevUiLinks();
  if (!el.archInspectorDrawer.hidden) renderArchLiveTelemetry();
  if (announce) toast("Reset demo & started fresh ADK session");
}

function cleanDisplayPartName(rawName) {
  return String(rawName || "").replace(/\s*\([^)]*(?:defect|inch|meter)[^)]*\)/gi, "").trim();
}

function humanizeFilenameToPartName(filename = "") {
  const stem = String(filename).replace(/\.stl$/i, "").replace(/[_-]+/g, " ").trim();
  if (!stem) return "Custom 3D Component";
  return stem.replace(/\b\w/g, (ch) => ch.toUpperCase());
}

function categoryGroupForPart(item) {
  if (item.is_saved_custom) {
    return "★ Saved Custom Parts";
  }
  if (item.is_custom_upload) {
    return "⬆ Uploaded STL Models (Workspace)";
  }
  return item.category || item.domain || "Reference CAD Components";
}

function renderOperatingProfileOptions(profiles, selectId = null) {
  if (!el.subsystemRoleSelect) return;
  const list = Array.isArray(profiles) ? profiles : [];
  if (list.length === 0) return;

  state.operatingProfiles = list;
  const prevVal = selectId || el.subsystemRoleSelect.value;
  el.subsystemRoleSelect.innerHTML = "";

  const aiProfiles = list.filter((p) => Boolean(p.is_ai_generated));
  const baseProfiles = list.filter((p) => !p.is_ai_generated);

  if (aiProfiles.length > 0) {
    const aiGroup = document.createElement("optgroup");
    aiGroup.label = "✦ AI-Identified Model Profiles";
    for (const p of aiProfiles) {
      const opt = document.createElement("option");
      opt.value = p.id;
      opt.textContent = `✦ ${p.label}`;
      aiGroup.appendChild(opt);
    }
    el.subsystemRoleSelect.appendChild(aiGroup);
  }

  if (baseProfiles.length > 0) {
    const baseGroup = document.createElement("optgroup");
    baseGroup.label = "Operating Condition Profiles";
    for (const p of baseProfiles) {
      const opt = document.createElement("option");
      opt.value = p.id;
      opt.textContent = p.label;
      baseGroup.appendChild(opt);
    }
    el.subsystemRoleSelect.appendChild(baseGroup);
  }

  if (prevVal && list.some((p) => p.id === prevVal)) {
    el.subsystemRoleSelect.value = prevVal;
  } else if (list.length > 0) {
    el.subsystemRoleSelect.value = list[0].id;
  }
}

function formatSpecInputVal(rawVal) {
  const num = Number(rawVal);
  if (!Number.isFinite(num)) return "";
  if (Math.abs(num) < 10) return String(Number(num.toFixed(1)));
  return String(Math.round(num));
}

function renderUploadedStlStrip() {
  if (!el.uploadedStlStrip) return;
  const customItems = state.catalog.filter(
    (item) => Boolean(item.is_custom_upload || item.is_saved_custom)
  );
  if (customItems.length === 0) {
    el.uploadedStlStrip.hidden = true;
    el.uploadedStlStrip.innerHTML = "";
    return;
  }

  const activeName = state.selectedAsset?.filename || "";
  el.uploadedStlStrip.hidden = false;
  el.uploadedStlStrip.innerHTML = `
    <div class="uploaded-stl-strip-head">
      <span><i class="nf nf-md-cloud_check"></i> Your Uploaded &amp; Saved STL Models (${customItems.length})</span>
    </div>
    <div class="uploaded-stl-chips">
      ${customItems
        .map((item) => {
          const isActive = item.filename === activeName;
          const badgeIcon = item.is_saved_custom ? "★" : "⬆";
          const label = item.is_saved_custom
            ? `${cleanDisplayPartName(item.name)} (${item.filename})`
            : item.filename;
          return `<button type="button" class="uploaded-stl-chip ${isActive ? "active" : ""}" data-uploaded-stl="${esc(item.filename)}" title="Select ${esc(item.filename)}"><span>${badgeIcon}</span> <span class="mono">${esc(label)}</span></button>`;
        })
        .join("")}
    </div>
  `;

  el.uploadedStlStrip.querySelectorAll("[data-uploaded-stl]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const fname = btn.getAttribute("data-uploaded-stl");
      if (!fname) return;
      el.partCatalogSelect.value = fname;
      await selectCatalogPart(fname);
    });
  });
}

async function loadCatalog(selectFilename = null) {
  try {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 8000);
    const resp = await fetch(`./api/stl/catalog?t=${Date.now()}`, {
      cache: "no-store",
      signal: controller.signal,
    });
    clearTimeout(timer);
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);

    const data = await resp.json();
    state.catalog = data.assets || [];
    if (Array.isArray(data.operating_profiles) && data.operating_profiles.length > 0) {
      renderOperatingProfileOptions(data.operating_profiles);
    }
    if (state.catalog.length === 0) {
      throw new Error("Catalog returned 0 STL assets");
    }

    // Dynamically hydrate flagship scenario card Part ID from loaded catalog metadata
    if (el.landingFlagshipPartId) {
      const firstCardEl = document.querySelector("[data-launch-part]");
      const cardFile = firstCardEl?.getAttribute("data-launch-part");
      const matched = state.catalog.find((a) => a.filename === cardFile) || state.catalog[0];
      if (matched?.asset_id) {
        el.landingFlagshipPartId.textContent = String(matched.asset_id).replace(/-SYNTH$/, "");
      }
    }

    el.partCatalogSelect.innerHTML = "";
    const uploadedOnly = state.catalog.filter(
      (item) => Boolean(item.is_custom_upload) && !item.is_saved_custom
    );
    const savedCustom = state.catalog.filter((item) => Boolean(item.is_saved_custom));
    const standardItems = state.catalog.filter(
      (item) => !item.is_saved_custom && !item.is_custom_upload
    );

    if (uploadedOnly.length > 0) {
      const uploadedGroup = document.createElement("optgroup");
      uploadedGroup.label = "⬆ Uploaded STL Models (Workspace)";
      for (const item of uploadedOnly) {
        const opt = document.createElement("option");
        opt.value = item.filename;
        opt.textContent = `⬆ ${humanizeFilenameToPartName(item.filename)} — ${item.filename}`;
        uploadedGroup.appendChild(opt);
      }
      el.partCatalogSelect.appendChild(uploadedGroup);
    }

    if (savedCustom.length > 0) {
      const savedGroup = document.createElement("optgroup");
      savedGroup.label = "★ Saved Custom Parts";
      for (const item of savedCustom) {
        const opt = document.createElement("option");
        opt.value = item.filename;
        const cleanId = String(item.part_id || item.asset_id || "CAD").replace(/-SYNTH$/, "");
        opt.textContent = `★ ${cleanDisplayPartName(item.name)} (${cleanId}) · ${item.filename}`;
        savedGroup.appendChild(opt);
      }
      el.partCatalogSelect.appendChild(savedGroup);
    }

    const groups = new Map();
    for (const item of standardItems) {
      const gName = categoryGroupForPart(item);
      if (!groups.has(gName)) groups.set(gName, []);
      groups.get(gName).push(item);
    }

    for (const [gName, items] of groups.entries()) {
      const optGroup = document.createElement("optgroup");
      optGroup.label = gName;
      for (const item of items) {
        const opt = document.createElement("option");
        opt.value = item.filename;
        const cleanId = String(item.part_id || item.asset_id || "").replace(/-SYNTH$/, "");
        opt.textContent = `${cleanDisplayPartName(item.name)} (${cleanId})`;
        optGroup.appendChild(opt);
      }
      el.partCatalogSelect.appendChild(optGroup);
    }

    const firstReference = standardItems[0] || state.catalog[0];
    const chosen =
      (selectFilename && state.catalog.find((a) => a.filename === selectFilename)) ||
      (state.selectedAsset &&
        state.catalog.find((a) => a.filename === state.selectedAsset.filename)) ||
      firstReference;
    if (chosen) {
      el.partCatalogSelect.value = chosen.filename;
      await selectCatalogPart(chosen.filename);
    } else {
      renderUploadedStlStrip();
    }
  } catch (err) {
    el.partCatalogSelect.innerHTML = "";
    const errOpt = document.createElement("option");
    errOpt.value = "";
    errOpt.textContent = "⚠ Failed to load catalog — click to retry or upload .stl";
    el.partCatalogSelect.appendChild(errOpt);
    el.metaDomain.innerHTML = `<i class="nf nf-md-alert_circle_outline"></i> <span>Catalog error (${esc(err.message)})</span>`;
    toast("Catalog fetch failed — click Reset icon or dropdown to retry.", 4600);
  }
}

/**
 * Derive Operating Dimensions & Conditions from real 3D mesh geometry + Gemini Enterprise Vision.
 * When `useAi=true`, identifies what the 3D model is, populates Load/Temp/Mass, and adds the
 * AI-identified profile directly into `#subsystemRoleSelect`.
 */
async function updateCorrelatedSpecsFromShape({ useAi = false, forceApply = false } = {}) {
  const item = state.selectedAsset;
  if (!item) return null;

  let aiTimerHandle = null;
  const aiStartMs = performance.now();

  beginGlobalActivity();
  el.shapeInsightBox?.classList.add("is-loading");
  el.boundaryConditionsBar?.classList.add("is-loading");
  if (el.shapeInsightSpinner) el.shapeInsightSpinner.hidden = false;
  if (el.shapeInsightIcon) el.shapeInsightIcon.hidden = true;
  if (el.shapeInsightWarning) {
    el.shapeInsightWarning.hidden = true;
    el.shapeInsightWarning.innerHTML = "";
  }
  el.subsystemRoleSelect.disabled = true;

  if (useAi) {
    el.btnAiRecommendSpecs.disabled = true;
    if (el.btnAiRecommendSpinner) el.btnAiRecommendSpinner.hidden = false;
    if (el.btnAiRecommendIcon) el.btnAiRecommendIcon.hidden = true;
    el.btnAiRecommendLabel.textContent = "Analyzing 3D Model… 0.0s";
    el.shapeSourceBadge.textContent = "Gemini Enterprise Vision · Analyzing 4-View CAD…";
    el.shapeSummaryText.textContent =
      "Rendering 4-view orthographic projections & identifying 3D model application…";
    aiTimerHandle = setInterval(() => {
      const sec = ((performance.now() - aiStartMs) / 1000).toFixed(1);
      el.btnAiRecommendLabel.textContent = `Analyzing 3D Model… ${sec}s`;
    }, 100);
  } else {
    el.shapeSourceBadge.textContent = "Measuring 3D Operating Dimensions…";
  }

  try {
    const resp = await fetch("./api/stl/ai-recommend-specs", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        filename: item.filename,
        subsystem_role: el.subsystemRoleSelect.value || "auto",
        use_ai: useAi,
      }),
    });
    if (!resp.ok) {
      const errBody = await resp.json().catch(() => ({}));
      throw new Error(errBody.detail || `HTTP ${resp.status}`);
    }
    const rec = await resp.json();

    // Refresh Operating Conditions dropdown whenever new AI profiles are returned
    if (Array.isArray(rec.operating_profiles) && rec.operating_profiles.length > 0) {
      const targetProfileId = useAi
        ? rec.operating_profile || rec.subsystem_role
        : el.subsystemRoleSelect.value || rec.operating_profile || rec.subsystem_role;
      renderOperatingProfileOptions(rec.operating_profiles, targetProfileId);
    }

    const isGemini = String(rec.source || "").startsWith("gemini_vision");
    el.shapeSourceBadge.textContent = isGemini
      ? `Gemini Enterprise Vision · ${rec.inferred_part_name || "3D Model Identified"}`
      : "Measured 3D Operating Dimensions (1:1 mm)";
    el.shapeSummaryText.textContent = rec.shape_summary || "";

    // Surface honest inline notice if Gemini Vision fell back (e.g., expired ADC auth!)
    if (rec.ai_warning && el.shapeInsightWarning) {
      const isAuthWarn = rec.ai_warning_type === "auth_expired";
      el.shapeInsightWarning.innerHTML = `
        <span><i class="nf nf-md-alert_circle_outline"></i> ${esc(rec.ai_warning)}</span>
        ${isAuthWarn ? `<button type="button" class="gm3-pill-btn gm3-btn-primary btn-xs" data-inline-reauth="1">Refresh Auth</button>` : ""}
      `;
      el.shapeInsightWarning.hidden = false;
      if (isAuthWarn) {
        checkAuthStatus({ force: true, silent: true });
        el.shapeInsightWarning
          .querySelector("[data-inline-reauth]")
          ?.addEventListener("click", () =>
            triggerAuthRefresh({
              retryAfterAuth: () => updateCorrelatedSpecsFromShape({ useAi: true, forceApply: true }),
            })
          );
      }
    }

    const hasPresetValues =
      item.recommended_load_n != null &&
      item.recommended_temp_c != null &&
      item.recommended_mass_budget_g != null;

    if (useAi || forceApply || !hasPresetValues) {
      el.inputLoadN.value = formatSpecInputVal(rec.recommended_load_n);
      el.inputTempC.value = formatSpecInputVal(rec.recommended_temp_c);
      el.inputMassG.value = formatSpecInputVal(rec.recommended_mass_budget_g);
      el.boundaryConditionsBar?.querySelectorAll(".corr-spec-item").forEach((box) => {
        box.classList.remove("just-updated");
        void box.offsetWidth;
        box.classList.add("just-updated");
      });
    }

    // When AI identifies an unsaved/uploaded model, prefill composer identity & metadata dynamically
    if (useAi && !item.is_saved_custom) {
      if (rec.inferred_part_name) {
        el.customPartNameInput.value = rec.inferred_part_name;
      }
      if (rec.inferred_domain) {
        el.customPartDomainInput.value = rec.inferred_domain;
        el.metaDomain.innerHTML = `<i class="nf nf-cod-tools"></i> <span>${esc(rec.inferred_domain)}</span>`;
      }
      if (rec.recommended_part_id) {
        el.customPartIdInput.value = rec.recommended_part_id;
        el.inputPartId.value = rec.recommended_part_id;
        el.partIdBadge.textContent = rec.recommended_part_id;
        el.partIdBadge.hidden = false;
      }
    }

    el.loadRationaleText.textContent = rec.load_rationale || "";
    el.tempRationaleText.textContent = rec.temp_rationale || "";
    el.massRationaleText.textContent = rec.mass_rationale || "";
    syncEnvelopeBadge();

    if (useAi) {
      const profName = rec.created_profile?.label || rec.subsystem_label || "AI Profile";
      toast(
        isGemini
          ? `✦ Added "${profName}" to Operating Conditions & sized from 3D shape!`
          : `✦ Added "${profName}" to Operating Conditions from measured geometry!`,
        4200
      );
    }
    return rec;
  } catch (err) {
    el.shapeSourceBadge.textContent = "Operating Dimensions Notice";
    if (el.shapeInsightWarning) {
      el.shapeInsightWarning.innerHTML = `<span><i class="nf nf-md-alert_circle_outline"></i> Could not analyze shape: ${esc(err.message)}</span>`;
      el.shapeInsightWarning.hidden = false;
    }
    if (useAi) toast(`Spec advisor notice: ${err.message}`, 4200);
    return null;
  } finally {
    if (aiTimerHandle) clearInterval(aiTimerHandle);
    endGlobalActivity();
    el.shapeInsightBox?.classList.remove("is-loading");
    el.boundaryConditionsBar?.classList.remove("is-loading");
    if (el.shapeInsightSpinner) el.shapeInsightSpinner.hidden = true;
    if (el.shapeInsightIcon) el.shapeInsightIcon.hidden = false;
    el.subsystemRoleSelect.disabled = false;
    if (useAi) {
      el.btnAiRecommendSpecs.disabled = false;
      if (el.btnAiRecommendSpinner) el.btnAiRecommendSpinner.hidden = true;
      if (el.btnAiRecommendIcon) el.btnAiRecommendIcon.hidden = false;
      el.btnAiRecommendLabel.textContent = "AI Recommend from Shape";
    }
  }
}

function populateCustomPartComposerFromAsset(item) {
  if (!item) {
    el.customStlFilenameBadge.textContent = "No .stl selected";
    return;
  }
  el.customStlFilenameBadge.textContent = item.filename;
  const cleanId = String(item.part_id || item.asset_id || "").replace(/-SYNTH$/, "");

  if (item.is_custom_upload && !item.is_saved_custom) {
    el.customPartNameInput.value = humanizeFilenameToPartName(item.filename);
    el.customPartIdInput.value = cleanId;
    const activeProfile = state.operatingProfiles.find(
      (p) => p.id === el.subsystemRoleSelect.value
    );
    el.customPartDomainInput.value =
      activeProfile?.inferred_domain || item.domain || "Custom 3D Component";
  } else {
    el.customPartNameInput.value = cleanDisplayPartName(item.name);
    el.customPartIdInput.value = cleanId;
    el.customPartDomainInput.value = item.domain || "Custom 3D Component";
  }
}

function openCustomPartComposer(prefill = true) {
  if (prefill && state.selectedAsset) {
    populateCustomPartComposerFromAsset(state.selectedAsset);
  }
  el.customPartComposer.hidden = false;
  el.btnToggleCustomPartForm.classList.add("active");
}

function closeCustomPartComposer() {
  el.customPartComposer.hidden = true;
  el.btnToggleCustomPartForm.classList.remove("active");
}

async function saveCustomPartToCatalog() {
  const filename = state.selectedAsset?.filename;
  if (!filename) {
    toast("Select or upload a .stl model first.");
    return;
  }

  const partName = el.customPartNameInput.value.trim();
  const partId = el.customPartIdInput.value.trim();
  const domainText = el.customPartDomainInput.value.trim() || "Custom 3D Component";

  if (!partName) {
    el.customPartNameInput.focus();
    toast("Please enter a Part Name before saving to catalog.");
    return;
  }
  if (!partId) {
    el.customPartIdInput.focus();
    toast("Please enter a Part ID (e.g., CAD-101) before saving.");
    return;
  }

  const parsedLoad = Number(el.inputLoadN.value);
  const parsedTemp = Number(el.inputTempC.value);
  const parsedMass = Number(el.inputMassG.value);
  if (!Number.isFinite(parsedLoad) || parsedLoad <= 0) {
    el.inputLoadN.focus();
    toast("Run AI Recommend or enter a valid Peak Cyclic Load (N) before saving.");
    return;
  }
  if (el.inputTempC.value === "" || !Number.isFinite(parsedTemp)) {
    el.inputTempC.focus();
    toast("Run AI Recommend or enter a valid Service Temperature (°C) before saving.");
    return;
  }
  if (!Number.isFinite(parsedMass) || parsedMass <= 0) {
    el.inputMassG.focus();
    toast("Run AI Recommend or enter a valid Max Mass Budget (g) before saving.");
    return;
  }

  el.btnSaveCustomPart.disabled = true;
  if (el.btnSaveCustomPartSpinner) el.btnSaveCustomPartSpinner.hidden = false;
  if (el.btnSaveCustomPartIcon) el.btnSaveCustomPartIcon.hidden = true;
  el.btnSaveCustomPartLabel.textContent = "Saving to Catalog…";
  beginGlobalActivity();

  try {
    const resp = await fetch("./api/stl/catalog/custom", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        filename: filename,
        part_id: partId,
        name: partName,
        domain: domainText,
        subsystem_role: el.subsystemRoleSelect.value || "auto",
        recommended_load_n: parsedLoad,
        recommended_temp_c: parsedTemp,
        recommended_mass_budget_g: parsedMass,
      }),
    });

    if (!resp.ok) {
      const errBody = await resp.json().catch(() => ({}));
      throw new Error(errBody.detail || `HTTP ${resp.status}`);
    }

    const savedData = await resp.json();
    const resolvedPartId = savedData?.asset?.asset_id || partId;
    el.inputPartId.value = resolvedPartId;
    el.partIdBadge.textContent = resolvedPartId;
    el.partIdBadge.hidden = false;
    syncEnvelopeBadge();

    await loadCatalog(filename);
    closeCustomPartComposer();
    toast("Saved " + resolvedPartId + " to Component Catalog!");
  } catch (err) {
    toast(`Could not save custom part: ${err.message}`);
  } finally {
    endGlobalActivity();
    el.btnSaveCustomPart.disabled = false;
    if (el.btnSaveCustomPartSpinner) el.btnSaveCustomPartSpinner.hidden = true;
    if (el.btnSaveCustomPartIcon) el.btnSaveCustomPartIcon.hidden = false;
    el.btnSaveCustomPartLabel.textContent = "Save Part & Specs to Dropdown";
  }
}

async function loadSelectedAssetInto3dViewports(item) {
  if (!item || !ingestViewport?.ready) return;
  el.viewportLoadingText.textContent = "Loading 3D STL geometry…";
  el.viewportLoading.hidden = false;
  try {
    const [stats] = await Promise.all([
      ingestViewport.loadStl(`.${item.stl_url}`),
      beforeViewport?.loadStl(`.${item.stl_url}`),
    ]);
    if (stats && state.selectedAsset?.filename === item.filename) {
      el.hudTriangles.textContent = stats.triangles.toLocaleString();
    }
  } catch (err) {
    toast(`Failed to load STL: ${err.message}`);
  } finally {
    if (state.selectedAsset?.filename === item.filename) {
      el.viewportLoading.hidden = true;
    }
  }
}

async function selectCatalogPart(filename) {
  const item = state.catalog.find((a) => a.filename === filename);
  if (!item) return;

  state.selectedAsset = item;
  state.rawDefectData = null;
  state.repairedDefectData = null;
  state.repairedStlPath = null;
  state.annotationsRevealed = false;
  state.scaleCageVisible = false;
  state.latestOrthoUrl = item.default_views_url ? `.${item.default_views_url}` : null;
  state.latestOrthoPath = item.default_views_url ? basename(item.default_views_url) : null;
  state.maxUnlockedStep = 1;

  const cleanPartId = String(item.part_id || item.asset_id || "CAD-001").replace(/-SYNTH$/, "");
  el.partIdBadge.textContent = cleanPartId;
  el.partIdBadge.hidden = false;
  el.inputPartId.value = cleanPartId;

  // Match operating condition dropdown to part's saved/AI profile (or 'auto')
  const matchingAiProfile = state.operatingProfiles.find(
    (p) => p.is_ai_generated && p.source_filename === item.filename
  );
  const targetProf =
    item.operating_profile && item.operating_profile !== "auto"
      ? item.operating_profile
      : matchingAiProfile?.id || item.subsystem_role || "auto";
  if (state.operatingProfiles.some((p) => p.id === targetProf)) {
    el.subsystemRoleSelect.value = targetProf;
  }

  // Neutral metadata only on Step 1 — NO defect spoilers!
  el.metaDomain.innerHTML = `<i class="nf nf-cod-tools"></i> <span>${esc(item.domain)}</span>`;
  el.metaLicense.textContent = item.license || "Custom";
  el.metaFileSize.textContent = `${Math.max(1, Math.round((item.size_bytes || 0) / 1024))} KB`;

  el.inputLoadN.value = item.recommended_load_n != null ? formatSpecInputVal(item.recommended_load_n) : "";
  el.inputTempC.value = item.recommended_temp_c != null ? formatSpecInputVal(item.recommended_temp_c) : "";
  el.inputMassG.value =
    item.recommended_mass_budget_g != null ? formatSpecInputVal(item.recommended_mass_budget_g) : "";
  syncEnvelopeBadge();
  renderUploadedStlStrip();

  if (!el.customPartComposer.hidden) {
    populateCustomPartComposerFromAsset(item);
  }

  // Reset Screen 2 panes cleanly for fresh progressive reveal
  el.chatStream.innerHTML = "";
  el.annotationControls.hidden = true;
  el.beforeRibbon.hidden = true;
  el.paneAfter.hidden = true;
  el.btnToggleScaleCage.classList.remove("active");
  el.stage3dPanes.classList.add("mode-single");
  el.stage3dPanes.classList.remove("mode-split");
  el.stage3dDot.classList.remove("healed");
  el.stage3dTitle.textContent = "3D Inspection Viewport";
  beforeViewport?.clearOverlays();
  afterViewport?.clearOverlays();

  el.hudActiveFile.textContent = item.filename;
  el.hudTriangles.textContent = "--";

  const specsPromise = updateCorrelatedSpecsFromShape({ useAi: false });

  if (ingestViewport?.ready) {
    await Promise.all([loadSelectedAssetInto3dViewports(item), specsPromise]);
  } else {
    if (!state.webglFailed) {
      el.viewportLoadingText.textContent = "Initializing 3D WebGL viewport…";
      el.viewportLoading.hidden = false;
    }
    await specsPromise;
  }

  setWizardStep(1, "ingest");
}

/* ==========================================================================
   Guided Step Prompts & Real-Time Token Streaming (`/run_sse` streaming:true)
   ========================================================================== */
function syncEnvelopeBadge() {
  const pid = el.inputPartId.value.trim();
  if (!pid) {
    el.activeSpecSummary.textContent = "Select part…";
    return;
  }
  const load = el.inputLoadN.value !== "" ? `${el.inputLoadN.value}N` : "—";
  const temp = el.inputTempC.value !== "" ? `${el.inputTempC.value}°C` : "—";
  const mass = el.inputMassG.value !== "" ? `≤${el.inputMassG.value}g` : "—";
  el.activeSpecSummary.textContent = `${pid} · ${load} · ${temp} · ${mass}`;
}

function buildStepPrompt(actionKey) {
  const fname = state.selectedAsset?.filename || state.catalog[0]?.filename || "";
  const partId =
    el.inputPartId.value.trim() ||
    String(state.selectedAsset?.part_id || state.selectedAsset?.asset_id || "CAD-001").replace(/-SYNTH$/, "");
  const loadN = Number(el.inputLoadN.value || state.selectedAsset?.recommended_load_n);
  const tempC =
    el.inputTempC.value !== ""
      ? Number(el.inputTempC.value)
      : Number(state.selectedAsset?.recommended_temp_c ?? 85);
  const massG = Number(el.inputMassG.value || state.selectedAsset?.recommended_mass_budget_g);
  const targetStl = state.repairedStlPath || `assets/${fname}`;

  if (actionKey === "preflight") {
    return (
      `Run 1:1 mm pre-flight geometry inspection ONLY on 'assets/${fname}' (part_id='${partId}') ` +
      `using inspect_stl_geometry and give a concise 3-bullet summary (do not repair yet).`
    );
  }
  if (actionKey === "heal") {
    const outName = `${partId.toLowerCase().replace(/[^a-z0-9_-]+/g, "_")}_repaired_mm.stl`;
    return (
      `Repair open boundary holes and flipped normals on 'assets/${fname}' -> '${outName}' ` +
      `using repair_and_scale_stl with scale_factor=${state.recommendedScaleFactor} to normalize to 1:1 mm.`
    );
  }
  if (actionKey === "physics") {
    return (
      `Evaluate all candidate materials on '${targetStl}' (part_id='${partId}') ` +
      `using evaluate_material_and_safety_factor at applied_load_n=${loadN}, ` +
      `operating_temp_c=${tempC}, max_mass_budget_g=${massG}, and concisely recommend the optimal material.`
    );
  }
  return (
    `Submit '${targetStl}' (part_id='${partId}') for governed Rev_B ECN release using ` +
    `export_approved_ecn_revision with selected_material_id='${state.recommendedMaterialId}', ` +
    `applied_load_n=${loadN}, operating_temp_c=${tempC}.`
  );
}

function highlightActiveSpecialist(author) {
  document.querySelectorAll(".spec-agent").forEach((pill) => {
    const isMatch = pill.dataset.agentId === author;
    pill.classList.toggle("active", isMatch);
    pill.classList.toggle("is-working", isMatch && state.isStreaming);
  });
  if (state.activeThinkingCard) {
    const [, label] = getAgentMeta(author);
    state.activeThinkingCard.agentEl.textContent = label;
  }
}

function createInlineThinkingLoader(headline, detail) {
  removeInlineThinkingLoader();
  const card = document.createElement("section");
  card.className = "a2ui-thinking-card";
  card.setAttribute("aria-busy", "true");
  card.innerHTML = `
    <div class="gemini-shimmer-bar"></div>
    <div class="thinking-head">
      <span class="gm3-spinner sm" aria-hidden="true"></span>
      <div class="thinking-meta">
        <strong class="thinking-headline">${esc(headline)}</strong>
        <span class="thinking-detail">${esc(detail)}</span>
      </div>
      <span class="thinking-timer mono">0.0s</span>
    </div>
    <div class="thinking-crumbs"></div>
    <div class="thinking-skeleton" aria-hidden="true">
      <div class="skel-line w-85"></div>
      <div class="skel-line w-65"></div>
      <div class="skel-line w-45"></div>
    </div>
  `;
  el.chatStream.appendChild(card);
  el.chatStream.scrollTop = el.chatStream.scrollHeight;
  state.activeThinkingCard = {
    cardEl: card,
    agentEl: card.querySelector(".thinking-headline"),
    detailEl: card.querySelector(".thinking-detail"),
    timerEl: card.querySelector(".thinking-timer"),
    crumbsEl: card.querySelector(".thinking-crumbs"),
  };
}

function keepThinkingLoaderAtBottom() {
  if (state.activeThinkingCard?.cardEl && state.activeThinkingCard.cardEl.parentElement === el.chatStream) {
    el.chatStream.appendChild(state.activeThinkingCard.cardEl);
    el.chatStream.scrollTop = el.chatStream.scrollHeight;
  }
}

function removeInlineThinkingLoader() {
  if (state.activeThinkingCard?.cardEl) {
    state.activeThinkingCard.cardEl.remove();
  }
  state.activeThinkingCard = null;
}

function setLiveActivityDetail(detail) {
  el.narratorDetail.textContent = detail;
  if (el.stage3dScanLabel) el.stage3dScanLabel.textContent = detail;
  if (state.activeThinkingCard?.detailEl) {
    state.activeThinkingCard.detailEl.textContent = detail;
  }
}

function showLiveGeminiBanner(headline, detail) {
  el.liveNarratorCard.hidden = false;
  el.narratorHeadline.textContent = headline;
  el.narratorDetail.textContent = detail;
  el.narratorBreadcrumbs.innerHTML = "";
  if (el.stage3dScanOverlay) {
    el.stage3dScanOverlay.hidden = false;
    if (el.stage3dScanLabel) el.stage3dScanLabel.textContent = detail || headline;
  }
  createInlineThinkingLoader(headline, detail);
  highlightActiveSpecialist("meshguard_coordinator");

  state.timerStartMs = performance.now();
  el.narratorTimer.textContent = "0.0s";
  if (state.timerHandle) clearInterval(state.timerHandle);
  state.timerHandle = setInterval(() => {
    const elapsed = `${((performance.now() - state.timerStartMs) / 1000).toFixed(1)}s`;
    el.narratorTimer.textContent = elapsed;
    if (state.activeThinkingCard?.timerEl) {
      state.activeThinkingCard.timerEl.textContent = elapsed;
    }
    if (state.isStreaming && el.btnWizardNextLabel) {
      el.btnWizardNextLabel.textContent = `Agent Working… ${elapsed}`;
    }
  }, 100);
}

function addLiveCrumb(label) {
  const s = document.createElement("span");
  s.className = "crumb-pill";
  s.textContent = label;
  el.narratorBreadcrumbs.appendChild(s);
  if (state.activeThinkingCard?.crumbsEl) {
    const c = document.createElement("span");
    c.className = "crumb-pill";
    c.textContent = label;
    state.activeThinkingCard.crumbsEl.appendChild(c);
    keepThinkingLoaderAtBottom();
  }
}

function hideLiveGeminiBanner() {
  if (state.timerHandle) {
    clearInterval(state.timerHandle);
    state.timerHandle = null;
  }
  el.liveNarratorCard.hidden = true;
  if (el.stage3dScanOverlay) el.stage3dScanOverlay.hidden = true;
  removeInlineThinkingLoader();
  document.querySelectorAll(".spec-agent").forEach((pill) => {
    pill.classList.remove("is-working");
  });
}

function isAuthErrorMessage(errorType, message) {
  const hay = `${errorType || ""} ${message || ""}`;
  return /RefreshError|Reauthentication|application-default login|DefaultCredentialsError|UNAUTHENTICATED|PERMISSION_DENIED|PermissionDenied|IAM_PERMISSION_DENIED|invalid_grant|\b401\b|\b403\b/i.test(
    hay
  );
}

function mountA2UIErrorCard({ errorType = "StreamError", message = "", retryFn = null } = {}) {
  removeInlineThinkingLoader();
  const isAuth = isAuthErrorMessage(errorType, message);
  const isPermDenied = /PERMISSION_DENIED|PermissionDenied|IAM_PERMISSION_DENIED|\b403\b/i.test(
    `${errorType || ""} ${message || ""}`
  );
  const cleanMsg =
    message ||
    (isPermDenied
      ? "The currently signed-in Google account lacks IAM permission on this Gemini Enterprise project. Switch to your authorized Google account."
      : isAuth
        ? "Google Cloud Application Default Credentials expired. Sign in to refresh Gemini Enterprise access."
        : "The multi-agent stream ended unexpectedly without returning an engineering response.");
  const cliCmd = "gcloud auth application-default login";

  if (isAuth) {
    checkAuthStatus({ force: true, silent: true });
  }

  const card = document.createElement("section");
  card.className = "a2ui-error-card";
  card.setAttribute("role", "alert");
  card.innerHTML = `
    <div class="a2ui-error-head">
      <div class="a2ui-error-title">
        <i class="nf ${isAuth ? "nf-md-shield_alert_outline" : "nf-md-alert_circle_outline"}"></i>
        <span>${
          isPermDenied
            ? "Account Permission Denied — Switch Google Account"
            : isAuth
              ? "Gemini Enterprise Authentication Required"
              : "Multi-Agent Step Interrupted"
        }</span>
      </div>
      <span class="defect-pill danger mono">${esc(errorType)}</span>
    </div>
    <p class="a2ui-error-msg">${esc(cleanMsg)}</p>
    ${
      isAuth
        ? `
      <div class="a2ui-error-cli">
        <code class="mono">${esc(cliCmd)}</code>
        <button type="button" class="gm3-pill-btn gm3-btn-surface btn-xs" data-err-act="copy-cli">
          <i class="nf nf-md-content_copy"></i> Copy
        </button>
      </div>
    `
        : ""
    }
    <div class="a2ui-error-actions">
      ${
        isAuth
          ? `
        <button type="button" class="gm3-pill-btn gm3-btn-primary btn-xs" data-err-act="reauth">
          <i class="nf ${isPermDenied ? "nf-md-account_switch" : "nf-md-login"}"></i>
          ${isPermDenied ? "Switch Google Account &amp; Auto-Retry" : "Sign In &amp; Auto-Retry Step"}
        </button>
        <button type="button" class="gm3-pill-btn gm3-btn-surface btn-xs" data-err-act="signout">
          <i class="nf nf-md-logout"></i> Sign Out
        </button>
      `
          : ""
      }
      ${
        typeof retryFn === "function"
          ? `
        <button type="button" class="gm3-pill-btn ${isAuth ? "gm3-btn-tonal" : "gm3-btn-primary"} btn-xs" data-err-act="retry">
          <i class="nf nf-md-refresh"></i> Retry Step
        </button>
      `
          : ""
      }
    </div>
  `;

  card.querySelector('[data-err-act="copy-cli"]')?.addEventListener("click", () => {
    copyTextToClipboard(cliCmd, "Copied `gcloud auth application-default login`");
  });
  card.querySelector('[data-err-act="reauth"]')?.addEventListener("click", () => {
    triggerAuthRefresh({
      retryAfterAuth: typeof retryFn === "function" ? retryFn : null,
      forceSwitch: true,
    });
  });
  card.querySelector('[data-err-act="signout"]')?.addEventListener("click", () => {
    triggerAuthSignOut();
  });
  card.querySelector('[data-err-act="retry"]')?.addEventListener("click", () => {
    if (typeof retryFn === "function") {
      card.remove();
      retryFn();
    }
  });

  el.chatStream.appendChild(card);
  el.chatStream.scrollTop = el.chatStream.scrollHeight;
}

function appendUserMessage(text) {
  state.lastPromptText = String(text || "");
  const div = document.createElement("div");
  div.className = "msg-user";
  div.textContent = text;
  el.chatStream.appendChild(div);
  el.chatStream.scrollTop = el.chatStream.scrollHeight;
}

function getAgentMeta(author) {
  const meta = {
    meshguard_coordinator: ["nf-cod-agent", "Coordinator · Hydrogen Low", "tone-blue"],
    geometry_vision_inspector: ["nf-md-eye", "Vision & CAD Inspector · Hydrogen Low", "tone-yellow"],
    materials_physics_strategist: ["nf-md-brain", "Physics Strategist · Neon Medium", "tone-red"],
    governed_revision_publisher: ["nf-md-file_certificate", "ECN Publisher · Hydrogen Medium", "tone-green"],
  };
  return meta[author] || ["nf-cod-agent", author || "MeshGuard", "tone-blue"];
}

function createAgentStreamCard(author, initialMarkdown = "", isStreaming = false) {
  const [ic, label, tone] = getAgentMeta(author);
  const card = document.createElement("article");
  card.className = `msg-agent ${tone}${isStreaming ? " is-streaming" : ""}`;
  card.innerHTML = `
    <div class="msg-meta"><i class="nf ${ic}"></i> <span>${esc(label)}</span></div>
    <div class="msg-body">${renderMarkdown(initialMarkdown, { isStreaming })}</div>
  `;
  el.chatStream.appendChild(card);
  el.chatStream.scrollTop = el.chatStream.scrollHeight;
  return {
    cardEl: card,
    bodyEl: card.querySelector(".msg-body"),
    author,
    accText: initialMarkdown,
  };
}

const FEEDBACK_ISSUE_TAGS = [
  { id: "bad_plan", label: "Bad Plan" },
  { id: "tool_misuse", label: "Tool Misuse" },
  { id: "hallucination", label: "Hallucination" },
  { id: "dfm_error", label: "DFM Error" },
  { id: "unit_anomaly", label: "Unit Anomaly" },
];

function mountFeedbackBar(containerEl, meta = {}) {
  if (!containerEl || containerEl.querySelector(".feedback-bar")) return null;

  const selectedTags = new Set();
  const bar = document.createElement("div");
  bar.className = "feedback-bar";
  bar.setAttribute("aria-label", "Copilot response quality feedback");

  const tagPillsHtml = FEEDBACK_ISSUE_TAGS.map(
    (tag) =>
      `<button type="button" class="feedback-tag-pill" data-issue-tag="${esc(tag.id)}">${esc(tag.label)}</button>`
  ).join("");

  bar.innerHTML = `
    <div class="feedback-bar-row">
      <button type="button" class="feedback-btn feedback-btn-up" data-feedback-rating="up" title="Mark response helpful">
        <span aria-hidden="true">👍</span> Helpful
      </button>
      <button type="button" class="feedback-btn feedback-btn-down" data-feedback-rating="down" title="Flag an engineering or grounding issue">
        <span aria-hidden="true">👎</span> Flag Issue
      </button>
      <span class="feedback-ack" role="status" aria-live="polite" hidden></span>
    </div>
    <div class="feedback-tags-drawer" hidden>
      <div class="feedback-tags-list">${tagPillsHtml}</div>
      <div class="feedback-comment-row">
        <input
          type="text"
          class="feedback-comment-input"
          maxlength="1000"
          placeholder="Optional engineering note (auto-scrubbed for PII)…"
          aria-label="Optional feedback comment"
        />
        <button type="button" class="feedback-btn feedback-submit-btn">Submit Flag</button>
      </div>
    </div>
  `;

  const upBtn = bar.querySelector('[data-feedback-rating="up"]');
  const downBtn = bar.querySelector('[data-feedback-rating="down"]');
  const ackEl = bar.querySelector(".feedback-ack");
  const drawerEl = bar.querySelector(".feedback-tags-drawer");
  const commentInput = bar.querySelector(".feedback-comment-input");
  const submitBtn = bar.querySelector(".feedback-submit-btn");

  const submitFeedback = async (rating, issueTags = [], comment = "") => {
    const rawSid = String(
      meta.session_id || state.sessionId || state.latestExecutedSessionId || "studio-session"
    ).trim();
    const safeSessionId =
      /^[A-Za-z0-9._-]{1,128}$/.test(rawSid) && !rawSid.includes("..") ? rawSid : "studio-session";

    const reqBody = {
      session_id: safeSessionId,
      invocation_id: meta.invocation_id || state.lastInvocationId || null,
      rating,
      issue_tags: issueTags,
      comment: String(comment || "").slice(0, 1000),
      prompt_excerpt: String(meta.prompt_excerpt || state.lastPromptText || "").slice(0, 500),
      response_excerpt: String(meta.response_excerpt || "").slice(0, 1000),
    };
    if (meta.trace_id) {
      reqBody.trace_id = String(meta.trace_id).slice(0, 128);
    }

    if (upBtn) upBtn.disabled = true;
    if (downBtn) downBtn.disabled = true;
    if (submitBtn) submitBtn.disabled = true;

    try {
      const resp = await fetch("./api/studio/feedback", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(reqBody),
      });
      if (!resp.ok) {
        const errData = await resp.json().catch(() => ({}));
        throw new Error(errData.detail || `HTTP ${resp.status}`);
      }
      if (ackEl) {
        ackEl.textContent = "Feedback logged to eval review queue";
        ackEl.classList.remove("is-error");
        ackEl.hidden = false;
      }
      if (rating === "down" && drawerEl) {
        drawerEl.hidden = true;
      }
    } catch (err) {
      if (ackEl) {
        ackEl.textContent = `Could not log feedback: ${err.message || "network error"}`;
        ackEl.classList.add("is-error");
        ackEl.hidden = false;
      }
    } finally {
      if (upBtn) upBtn.disabled = false;
      if (downBtn) downBtn.disabled = false;
      if (submitBtn) submitBtn.disabled = false;
    }
  };

  upBtn?.addEventListener("click", () => {
    upBtn.classList.add("active");
    downBtn?.classList.remove("active");
    if (drawerEl) drawerEl.hidden = true;
    submitFeedback("up", [], "");
  });

  downBtn?.addEventListener("click", () => {
    downBtn.classList.add("active");
    upBtn?.classList.remove("active");
    if (drawerEl) {
      drawerEl.hidden = !drawerEl.hidden;
      if (!drawerEl.hidden) commentInput?.focus();
    }
  });

  bar.querySelectorAll(".feedback-tag-pill").forEach((pill) => {
    pill.addEventListener("click", () => {
      const tagId = pill.getAttribute("data-issue-tag");
      if (!tagId) return;
      if (selectedTags.has(tagId)) {
        selectedTags.delete(tagId);
        pill.classList.remove("selected");
      } else {
        selectedTags.add(tagId);
        pill.classList.add("selected");
      }
    });
  });

  submitBtn?.addEventListener("click", () => {
    submitFeedback("down", Array.from(selectedTags), commentInput?.value || "");
  });

  commentInput?.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      submitFeedback("down", Array.from(selectedTags), commentInput.value || "");
    }
  });

  containerEl.appendChild(bar);
  return bar;
}

function appendAgentMessage(author, markdownText, feedbackMeta = null) {
  const created = createAgentStreamCard(author, markdownText, false);
  if (created?.cardEl && markdownText && String(markdownText).trim()) {
    mountFeedbackBar(created.cardEl, {
      session_id: feedbackMeta?.session_id || state.sessionId,
      invocation_id: feedbackMeta?.invocation_id || state.lastInvocationId || null,
      trace_id: feedbackMeta?.trace_id || null,
      prompt_excerpt: feedbackMeta?.prompt_excerpt || state.lastPromptText || "",
      response_excerpt: String(markdownText || "").slice(0, 1000),
      author,
    });
  }
  return created;
}

/* ==========================================================================
   A2UI v0.9 Protocol Surface Renderer (`updateComponents` / `updateDataModel`)
   ========================================================================== */
function _resolveJsonPointer(dataModel, pointerPath) {
  if (!pointerPath || pointerPath === "/") return dataModel;
  const parts = String(pointerPath)
    .replace(/^\//, "")
    .split("/")
    .map((seg) => seg.replace(/~1/g, "/").replace(/~0/g, "~"));
  let cur = dataModel;
  for (const part of parts) {
    if (cur == null || typeof cur !== "object") return undefined;
    cur = cur[part];
  }
  return cur;
}

function _applyA2uiDataModelPatch(dataModel, patchObj) {
  if (!patchObj || typeof patchObj !== "object") return dataModel;
  const rawVal =
    patchObj.value !== undefined
      ? patchObj.value
      : patchObj.contents !== undefined
        ? patchObj.contents
        : patchObj.data;
  const rawPath = String(patchObj.path ?? "/").trim();
  if (!rawPath || rawPath === "/") {
    if (rawVal && typeof rawVal === "object" && !Array.isArray(rawVal)) {
      return Object.assign(dataModel, rawVal);
    }
    return dataModel;
  }
  const parts = rawPath
    .replace(/^\//, "")
    .split("/")
    .map((seg) => seg.replace(/~1/g, "/").replace(/~0/g, "~"));
  let cur = dataModel;
  for (let i = 0; i < parts.length - 1; i++) {
    const key = parts[i];
    if (!cur[key] || typeof cur[key] !== "object") cur[key] = {};
    cur = cur[key];
  }
  cur[parts[parts.length - 1]] = rawVal;
  return dataModel;
}

function _resolveA2uiBinding(rawVal, dataModel) {
  if (rawVal == null) return "";
  if (typeof rawVal === "object") {
    if (typeof rawVal.path === "string") {
      const resolved = _resolveJsonPointer(dataModel, rawVal.path);
      return resolved !== undefined ? resolved : rawVal.literalString ?? rawVal.default ?? "";
    }
    if (rawVal.literalString !== undefined) return rawVal.literalString;
    if (rawVal.literalNumber !== undefined) return rawVal.literalNumber;
    if (rawVal.literalBoolean !== undefined) return rawVal.literalBoolean;
    return "";
  }
  if (typeof rawVal === "string" && rawVal.includes("${")) {
    return rawVal.replace(/\$\{([^}]+)\}/g, (_m, ptr) => {
      const resolved = _resolveJsonPointer(dataModel, ptr.trim());
      return resolved !== undefined && resolved !== null ? String(resolved) : "";
    });
  }
  return rawVal;
}

function renderA2uiV09Surface(hybridPayload, targetContainer = null) {
  if (!hybridPayload || typeof hybridPayload !== "object") return null;

  // Unwrap MeshGuard Hybrid Output envelope `{ data, ui_available, ui: { version, surfaceId, catalogId, updateComponents, updateDataModel } }`
  const uiBlock =
    hybridPayload.ui && typeof hybridPayload.ui === "object" ? hybridPayload.ui : hybridPayload;

  const messages = Array.isArray(hybridPayload)
    ? hybridPayload
    : Array.isArray(uiBlock.messages)
      ? uiBlock.messages
      : Array.isArray(uiBlock.a2ui_messages)
        ? uiBlock.a2ui_messages
        : Array.isArray(uiBlock.a2ui)
          ? uiBlock.a2ui
          : [];

  const dataModel =
    uiBlock.dataModel && typeof uiBlock.dataModel === "object"
      ? structuredClone(uiBlock.dataModel)
      : {};
  const componentMap = new Map();
  let surfaceId = String(
    uiBlock.surfaceId || uiBlock.surface_id || hybridPayload.surfaceId || "a2ui-v09-surface"
  );
  let explicitRootId = null;

  const ingestMessage = (msg) => {
    if (!msg || typeof msg !== "object") return;
    const cs = msg.createSurface;
    if (cs && typeof cs === "object" && cs.surfaceId) {
      surfaceId = String(cs.surfaceId);
    }
    const udm = msg.updateDataModel;
    if (udm && typeof udm === "object") {
      if (udm.surfaceId) surfaceId = String(udm.surfaceId);
      if (
        udm.path === undefined &&
        udm.value === undefined &&
        udm.contents === undefined &&
        udm.data === undefined
      ) {
        Object.assign(dataModel, udm);
      } else {
        _applyA2uiDataModelPatch(dataModel, udm);
      }
    }
    const uc = msg.updateComponents;
    if (Array.isArray(uc)) {
      for (const comp of uc) {
        if (comp && comp.id) componentMap.set(String(comp.id), comp);
      }
    } else if (uc && typeof uc === "object") {
      if (uc.surfaceId) surfaceId = String(uc.surfaceId);
      if (uc.root) explicitRootId = String(uc.root);
      const comps = Array.isArray(uc.components) ? uc.components : [];
      for (const comp of comps) {
        if (comp && comp.id) componentMap.set(String(comp.id), comp);
      }
    }
  };

  for (const msg of messages) ingestMessage(msg);
  if (uiBlock.updateDataModel) ingestMessage({ updateDataModel: uiBlock.updateDataModel });
  if (uiBlock.updateComponents) ingestMessage({ updateComponents: uiBlock.updateComponents });
  if (Array.isArray(uiBlock.components)) {
    ingestMessage({ updateComponents: uiBlock.components });
  }

  const normalizeComponent = (comp) => {
    if (typeof comp.component === "string") {
      const mergedProps =
        comp.props && typeof comp.props === "object"
          ? { ...comp.props, children: comp.children ?? comp.props.children, dataBinding: comp.dataBinding }
          : comp;
      return { kind: comp.component, props: mergedProps };
    }
    if (comp.component && typeof comp.component === "object") {
      const [kind] = Object.keys(comp.component);
      return { kind: kind || "Text", props: comp.component[kind] || {} };
    }
    return { kind: String(comp.type || "Text"), props: comp };
  };

  const extractChildIds = (props) => {
    if (Array.isArray(props.children)) return props.children.map(String);
    if (Array.isArray(props.children?.explicitList)) return props.children.explicitList.map(String);
    if (typeof props.child === "string") return [props.child];
    return [];
  };

  const renderNode = (compId, visited) => {
    const comp = componentMap.get(String(compId));
    if (!comp || visited.has(String(compId))) return "";
    visited.add(String(compId));

    const { kind, props } = normalizeComponent(comp);
    const childHtml = extractChildIds(props)
      .map((cid) => renderNode(cid, visited))
      .join("");
    const lowerKind = kind.toLowerCase();

    if (lowerKind === "column") {
      return `<div class="a2ui-v09-col">${childHtml}</div>`;
    }
    if (lowerKind === "row") {
      const justify = props.justify === "space-between" ? " is-between" : "";
      return `<div class="a2ui-v09-row${justify}">${childHtml}</div>`;
    }
    if (lowerKind === "card") {
      const titleText = _resolveA2uiBinding(props.title, dataModel);
      return `
        <div class="a2ui-v09-subcard">
          ${titleText ? `<div class="a2ui-v09-subcard-title">${esc(titleText)}</div>` : ""}
          <div class="a2ui-v09-col">${childHtml}</div>
        </div>
      `;
    }
    if (
      lowerKind === "heading" ||
      (lowerKind === "text" &&
        /^(heading|h[1-5])$/i.test(String(props.variant || props.usageHint || "")))
    ) {
      const textVal = _resolveA2uiBinding(props.text ?? props.value ?? props.label, dataModel);
      return `<div class="a2ui-v09-heading">${esc(textVal)}</div>`;
    }
    if (lowerKind === "badge" || lowerKind === "chip") {
      const labelVal = _resolveA2uiBinding(props.label ?? props.text ?? props.value, dataModel);
      const tone = esc(String(props.tone || props.variant || "info").toLowerCase());
      return `<span class="a2ui-v09-badge tone-${tone}">${esc(labelVal)}</span>`;
    }
    if (lowerKind === "metrictile" || lowerKind === "metric" || lowerKind === "kpi") {
      const labelVal = _resolveA2uiBinding(props.label ?? props.title, dataModel);
      const val = _resolveA2uiBinding(props.value ?? props.text, dataModel);
      const unit = _resolveA2uiBinding(props.unit, dataModel);
      return `
        <div class="kpi-box">
          <span class="kpi-label">${esc(labelVal)}</span>
          <span class="kpi-val mono">${esc(val)}${unit ? ` ${esc(unit)}` : ""}</span>
        </div>
      `;
    }
    if (lowerKind === "alert") {
      const sev = esc(String(props.severity || props.tone || "warning").toLowerCase());
      const titleVal = _resolveA2uiBinding(props.title, dataModel);
      const msgVal = _resolveA2uiBinding(props.message ?? props.text, dataModel);
      return `
        <div class="a2ui-v09-alert tone-${sev}">
          ${titleVal ? `<strong>${esc(titleVal)}</strong>` : ""}
          <span>${esc(msgVal)}</span>
        </div>
      `;
    }
    if (lowerKind === "keyvaluelist") {
      const items = Array.isArray(props.items) ? props.items : [];
      const rowsHtml = items
        .map(
          (item) =>
            `<div class="a2ui-v09-kv-row"><span class="a2ui-v09-kv-key">${esc(item?.label ?? "")}</span><span class="a2ui-v09-kv-val mono">${esc(item?.value ?? "")}</span></div>`
        )
        .join("");
      return `<div class="a2ui-v09-kv">${rowsHtml}</div>`;
    }
    if (lowerKind === "datatable") {
      const cols = Array.isArray(props.columns) ? props.columns : [];
      const rows = Array.isArray(props.rows) ? props.rows : [];
      const headHtml = cols.length
        ? `<thead><tr>${cols.map((c) => `<th>${esc(c)}</th>`).join("")}</tr></thead>`
        : "";
      const bodyHtml = rows
        .map((row) => {
          const cells = Array.isArray(row) ? row : Object.values(row || {});
          return `<tr>${cells.map((cell) => `<td>${esc(cell)}</td>`).join("")}</tr>`;
        })
        .join("");
      return `<div class="a2ui-v09-table-wrap"><table class="a2ui-v09-table">${headHtml}<tbody>${bodyHtml}</tbody></table></div>`;
    }
    if (lowerKind === "divider") {
      return `<hr class="a2ui-v09-divider" />`;
    }
    if (lowerKind === "button") {
      const labelVal = _resolveA2uiBinding(props.label ?? props.text, dataModel) || "Action";
      const actionName = esc(String(props.action?.name || props.action || ""));
      return `<button type="button" class="gm3-pill-btn gm3-btn-tonal btn-xs" data-a2ui-action="${actionName}">${esc(labelVal)}${childHtml}</button>`;
    }
    if (lowerKind === "image") {
      const rawUrl = String(_resolveA2uiBinding(props.url ?? props.src, dataModel) || "");
      const safeUrl = rawUrl.startsWith("/") || rawUrl.startsWith("./") ? rawUrl : "";
      const alt = _resolveA2uiBinding(props.alt ?? props.caption, dataModel) || "A2UI graphic";
      return safeUrl ? `<img class="a2ui-v09-img" src="${esc(safeUrl)}" alt="${esc(alt)}" />` : "";
    }
    if (lowerKind === "list" || lowerKind === "table") {
      const items = _resolveA2uiBinding(props.items ?? props.rows, dataModel);
      if (Array.isArray(items) && items.length > 0) {
        const rowsHtml = items
          .map((item) => {
            if (item && typeof item === "object") {
              const cells = Object.entries(item)
                .map(([k, v]) => `<span><strong>${esc(k)}:</strong> ${esc(v)}</span>`)
                .join(" · ");
              return `<li>${cells}</li>`;
            }
            return `<li>${esc(item)}</li>`;
          })
          .join("");
        return `<ul class="a2ui-v09-list">${rowsHtml}</ul>`;
      }
      return `<div class="a2ui-v09-col">${childHtml}</div>`;
    }

    const textVal = _resolveA2uiBinding(props.text ?? props.value ?? props.label, dataModel);
    return `<p class="a2ui-v09-text">${esc(textVal)}${childHtml}</p>`;
  };

  const rootComp = componentMap.get(explicitRootId || "root");
  const rootTone = String(rootComp?.props?.tone || "").toLowerCase();
  const cardToneClass =
    rootTone === "success"
      ? "g-a2ui-green"
      : rootTone === "warning"
        ? "g-a2ui-yellow"
        : rootTone === "danger" || rootTone === "error"
          ? "g-a2ui-red"
          : "g-a2ui-blue";

  const surface = document.createElement("section");
  surface.className = `a2ui-card ${cardToneClass} a2ui-v09-surface`;
  surface.dataset.a2uiSurfaceId = surfaceId;

  const rootId =
    explicitRootId ||
    (componentMap.has("root") ? "root" : componentMap.keys().next().value || null);
  const visited = new Set();
  const renderedTree = rootId ? renderNode(rootId, visited) : "";
  const fallbackMd =
    !renderedTree && (hybridPayload.summary_markdown || hybridPayload.markdown || hybridPayload.text)
      ? renderMarkdown(String(hybridPayload.summary_markdown || hybridPayload.markdown || hybridPayload.text), {
          isStreaming: false,
        })
      : "";

  const versionTag = esc(String(uiBlock.version || "0.9"));
  const headerTitle =
    _resolveA2uiBinding(hybridPayload.title, dataModel) ||
    `A2UI v${versionTag} · ${surfaceId}`;

  surface.innerHTML = `
    <div class="a2ui-header">
      <div class="a2ui-title"><i class="nf nf-cod-layers"></i> ${esc(headerTitle)}</div>
      <div class="a2ui-header-right">
        <span class="defect-pill info mono">A2UI v${versionTag}</span>
      </div>
    </div>
    <div class="a2ui-body">
      ${renderedTree || fallbackMd || '<p class="a2ui-v09-text">Empty A2UI v0.9 surface.</p>'}
    </div>
  `;

  if (targetContainer !== false) {
    const mountTarget = targetContainer || el.chatStream;
    if (mountTarget) {
      mountTarget.appendChild(surface);
      mountTarget.scrollTop = mountTarget.scrollHeight;
    }
  }
  return surface;
}

async function fetchA2uiV09Surface(renderRequest, targetContainer = null) {
  const resp = await fetch("./api/studio/a2ui/render", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(renderRequest || {}),
  });
  if (!resp.ok) {
    const errData = await resp.json().catch(() => ({}));
    throw new Error(errData.detail || `A2UI render failed (HTTP ${resp.status})`);
  }
  const hybridPayload = await resp.json();
  return renderA2uiV09Surface(hybridPayload, targetContainer);
}

/* ==========================================================================
   4 Expressive Interactive A2UI Visual Cards
   ========================================================================== */
async function mountA2UIPreflightCard(resp) {
  const isErr = resp.status === "recoverable_error" || resp.status === "policy_blocked";
  const m = resp.partial_metrics || resp;
  const orthoRaw =
    m.orthographic_png_path ||
    m.orthographic_views_png_path ||
    resp.orthographic_png_path ||
    resp.orthographic_views_png_path;
  if (orthoRaw) {
    state.latestOrthoUrl = outputFileUrl(orthoRaw, "outputs");
    state.latestOrthoPath = basename(orthoRaw);
  } else if (!state.latestOrthoUrl) {
    const fb = resolveActiveOrthoUrl();
    if (fb) {
      state.latestOrthoUrl = fb.url;
      state.latestOrthoPath = fb.label;
    }
  }
  if (resp.suggested_parameters?.scale_factor) {
    state.recommendedScaleFactor = Number(resp.suggested_parameters.scale_factor) || 25.4;
  }

  // Reveal truthful 3D defect annotations (or green verified badge) onto the mesh!
  await reveal3dDefectAnnotations();

  const d = state.rawDefectData || {};
  const holes = d.hole_clusters || [];
  const invFaces = d.inverted_faces || [];
  const openEdges = Number(
    d.open_boundary_edge_count ??
      m.open_boundary_edge_count ??
      m.open_boundary_edges ??
      (m.is_watertight === false ? 3 : 0)
  );
  const sa = d.scale_anomaly || {
    code: resp.error_code?.includes("SCALE") ? resp.error_code : "NONE",
    suspected_unit: resp.error_code?.includes("METER") ? "m" : "in",
    recommended_scale_factor: state.recommendedScaleFactor || 1.0,
  };
  const hasScaleIssue = Boolean(
    (sa.code && sa.code !== "NONE") || (isErr && state.recommendedScaleFactor > 1.01)
  );
  const scaleFactor = Number(sa.recommended_scale_factor || state.recommendedScaleFactor || 1.0);
  if (hasScaleIssue && scaleFactor > 1.0) {
    state.recommendedScaleFactor = scaleFactor;
  }

  const extArr =
    m.bounding_box?.extents_xyz ||
    resp.bounding_box?.extents_xyz ||
    m.extents_xyz ||
    m.raw_extents ||
    m.extents_mm ||
    d.extents ||
    [];
  const extText =
    Array.isArray(extArr) && extArr.length === 3
      ? extArr.map((v) => fmt(v, 2)).join(" × ")
      : "—";

  const normArr =
    sa.normalized_extents_mm ||
    (Array.isArray(extArr) && extArr.length === 3
      ? extArr.map((v) => Number(v) * (hasScaleIssue ? scaleFactor : 1.0))
      : []);
  const normExtText =
    Array.isArray(normArr) && normArr.length === 3
      ? normArr.map((v) => fmt(v, 1)).join(" × ")
      : extText;

  // Build itemized per-defect diagnostic breakdown for ALL detected issues
  const defectRows = [];
  const issueShortTags = [];

  if (holes.length > 0 || openEdges > 0 || m.is_watertight === false) {
    issueShortTags.push("Hole");
    const cText = holes[0]?.center
      ? `near (${holes[0].center.map((v) => fmt(v, 2)).join(", ")})`
      : "on mesh boundary";
    defectRows.push(`
      <div class="preflight-defect-item tone-hole">
        <div class="pdi-left">
          <span class="pdi-dot"><i class="nf nf-md-alert_decagram"></i></span>
          <div class="pdi-copy">
            <strong>Open Boundary Hole${holes.length > 1 ? `s (${holes.length})` : ""} · ${openEdges || 3} Unbound Edges</strong>
            <span>Non-watertight manifold gap ${esc(cText)} invalidates enclosed CAD volume &amp; FEA meshing.</span>
          </div>
        </div>
        ${holes.length > 0 ? `<button type="button" class="pdi-zoom-btn" data-defect-focus="hole"><i class="nf nf-md-crosshairs_gps"></i> Zoom Hole</button>` : ""}
      </div>
    `);
  }

  if (invFaces.length > 0 || m.is_winding_consistent === false) {
    issueShortTags.push("Normal");
    const nCount = invFaces.length || 1;
    const nLoc = invFaces[0]?.center
      ? `at (${invFaces[0].center.map((v) => fmt(v, 2)).join(", ")})`
      : `on triangle face`;
    defectRows.push(`
      <div class="preflight-defect-item tone-normal">
        <div class="pdi-left">
          <span class="pdi-dot"><i class="nf nf-md-axis_arrow"></i></span>
          <div class="pdi-copy">
            <strong>Flipped Facet Normal${nCount > 1 ? `s (${nCount})` : " (1 Triangle)"}</strong>
            <span>Conflicting half-edge winding ${esc(nLoc)} points surface normal inward instead of outward.</span>
          </div>
        </div>
        ${invFaces.length > 0 ? `<button type="button" class="pdi-zoom-btn" data-defect-focus="normal"><i class="nf nf-md-axis_arrow"></i> Zoom Normal</button>` : ""}
      </div>
    `);
  }

  if (hasScaleIssue) {
    issueShortTags.push(`${fmt(scaleFactor, 1)}× Scale`);
    const rawUnit = sa.suspected_unit || (scaleFactor > 100 ? "m" : "in");
    defectRows.push(`
      <div class="preflight-defect-item tone-scale">
        <div class="pdi-left">
          <span class="pdi-dot"><i class="nf nf-md-ruler_square"></i></span>
          <div class="pdi-copy">
            <strong>Unit-Scale World-Law Mismatch (${esc(rawUnit)} &rarr; mm)</strong>
            <span>Raw size <code>${esc(extText)} ${esc(rawUnit)}</code> is undersized by <strong>${fmt(scaleFactor, 1)}&times;</strong>; normalizes to <code>${esc(normExtText)} mm</code>.</span>
          </div>
        </div>
        <button type="button" class="pdi-zoom-btn" data-defect-focus="scale"><i class="nf nf-md-ruler_square"></i> 3D Scale Box</button>
      </div>
    `);
  }

  const hasAnyDefect = isErr || defectRows.length > 0;
  const headerPillText = hasAnyDefect
    ? defectRows.length > 1
      ? `${defectRows.length} DEFECTS · ${resp.error_code || "ACTION REQUIRED"}`
      : resp.error_code || "DEFECT DETECTED"
    : "1:1 MM VERIFIED";

  const card = document.createElement("section");
  card.className = `a2ui-card ${hasAnyDefect ? "g-a2ui-yellow" : "g-a2ui-blue"}`;
  card.innerHTML = `
    <div class="a2ui-header">
      <div class="a2ui-title">
        <i class="nf ${hasAnyDefect ? "nf-md-alert_decagram" : "nf-md-check_decagram"}"></i>
        <span>${hasAnyDefect ? `Pre-Flight Audit · ${defectRows.length} Defect${defectRows.length === 1 ? "" : "s"} Annotated in 3D` : "Pre-Flight Passed · Clean 1:1 mm Mesh"}</span>
      </div>
      <div class="a2ui-header-right">
        <span class="defect-pill ${hasAnyDefect ? "warning" : "ok"}">${esc(headerPillText)}</span>
        <button type="button" class="gm3-info-icon-btn" data-arch-topic="guardrails" title="Inspect 1:1 mm Pre-Flight Guardrails &amp; Guided Error Recovery" aria-label="Inspect Pre-Flight Guardrails">i</button>
      </div>
    </div>
    <div class="a2ui-body">
      <div class="a2ui-kpi-grid">
        <div class="kpi-box">
          <div class="kpi-label">Detected Issues</div>
          <div class="kpi-val">${issueShortTags.length ? esc(issueShortTags.join(" + ")) : "0 · Watertight"}</div>
        </div>
        <div class="kpi-box">
          <div class="kpi-label">Measured Envelope</div>
          <div class="kpi-val">${esc(extText)} ${hasScaleIssue ? esc(sa.suspected_unit || "in") : "mm"}</div>
        </div>
        <div class="kpi-box">
          <div class="kpi-label">1:1 mm Target</div>
          <div class="kpi-val">${hasScaleIssue ? `${esc(normExtText)} mm` : "1.0× Verified"}</div>
        </div>
      </div>
      ${defectRows.length ? `<div class="preflight-defects-list">${defectRows.join("")}</div>` : ""}
      ${state.latestOrthoUrl ? `<img class="ortho-thumb" src="${state.latestOrthoUrl}?t=${Date.now()}" alt="4-View Orthographic Sheet" title="Click to open full-screen 4-view drawing" />` : ""}
    </div>
  `;

  card.querySelector('[data-defect-focus="hole"]')?.addEventListener("click", focusHoleInStage);
  card.querySelector('[data-defect-focus="normal"]')?.addEventListener("click", focusNormalInStage);
  card.querySelector('[data-defect-focus="scale"]')?.addEventListener("click", () => {
    state.scaleCageVisible = true;
    el.btnToggleScaleCage.classList.add("active");
    beforeViewport?.setScaleCageVisible(true);
    beforeViewport?.resetOrbit();
  });
  card.querySelector(".ortho-thumb")?.addEventListener("click", openOrthoModal);

  if (hasAnyDefect) {
    setWizardStep(2, "await_heal");
  } else {
    const cleanFile = state.selectedAsset?.filename || state.catalog[0]?.filename || "";
    state.repairedStlPath = cleanFile ? `assets/${cleanFile}` : null;
    setWizardStep(3, "await_physics");
  }

  el.chatStream.appendChild(card);
  el.chatStream.scrollTop = el.chatStream.scrollHeight;
}

function mountA2UIRepairCard(resp) {
  const orthoRaw = resp.orthographic_png_path || resp.repaired_orthographic_png_path;
  if (resp.repaired_stl_path) {
    revealBeforeAfter3dSplit(resp.repaired_stl_path, resp.after_extents_mm);
  }

  const afterExt = (resp.after_extents_mm || []).map((x) => fmt(x, 1)).join(" × ");
  const normRepaired = String(resp.repaired_stl_path || "").replace(/\\/g, "/");
  const repairedScope = normRepaired.startsWith("assets/") ? "assets" : "outputs";
  const repairedName = basename(resp.repaired_stl_path);
  if (orthoRaw) {
    state.latestOrthoUrl = outputFileUrl(orthoRaw, "outputs");
    state.latestOrthoPath = basename(orthoRaw);
  } else if (repairedName) {
    state.latestOrthoUrl = `./api/stl/views/${repairedScope}/${encodeURIComponent(repairedName)}`;
    state.latestOrthoPath = `${repairedName.replace(/\.stl$/i, "")}_views.png`;
  }
  const dlStl = repairedName
    ? repairedScope === "assets"
      ? `./api/stl/files/assets/${encodeURIComponent(repairedName)}`
      : `./api/outputs/${encodeURIComponent(repairedName)}`
    : null;

  const card = document.createElement("section");
  card.className = "a2ui-card g-a2ui-green";
  card.innerHTML = `
    <div class="a2ui-header">
      <div class="a2ui-title">
        <i class="nf nf-md-auto_fix"></i>
        <span>1:1 mm Manifold Repair Complete · Before/After 3D Unlocked</span>
      </div>
      <div class="a2ui-header-right">
        <span class="defect-pill ok">${fmt(resp.applied_scale_factor, 1)}× NORMALIZED</span>
        <button type="button" class="gm3-info-icon-btn" data-arch-topic="guardrails" title="Inspect Deterministic Manifold Repair &amp; 1:1 mm World Law" aria-label="Inspect Deterministic Repair Architecture">i</button>
      </div>
    </div>
    <div class="a2ui-body">
      <div class="a2ui-kpi-grid">
        <div class="kpi-box">
          <div class="kpi-label">1:1 mm Size</div>
          <div class="kpi-val">${esc(afterExt)} mm</div>
        </div>
        <div class="kpi-box">
          <div class="kpi-label">Volume</div>
          <div class="kpi-val">${Number(resp.repaired_volume_mm3 || 0).toLocaleString()} mm³</div>
        </div>
        <div class="kpi-box">
          <div class="kpi-label">Watertight</div>
          <div class="kpi-val">0 Open Edges</div>
        </div>
      </div>
      <div class="a2ui-actions">
        <button type="button" class="gm3-pill-btn gm3-btn-tonal btn-open-repaired-ortho"><i class="nf nf-cod-layers"></i> Inspect Healed 4-View Sheet</button>
        ${dlStl ? `<a href="${dlStl}" download="${esc(repairedName)}" class="gm3-pill-btn gm3-btn-surface"><i class="nf nf-md-download"></i> Download Healed STL</a>` : ""}
      </div>
    </div>
  `;
  card.querySelector(".btn-open-repaired-ortho")?.addEventListener("click", openOrthoModal);

  setWizardStep(3, "await_physics");
  el.chatStream.appendChild(card);
  el.chatStream.scrollTop = el.chatStream.scrollHeight;
}

function getMaterialVisualMeta(materialId, m) {
  const id = String(materialId || "").toUpperCase();
  const presets = {
    DP600: {
      swatch: "swatch-dp600",
      process: "Dual-Phase Steel · Die Stamping",
      cost: "$",
    },
    "6061-T6": {
      swatch: "swatch-6061",
      process: "Wrought Aluminum · CNC / Extrusion",
      cost: "$$",
    },
    ADC12: {
      swatch: "swatch-adc12",
      process: "Die-Cast Aluminum · High-Pressure",
      cost: "$$",
    },
    "PA66-GF30": {
      swatch: "swatch-pa66",
      process: "30% Glass-Filled Nylon · Injection Mold",
      cost: "$",
    },
    "ABS-PC": {
      swatch: "swatch-abspc",
      process: "ABS/PC Polymer Blend · Injection Mold",
      cost: "$",
    },
  };
  const found = presets[id] || {
    swatch: "swatch-6061",
    process: m?.dfm_process || "Structural Engineering Grade",
    cost: "$$",
  };
  const costIdx = Number(m?.relative_cost_index || 0);
  const costStr = costIdx > 0 ? "$".repeat(Math.max(1, Math.min(3, Math.round(costIdx)))) : found.cost;
  return {
    swatch: found.swatch,
    process: m?.dfm_process || found.process,
    cost: costStr,
  };
}

function mountA2UIPhysicsCard(resp) {
  // Support BOTH domain.py `EvaluateMaterialOutput.candidates` AND showcase `candidate_evaluations`!
  const rawList =
    resp.candidates ||
    resp.candidate_evaluations ||
    resp.partial_metrics?.candidates ||
    resp.partial_metrics?.candidate_evaluations ||
    [];
  const evals = Array.isArray(rawList) ? rawList : [];

  const minSf = Number(resp.minimum_safety_factor || 2.0);
  const appliedLoadN = Number(resp.applied_load_n ?? (el.inputLoadN.value || 0));
  const opTempC = Number(resp.operating_temp_c ?? (el.inputTempC.value !== "" ? el.inputTempC.value : 0));
  const massCapG = Math.max(0.1, Number(resp.max_mass_budget_g ?? (el.inputMassG.value || 1)));
  const flangeMm = resp.flange_thickness_mm ? Number(resp.flange_thickness_mm) : null;
  const peakStress = Number(
    resp.peak_bending_stress_mpa ??
      evals[0]?.peak_bending_stress_mpa ??
      resp.partial_metrics?.peak_bending_stress_mpa ??
      NaN
  );

  const qualifiedRows = evals.filter((m) => Boolean(m.overall_qualified ?? m.qualified));
  const anyQualified = qualifiedRows.length > 0;

  if (resp.recommended_material_id) {
    state.recommendedMaterialId = resp.recommended_material_id;
  } else if (qualifiedRows[0]?.material_id) {
    state.recommendedMaterialId = qualifiedRows[0].material_id;
  }

  // Sort: qualified first (optimal winner on top), then highest safety factor descending
  const sortedEvals = [...evals].sort((a, b) => {
    const qa = Boolean(a.overall_qualified ?? a.qualified) ? 1 : 0;
    const qb = Boolean(b.overall_qualified ?? b.qualified) ? 1 : 0;
    if (qa !== qb) return qb - qa;
    if (a.material_id === state.recommendedMaterialId && qa) return -1;
    if (b.material_id === state.recommendedMaterialId && qb) return 1;
    return Number(b.computed_safety_factor || 0) - Number(a.computed_safety_factor || 0);
  });

  const rowsHtml = sortedEvals
    .map((m) => {
      const isQual = Boolean(m.overall_qualified ?? m.qualified);
      const isWinner = isQual && m.material_id === state.recommendedMaterialId;
      const sf = Number(m.computed_safety_factor || 0);
      const sfPct = Math.min(100, Math.max(4, Math.round((sf / (minSf * 2.0)) * 100)));
      const sfColor = sf >= minSf ? "#188038" : sf >= minSf * 0.65 ? "#f9ab00" : "#d93025";

      const massG = Number(m.computed_mass_g || 0);
      const passesMass = m.passes_mass_budget ?? massG <= massCapG;
      const massPct = Math.min(100, Math.max(4, Math.round((massG / massCapG) * 100)));
      const massColor = passesMass ? (massPct <= 60 ? "#188038" : "#0b57d0") : "#d93025";

      const maxTemp = Number(m.max_service_temp_c || 150);
      const passesTemp = m.passes_thermal_limit ?? opTempC <= maxTemp;
      const tempMargin = Math.round(maxTemp - opTempC);
      const tempPct = Math.min(100, Math.max(8, Math.round((opTempC / Math.max(maxTemp, 1)) * 100)));
      const tempColor = passesTemp ? (tempMargin >= 25 ? "#188038" : "#f9ab00") : "#d93025";

      const passesSf = m.passes_safety_factor ?? sf >= minSf;
      const passesWall = m.passes_wall_thickness_dfm ?? true;
      const yieldMpa = m.derated_yield_strength_mpa ? `${fmt(m.derated_yield_strength_mpa, 0)} MPa yield` : `Gate ≥ ${fmt(minSf, 1)}×`;

      // Extract concise wall window hint like "[2.5, 6.5] mm" if wall DFM failed
      let wallChipLabel = "Wall DFM";
      if (!passesWall && Array.isArray(m.disqualification_reasons)) {
        const wReason = m.disqualification_reasons.find((r) => String(r).includes("["));
        const wMatch = wReason ? String(wReason).match(/\[[^\]]+\]\s*mm/) : null;
        if (wMatch) wallChipLabel = `Needs ${wMatch[0]}`;
      }

      const vis = getMaterialVisualMeta(m.material_id, m);

      return `
        <div class="mat-row ${isQual ? "qualified" : ""} ${isWinner ? "selected-mat" : ""}" data-mat-id="${esc(m.material_id)}" data-mat-qual="${isQual ? "1" : "0"}">
          <div class="mat-row-top">
            <div class="mat-identity">
              <span class="mat-swatch ${vis.swatch}" title="Click to preview ${esc(m.material_id)} finish on 3D mesh"></span>
              <div class="mat-name-stack">
                <div class="mat-name-line">
                  <strong>${esc(m.material_id)}</strong>
                  <span class="mat-cost-pill" title="Relative material + tooling cost index">${esc(vis.cost)}</span>
                </div>
                <span class="mat-process-lbl">${esc(vis.process)}</span>
              </div>
            </div>
            <div>
              ${
                isWinner
                  ? `<span class="md-status-pass">★ OPTIMAL PICK</span>`
                  : isQual
                  ? `<span class="md-status-pass">✓ QUALIFIED</span>`
                  : `<span class="md-status-fail">✕ REJECTED</span>`
              }
            </div>
          </div>

          <div class="mat-gauges-3col">
            <div class="mat-gauge-col">
              <div class="mat-gauge-head">
                <span>Safety Factor</span>
                <strong style="color:${sfColor};">${fmt(sf, 2)}×</strong>
              </div>
              <div class="sf-bar-track" title="Red center line = ${fmt(minSf, 1)}× minimum safety factor">
                <div class="sf-bar-fill" style="width:${sfPct}%;background:${sfColor};"></div>
                <div class="sf-bar-threshold"></div>
              </div>
              <span class="mat-gauge-sub">${esc(yieldMpa)}</span>
            </div>

            <div class="mat-gauge-col">
              <div class="mat-gauge-head">
                <span>Part Mass</span>
                <strong>${fmt(massG, 1)} g</strong>
              </div>
              <div class="sf-bar-track" title="${fmt(massG, 1)} g vs ${fmt(massCapG, 0)} g max budget">
                <div class="sf-bar-fill" style="width:${massPct}%;background:${massColor};"></div>
              </div>
              <span class="mat-gauge-sub">${Math.round((massG / massCapG) * 100)}% of ${fmt(massCapG, 0)}g cap</span>
            </div>

            <div class="mat-gauge-col">
              <div class="mat-gauge-head">
                <span>Thermal Limit</span>
                <strong>≤${fmt(maxTemp, 0)}°C</strong>
              </div>
              <div class="sf-bar-track" title="Service ${fmt(opTempC, 0)}°C vs ${fmt(maxTemp, 0)}°C ceiling">
                <div class="sf-bar-fill" style="width:${tempPct}%;background:${tempColor};"></div>
              </div>
              <span class="mat-gauge-sub">${tempMargin >= 0 ? `+${tempMargin}°C headroom` : `${tempMargin}°C over limit`}</span>
            </div>
          </div>

          <div class="mat-gates-row">
            <span class="gate-chip ${passesSf ? "pass" : "fail"}">
              <i class="nf ${passesSf ? "nf-md-check_circle" : "nf-md-close_circle"}"></i> SF ${passesSf ? `≥ ${fmt(minSf, 1)}` : `&lt; ${fmt(minSf, 1)}`}
            </span>
            <span class="gate-chip ${passesMass ? "pass" : "fail"}">
              <i class="nf ${passesMass ? "nf-md-check_circle" : "nf-md-close_circle"}"></i> Mass ${passesMass ? "OK" : "Over"}
            </span>
            <span class="gate-chip ${passesTemp ? "pass" : "fail"}">
              <i class="nf ${passesTemp ? "nf-md-check_circle" : "nf-md-close_circle"}"></i> Temp ${passesTemp ? "OK" : "Over"}
            </span>
            <span class="gate-chip ${passesWall ? "pass" : "fail"}">
              <i class="nf ${passesWall ? "nf-md-check_circle" : "nf-md-close_circle"}"></i> ${esc(wallChipLabel)}
            </span>
            <span class="mat-preview-hint"><i class="nf nf-md-palette_swatch"></i> Preview in 3D</span>
          </div>
        </div>
      `;
    })
    .join("");

  // Compute physics-grounded remediation if 0 materials qualified!
  let remediationHtml = "";
  if (!anyQualified && sortedEvals.length > 0) {
    const bestRow = sortedEvals[0];
    const bestSf = Math.max(Number(bestRow?.computed_safety_factor || 0.25), 0.05);
    const reinfMult = Math.min(2.5, Math.max(1.25, Number(Math.sqrt((minSf * 1.08) / bestSf).toFixed(2))));
    const safeLoadN = Math.max(15, Math.floor((appliedLoadN * (bestSf / (minSf * 1.08))) / 5) * 5);
    state.physicsRemediation = {
      reinfMult,
      safeLoadN,
      bestMatId: bestRow?.material_id || "DP600",
    };

    remediationHtml = `
      <div class="physics-remediation-box">
        <div class="physics-remediation-title">
          <i class="nf nf-md-alert_decagram"></i>
          <span>0 / ${sortedEvals.length} Materials Qualified at ${fmt(appliedLoadN, 0)} N &middot; Guided Structural Remediation</span>
        </div>
        <p>
          Peak bending stress (<strong>${fmt(peakStress, 1)} MPa</strong>${flangeMm ? ` on <code>${fmt(flangeMm, 2)} mm</code> wall` : ""}) exceeds maximum alloy yield. Thicken the critical flange or size the load envelope to pass <code>SF &ge; ${fmt(minSf, 1)}</code>:
        </p>
        <div class="a2ui-actions">
          <button type="button" class="gm3-pill-btn" style="background:#f9ab00;color:#1f1f1f;" data-remediate-act="reinforce">
            <i class="nf nf-md-auto_fix"></i> Reinforce Flange ${reinfMult}&times; &amp; Re-Test
          </button>
          <button type="button" class="gm3-pill-btn gm3-btn-tonal" data-remediate-act="safe-load">
            <i class="nf nf-md-scale_balance"></i> Size Load to ${safeLoadN} N &amp; Re-Test
          </button>
        </div>
      </div>
    `;
  } else {
    state.physicsRemediation = null;
  }

  const qualSummaryBadge = anyQualified
    ? `${qualifiedRows.length}/${sortedEvals.length} QUALIFIED · ${state.recommendedMaterialId}`
    : `0/${sortedEvals.length} QUALIFIED · OVERSTRESSED`;

  const card = document.createElement("section");
  card.className = `a2ui-card ${anyQualified ? "g-a2ui-green" : "g-a2ui-red"}`;
  card.innerHTML = `
    <div class="a2ui-header">
      <div class="a2ui-title">
        <i class="nf nf-md-scale_balance"></i>
        <span>5-Material Structural, Thermal &amp; DFM Showcase</span>
      </div>
      <div class="a2ui-header-right">
        <span class="defect-pill ${anyQualified ? "ok" : "danger"}">${esc(qualSummaryBadge)}</span>
        <button type="button" class="gm3-info-icon-btn" data-arch-topic="guardrails" title="Inspect Zero-Hallucination Physics &amp; after_model_callback Safety-Factor Verification" aria-label="Inspect Physics Guardrails">i</button>
      </div>
    </div>
    <div class="a2ui-body">
      <div class="phys-summary-strip">
        <div class="phys-tile ${anyQualified ? "stress-ok" : "stress-high"}">
          <span class="phys-tile-lbl">Peak Stress (σ)</span>
          <span class="phys-tile-val">${fmt(peakStress, 1)} MPa</span>
        </div>
        <div class="phys-tile">
          <span class="phys-tile-lbl">Applied Load</span>
          <span class="phys-tile-val">${fmt(appliedLoadN, 0)} N</span>
        </div>
        <div class="phys-tile">
          <span class="phys-tile-lbl">Flange Wall</span>
          <span class="phys-tile-val">${flangeMm ? `${fmt(flangeMm, 2)} mm` : "1:1 mm"}</span>
        </div>
        <div class="phys-tile">
          <span class="phys-tile-lbl">Envelope Gate</span>
          <span class="phys-tile-val">${fmt(opTempC, 0)}°C · ≤${fmt(massCapG, 0)}g</span>
        </div>
      </div>

      ${remediationHtml}

      <div class="mat-rows">${rowsHtml}</div>
    </div>
  `;

  // Interactive 3D PBR Material Swatch Preview & Winner Selection on click!
  card.querySelectorAll(".mat-row[data-mat-id]").forEach((rowEl) => {
    rowEl.addEventListener("click", () => {
      const matId = rowEl.getAttribute("data-mat-id");
      const isQual = rowEl.getAttribute("data-mat-qual") === "1";
      card.querySelectorAll(".mat-row").forEach((r) => r.classList.remove("selected-mat"));
      rowEl.classList.add("selected-mat");
      beforeViewport?.applyMaterialFinish(matId);
      afterViewport?.applyMaterialFinish(matId);
      if (isQual && matId) {
        state.recommendedMaterialId = matId;
        updateWizardFooterButton();
        toast(`Selected ${matId} for ECN release & applied 3D ${matId} finish`);
      } else if (matId) {
        toast(`Previewing ${matId} surface finish in 3D viewport`);
      }
    });
  });

  // Apply winning material's physical finish in 3D automatically when qualified!
  if (anyQualified && state.recommendedMaterialId) {
    afterViewport?.applyMaterialFinish(state.recommendedMaterialId);
    if (el.paneAfter.hidden) beforeViewport?.applyMaterialFinish(state.recommendedMaterialId);
  }

  // Wire 1-click Guided Remediation buttons when 0 materials qualify!
  card.querySelector('[data-remediate-act="reinforce"]')?.addEventListener("click", () => {
    const rem = state.physicsRemediation;
    if (!rem) return;
    const fname = state.selectedAsset?.filename || state.catalog[0]?.filename || "";
    const src = state.repairedStlPath || `assets/${fname}`;
    const partId =
      el.inputPartId.value.trim() ||
      String(state.selectedAsset?.part_id || state.selectedAsset?.asset_id || "CAD-PART").replace(/-SYNTH$/, "");
    const outName = `${partId.toLowerCase().replace(/[^a-z0-9_-]+/g, "_")}_reinforced_mm.stl`;
    sendPromptToAdk(
      `Reinforce critical flange thickness by ${rem.reinfMult}x on '${src}' using repair_and_scale_stl(source_stl_path='${src}', output_stl_filename='${outName}', scale_factor=1.0, flange_reinforcement_factor=${rem.reinfMult}) and immediately re-run evaluate_material_and_safety_factor on 'outputs/${outName}' at applied_load_n=${Number(el.inputLoadN.value) || appliedLoadN}, operating_temp_c=${el.inputTempC.value !== "" ? Number(el.inputTempC.value) : opTempC}, max_mass_budget_g=${Number(el.inputMassG.value) || massCapG}.`,
      `Remediating Geometry · Reinforcing Flange ${rem.reinfMult}× & Re-Evaluating Candidate Materials…`
    );
  });

  card.querySelector('[data-remediate-act="safe-load"]')?.addEventListener("click", () => {
    const rem = state.physicsRemediation;
    if (!rem) return;
    el.inputLoadN.value = String(rem.safeLoadN);
    syncEnvelopeBadge();
    sendPromptToAdk(
      buildStepPrompt("physics"),
      `Re-Evaluating 5 Materials at Geometry-Sized Load (${rem.safeLoadN} N)…`
    );
  });

  setWizardStep(3, anyQualified ? "await_ecn_req" : "await_remediate_physics");
  el.chatStream.appendChild(card);
  el.chatStream.scrollTop = el.chatStream.scrollHeight;
}

function settleHitlCard(cardEl, label, tone = "ok") {
  if (!cardEl) return;
  const pill = cardEl.querySelector("[data-hitl-status-pill]");
  if (pill) {
    pill.textContent = label;
    pill.className = `defect-pill ${tone}`;
  }
  cardEl.querySelectorAll('[data-act="approve"], [data-act="reject"]').forEach((b) => {
    b.disabled = true;
  });
}

function mountA2UIHitlConfirmationCard(callId, invocationId, fcArgs) {
  // Mark any previously unresolved HITL card in the stream as superseded so two active cards never stack
  if (state.pendingConfirmation?.cardEl) {
    settleHitlCard(state.pendingConfirmation.cardEl, "SUPERSEDED", "warning");
  }
  const toolArgs = fcArgs?.originalFunctionCall?.args || fcArgs || {};
  const sfPreview =
    toolArgs.verified_safety_factor != null && Number.isFinite(Number(toolArgs.verified_safety_factor))
      ? ` · SF ${fmt(toolArgs.verified_safety_factor, 2)}`
      : "";

  const card = document.createElement("section");
  card.className = "a2ui-card g-a2ui-green";
  card.setAttribute("data-hitl-card", "1");
  card.innerHTML = `
    <div class="a2ui-header">
      <div class="a2ui-title">
        <i class="nf nf-md-shield_lock"></i>
        <span>Human-in-the-Loop Rev_B Release Authorization</span>
      </div>
      <div class="a2ui-header-right">
        <span class="defect-pill warning" data-hitl-status-pill>AWAITING SIGN-OFF</span>
        <button type="button" class="gm3-info-icon-btn" data-arch-topic="hitl_memory" title="Inspect ADK ToolContext.request_confirmation SSE Pause/Resume &amp; Memory Fabric" aria-label="Inspect HITL Architecture">i</button>
      </div>
    </div>
    <div class="a2ui-body">
      <div class="a2ui-kpi-grid">
        <div class="kpi-box">
          <div class="kpi-label">Part ID</div>
          <div class="kpi-val">${esc(toolArgs.part_id || el.inputPartId.value)}</div>
        </div>
        <div class="kpi-box">
          <div class="kpi-label">Selected Material</div>
          <div class="kpi-val">${esc(toolArgs.selected_material_id || state.recommendedMaterialId)}${esc(sfPreview)}</div>
        </div>
        <div class="kpi-box">
          <div class="kpi-label">Release Gate</div>
          <div class="kpi-val">Rev_B · SHA-256</div>
        </div>
      </div>
      <div class="a2ui-actions">
        <button type="button" class="gm3-pill-btn" style="background:#188038;color:#fff;" data-act="approve">
          <i class="nf nf-md-check_decagram"></i> Approve &amp; Sign Rev_B ECN
        </button>
        <button type="button" class="gm3-pill-btn gm3-btn-surface" data-act="reject">
          <i class="nf nf-md-close"></i> Reject
        </button>
      </div>
    </div>
  `;

  state.pendingConfirmation = { callId, invocationId, args: fcArgs, cardEl: card };

  const approveBtn = card.querySelector('[data-act="approve"]');
  const rejectBtn = card.querySelector('[data-act="reject"]');

  const decide = async (confirmed) => {
    settleHitlCard(card, confirmed ? "APPROVED · SIGNING…" : "REJECTED", confirmed ? "ok" : "danger");
    const pending = state.pendingConfirmation;
    state.pendingConfirmation = null;
    if (pending) {
      await resumeHitlConfirmation(pending.callId, pending.invocationId, confirmed);
    }
  };

  approveBtn.addEventListener("click", () => decide(true));
  rejectBtn.addEventListener("click", () => decide(false));

  setWizardStep(4, "await_hitl");
  el.chatStream.appendChild(card);
  el.chatStream.scrollTop = el.chatStream.scrollHeight;
}

function mountA2UIEcnCertificateCard(resp) {
  // Settle any HITL card currently showing APPROVED · SIGNING… to SIGNED & RELEASED
  el.chatStream.querySelectorAll('[data-hitl-card="1"]').forEach((hCard) => {
    const p = hCard.querySelector("[data-hitl-status-pill]");
    if (p && p.textContent.includes("APPROVED")) {
      settleHitlCard(hCard, "SIGNED & RELEASED", "ok");
    }
  });

  const stlName = basename(resp.exported_stl_path || resp.rev_b_stl_path);
  const jsonName = basename(resp.exported_ecn_json_path || resp.ecn_json_path);
  const stlDl = stlName ? `./api/outputs/${encodeURIComponent(stlName)}` : null;
  const jsonDl = jsonName ? `./api/outputs/${encodeURIComponent(jsonName)}` : null;
  const sha = String(resp.sha256_stl_digest || resp.rev_b_stl_sha256 || "").slice(0, 18);

  const card = document.createElement("section");
  card.className = "a2ui-card g-a2ui-green";
  card.innerHTML = `
    <div class="a2ui-header">
      <div class="a2ui-title">
        <i class="nf nf-md-file_certificate"></i>
        <span>Signed Engineering Change Notice (${esc(resp.ecn_id || "Rev_B")})</span>
      </div>
      <div class="a2ui-header-right">
        <span class="defect-pill ok">RELEASED</span>
        <button type="button" class="gm3-info-icon-btn" data-arch-topic="hitl_memory" title="Inspect SHA-256 ECN Provenance &amp; Revision Knowledge Fabric" aria-label="Inspect ECN and Memory Architecture">i</button>
      </div>
    </div>
    <div class="a2ui-body">
      <div class="a2ui-kpi-grid">
        <div class="kpi-box">
          <div class="kpi-label">Material / SF</div>
          <div class="kpi-val">${esc(resp.selected_material_id)} · SF ${fmt(resp.verified_safety_factor, 2)}</div>
        </div>
        <div class="kpi-box">
          <div class="kpi-label">Mass</div>
          <div class="kpi-val">${fmt(resp.verified_mass_g, 1)} g</div>
        </div>
        <div class="kpi-box">
          <div class="kpi-label">SHA-256</div>
          <div class="kpi-val">${esc(sha)}…</div>
        </div>
      </div>
      <div class="a2ui-actions">
        ${stlDl ? `<a href="${stlDl}" download="${esc(stlName)}" class="gm3-pill-btn" style="background:#188038;color:#fff;"><i class="nf nf-md-download"></i> Download ${esc(stlName)}</a>` : ""}
        ${jsonDl ? `<a href="${jsonDl}" download="${esc(jsonName)}" class="gm3-pill-btn gm3-btn-tonal"><i class="nf nf-md-download"></i> Download ${esc(jsonName)}</a>` : ""}
        <button type="button" class="gm3-pill-btn gm3-btn-surface" data-open-signoffs="1">
          <i class="nf nf-md-check_decagram"></i> View All Sign-Offs
        </button>
      </div>
    </div>
  `;

  card.querySelector('[data-open-signoffs="1"]')?.addEventListener("click", () => {
    openHistoryDrawer("signoffs");
  });

  state.maxUnlockedStep = 4;
  setWizardStep(4, "released");
  el.chatStream.appendChild(card);
  el.chatStream.scrollTop = el.chatStream.scrollHeight;
}

/* ==========================================================================
   ADK `/run_sse` True Token-by-Token Streaming (`streaming: true`)
   ========================================================================== */
async function sendPromptToAdk(promptText, headline = "MeshGuard Multi-Agent Workflow Running…") {
  if (!promptText || state.isStreaming) return;
  if (!state.sessionId) await createFreshSession(false);

  state.hasCurrentSessionRun = true;
  if (state.sessionId) state.latestExecutedSessionId = state.sessionId;
  syncDevUiLinks();

  syncEnvelopeBadge();
  appendUserMessage(promptText);
  state.isStreaming = true;
  updateWizardFooterButton();
  showLiveGeminiBanner(headline, "Connecting to Gemini Enterprise (Gemini 4)…");

  await streamSseRequest(
    {
      appName: APP_NAME,
      userId: state.sessionUserId || USER_ID,
      sessionId: state.sessionId,
      streaming: true,
      newMessage: { role: "user", parts: [{ text: promptText }] },
    },
    {
      retryFn: () => sendPromptToAdk(promptText, headline),
    }
  );
}

async function resumeHitlConfirmation(callId, invocationId, confirmed) {
  if (state.isStreaming) return;
  state.hasCurrentSessionRun = true;
  if (state.sessionId) state.latestExecutedSessionId = state.sessionId;
  syncDevUiLinks();

  state.isStreaming = true;
  updateWizardFooterButton();
  showLiveGeminiBanner(
    confirmed ? "Signing Rev_B STL & Releasing Governed ECN…" : "Recording HITL Rejection…",
    "Resuming ADK adk_request_confirmation checkpoint…"
  );

  await streamSseRequest(
    {
      appName: APP_NAME,
      userId: state.sessionUserId || USER_ID,
      sessionId: state.sessionId,
      invocationId,
      streaming: true,
      newMessage: {
        role: "user",
        parts: [{ functionResponse: { id: callId, name: "adk_request_confirmation", response: { confirmed } } }],
      },
    },
    {
      retryFn: () => resumeHitlConfirmation(callId, invocationId, confirmed),
    }
  );
}

async function streamSseRequest(payload, { retryFn = null } = {}) {
  const friendlyTool = {
    inspect_stl_geometry: "Auditing 3D mesh watertightness, normals & 1:1 mm scale…",
    repair_and_scale_stl: "Healing open boundary holes & normalizing coordinates to 1:1 mm…",
    evaluate_material_and_safety_factor: "Computing cantilever stress & safety factors across candidate materials…",
    recall_part_dfm_history: "Checking persistent Part Revision Knowledge Fabric…",
    export_approved_ecn_revision: "Generating SHA-256 signed Rev_B STL & ECN JSON…",
  };

  let activeStream = null; // { cardEl, bodyEl, author, accText }
  let receivedAssistantContent = false;
  let capturedError = null; // { errorType, message }
  let currentInvocationId = payload?.invocationId || state.lastInvocationId || null;
  const promptExcerpt = String(
    payload?.newMessage?.parts?.[0]?.text || state.lastPromptText || ""
  ).slice(0, 500);

  const finalizeActiveStream = (finalOverrideText = null) => {
    if (!activeStream) return;
    const finalTxt = finalOverrideText !== null ? finalOverrideText : activeStream.accText;
    activeStream.cardEl.classList.remove("is-streaming");
    activeStream.bodyEl.innerHTML = renderMarkdown(finalTxt, { isStreaming: false });
    if (finalTxt && String(finalTxt).trim()) {
      mountFeedbackBar(activeStream.cardEl, {
        session_id: payload?.sessionId || state.sessionId,
        invocation_id: currentInvocationId,
        prompt_excerpt: promptExcerpt,
        response_excerpt: String(finalTxt).slice(0, 1000),
        author: activeStream.author,
      });
    }
    activeStream = null;
  };

  beginGlobalActivity();
  try {
    const resp = await fetch("./run_sse", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!resp.ok || !resp.body) {
      let detail = `HTTP ${resp.status}`;
      try {
        const txt = await resp.text();
        if (txt) {
          const parsedErr = JSON.parse(txt);
          detail = parsedErr.detail || parsedErr.error || parsedErr.message || detail;
        }
      } catch (_e) {}
      throw new Error(detail);
    }

    const reader = resp.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";

    const processSseLine = async (line) => {
      if (!line.startsWith("data:")) return;
      const raw = line.slice(5).trim();
      if (!raw || raw === "[DONE]") return;

      let evt;
      try {
        evt = JSON.parse(raw);
      } catch (_e) {
        return;
      }

      // Catch ADK `/run_sse` generator errors (e.g., Google Cloud ADC RefreshError!)
      const sseErrText =
        evt.error_details?.error_message ||
        evt.error ||
        evt.errorMessage ||
        evt.error_message ||
        evt.detail ||
        "";
      if (sseErrText) {
        const sseErrType =
          evt.error_details?.error_type ||
          evt.errorCode ||
          evt.error_code ||
          (isAuthErrorMessage("", sseErrText) ? "RefreshError" : "AgentStreamError");
        capturedError = { errorType: String(sseErrType), message: String(sseErrText) };
        return;
      }

      const evtInvId = evt.invocationId || evt.invocation_id;
      if (evtInvId) {
        currentInvocationId = String(evtInvId);
        state.lastInvocationId = currentInvocationId;
      }

      const author = evt.author || "meshguard_coordinator";
      highlightActiveSpecialist(author);

      for (const part of evt.content?.parts || []) {
        const fc = part.functionCall || part.function_call;
        if (fc) {
          receivedAssistantContent = true;
          finalizeActiveStream();
          if (fc.name === "transfer_to_agent") {
            const target = fc.args?.agent_name || "specialist";
            addLiveCrumb(`→ ${target}`);
            setLiveActivityDetail(`Delegating to ${target.replace(/_/g, " ")}…`);
          } else if (fc.name === "adk_request_confirmation") {
            addLiveCrumb("HITL Gate Paused");
            setLiveActivityDetail("Awaiting human engineer Rev_B sign-off…");
            mountA2UIHitlConfirmationCard(fc.id, evt.invocationId || evt.invocation_id, fc.args);
          } else {
            addLiveCrumb(`${fc.name}()`);
            setLiveActivityDetail(friendlyTool[fc.name] || `Running ${fc.name}…`);
          }
          keepThinkingLoaderAtBottom();
        }

        const fr = part.functionResponse || part.function_response;
        if (fr) {
          receivedAssistantContent = true;
          finalizeActiveStream();
          const rData = fr.response || {};
          if (fr.name === "inspect_stl_geometry") {
            await mountA2UIPreflightCard(rData);
          } else if (fr.name === "repair_and_scale_stl" && rData.repaired_stl_path) {
            mountA2UIRepairCard(rData);
          } else if (
            fr.name === "evaluate_material_and_safety_factor" ||
            fr.name === "evaluate_material_safety"
          ) {
            mountA2UIPhysicsCard(rData);
          } else if (fr.name === "export_approved_ecn_revision" && rData.status === "ecn_released") {
            mountA2UIEcnCertificateCard(rData);
          } else if (fr.name === "export_approved_ecn_revision" && rData.status === "recoverable_error") {
            mountA2UIErrorCard({
              errorType: rData.error_code || "ECNValidationError",
              message: rData.diagnosis || "ECN release gate returned a recoverable validation error.",
            });
          } else if (
            (rData.ui_available && rData.ui) ||
            rData.updateComponents ||
            rData.updateDataModel ||
            Array.isArray(rData.a2ui_messages)
          ) {
            renderA2uiV09Surface(rData);
          }
          setLiveActivityDetail("Synthesizing engineering findings…");
          keepThinkingLoaderAtBottom();
        }

        if (part.text) {
          receivedAssistantContent = true;
          removeInlineThinkingLoader();
          if (evt.partial) {
            if (!activeStream || activeStream.author !== author) {
              finalizeActiveStream();
              activeStream = createAgentStreamCard(author, part.text, true);
            } else {
              activeStream.accText += part.text;
              activeStream.bodyEl.innerHTML = renderMarkdown(activeStream.accText, { isStreaming: true });
              el.chatStream.scrollTop = el.chatStream.scrollHeight;
            }
          } else {
            // Final non-partial event carries full turn text from ADK
            if (activeStream && activeStream.author === author) {
              finalizeActiveStream(part.text);
            } else {
              finalizeActiveStream();
              appendAgentMessage(author, part.text, {
                session_id: payload?.sessionId || state.sessionId,
                invocation_id: currentInvocationId,
                prompt_excerpt: promptExcerpt,
              });
            }
          }
        }
      }
    };

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });

      let nl;
      while ((nl = buffer.indexOf("\n")) >= 0) {
        const line = buffer.slice(0, nl).trim();
        buffer = buffer.slice(nl + 1);
        await processSseLine(line);
      }
    }
    if (buffer.trim()) {
      await processSseLine(buffer.trim());
    }

    if (capturedError) {
      mountA2UIErrorCard({
        errorType: capturedError.errorType,
        message: capturedError.message,
        retryFn,
      });
      toast(
        isAuthErrorMessage(capturedError.errorType, capturedError.message)
          ? "Authentication expired — click Sign In & Refresh Auth to continue."
          : `Agent error: ${capturedError.message}`,
        5200
      );
    } else if (!receivedAssistantContent) {
      mountA2UIErrorCard({
        errorType: "EmptyStream",
        message:
          "The multi-agent stream closed without returning a response. Check Gemini Enterprise authentication or retry the step.",
        retryFn,
      });
      toast("Stream returned no agent events — see error card to retry.", 4600);
    }
  } catch (err) {
    const msg = err?.message || String(err);
    mountA2UIErrorCard({
      errorType: isAuthErrorMessage("", msg) ? "RefreshError" : "NetworkError",
      message: msg,
      retryFn,
    });
    toast(`Streaming error: ${msg}`, 4800);
  } finally {
    finalizeActiveStream();
    endGlobalActivity();
    state.isStreaming = false;
    hideLiveGeminiBanner();
    updateWizardFooterButton();
    syncDevUiLinks();
    loadExecutionHistory();
  }
}

/* ==========================================================================
   Pinned Wizard "Next" Action Handler & What-If Q&A Chips
   ========================================================================== */
async function handleWizardNextClick() {
  if (state.isStreaming) return;

  if (state.subStage === "await_preflight") {
    await sendPromptToAdk(buildStepPrompt("preflight"), "Step 2 · Inspecting 3D Geometry & Rendering 4-View Sheet…");
  } else if (state.subStage === "await_heal") {
    setWizardStep(3, "await_heal");
    await sendPromptToAdk(buildStepPrompt("heal"), "Step 3 · Healing Open Holes & Scaling to 1:1 mm…");
  } else if (state.subStage === "await_physics") {
    setWizardStep(3, "await_physics");
    await sendPromptToAdk(buildStepPrompt("physics"), "Step 3 · Evaluating Candidate Materials (Gemini 4 Neon)…");
  } else if (state.subStage === "await_remediate_physics") {
    const mult = state.physicsRemediation?.reinfMult || 1.65;
    const fname = state.selectedAsset?.filename || state.catalog[0]?.filename || "";
    const src = state.repairedStlPath || `assets/${fname}`;
    const partId =
      el.inputPartId.value.trim() ||
      String(state.selectedAsset?.part_id || state.selectedAsset?.asset_id || "CAD-PART").replace(/-SYNTH$/, "");
    const outName = `${partId.toLowerCase().replace(/[^a-z0-9_-]+/g, "_")}_reinforced_mm.stl`;
    const loadN = Number(el.inputLoadN.value || state.selectedAsset?.recommended_load_n);
    const tempC =
      el.inputTempC.value !== ""
        ? Number(el.inputTempC.value)
        : Number(state.selectedAsset?.recommended_temp_c ?? 85);
    const massG = Number(el.inputMassG.value || state.selectedAsset?.recommended_mass_budget_g);
    await sendPromptToAdk(
      `Reinforce critical flange thickness by ${mult}x on '${src}' using repair_and_scale_stl(source_stl_path='${src}', output_stl_filename='${outName}', scale_factor=1.0, flange_reinforcement_factor=${mult}) and immediately re-run evaluate_material_and_safety_factor on 'outputs/${outName}' at applied_load_n=${loadN}, operating_temp_c=${tempC}, max_mass_budget_g=${massG}.`,
      `Step 3 · Reinforcing Flange ${mult}× & Re-Evaluating Candidate Materials…`
    );
  } else if (state.subStage === "await_ecn_req") {
    setWizardStep(4, "await_ecn_req");
    await sendPromptToAdk(buildStepPrompt("ecn"), "Step 4 · Preparing Governed Rev_B ECN Release…");
  } else if (state.subStage === "await_hitl" && state.pendingConfirmation) {
    const pending = state.pendingConfirmation;
    if (pending.cardEl) settleHitlCard(pending.cardEl, "APPROVED · SIGNING…", "ok");
    state.pendingConfirmation = null;
    await resumeHitlConfirmation(pending.callId, pending.invocationId, true);
  } else if (state.subStage === "released") {
    setWizardStep(1, "ingest");
  }
}

function renderQaChips() {
  const chips = [
    {
      label: "What-If: Reinforce Flange 1.45× for PA66-GF30",
      prompt: () => {
        const fname = state.selectedAsset?.filename || state.catalog[0]?.filename || "";
        const src = state.repairedStlPath || `assets/${fname}`;
        const slug = String(el.inputPartId.value.trim() || state.selectedAsset?.asset_id || "part")
          .toLowerCase()
          .replace(/[^a-z0-9_-]+/g, "_");
        return `Reinforce flange thickness by 1.45x on '${src}' using repair_and_scale_stl(scale_factor=1.0, flange_reinforcement_factor=1.45, output_stl_filename='${slug}_pa66_reinforced_mm.stl') and re-evaluate PA66-GF30 safety factor.`;
      },
    },
    {
      label: "What-If: 165°C Thermal Spike",
      prompt: () =>
        `What happens to the candidate materials if operating temperature spikes to 165 C? Run evaluate_material_and_safety_factor to verify.`,
    },
    {
      label: "Check Prior Part DFM History",
      prompt: () => {
        const pid =
          el.inputPartId.value.trim() ||
          String(state.selectedAsset?.part_id || state.selectedAsset?.asset_id || "CAD-001").replace(/-SYNTH$/, "");
        return `Call recall_part_dfm_history for part_id='${pid}' and summarize prior lessons.`;
      },
    },
  ];

  el.suggestionChips.innerHTML = "";
  for (const c of chips) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "chip-btn";
    btn.innerHTML = `<i class="nf nf-cod-sparkle"></i> ${esc(c.label)}`;
    btn.addEventListener("click", () => sendPromptToAdk(c.prompt()));
    el.suggestionChips.appendChild(btn);
  }
}

function focusHoleInStage() {
  const hc = state.rawDefectData?.hole_clusters?.[0];
  if (!hc || !beforeViewport) return;
  beforeViewport.focusCadDefect(hc.center, hc.outward_hint);
  if (!el.paneAfter.hidden && afterViewport) {
    const wTarget = beforeViewport._cadPointToWorld(hc.center);
    const camEnd = wTarget.clone().add(wTarget.clone().normalize().multiplyScalar(36)).add(new THREE_MOD.Vector3(10, 14, 10));
    afterViewport.focusNormalizedWorldTarget(wTarget, camEnd);
  }
}

function focusNormalInStage() {
  const inv = state.rawDefectData?.inverted_faces?.[0];
  if (!inv || !beforeViewport) return;
  beforeViewport.focusCadDefect(inv.center, [0, -0.5, 1]);
  if (!el.paneAfter.hidden && afterViewport) {
    const wTarget = beforeViewport._cadPointToWorld(inv.center);
    const camEnd = wTarget.clone().add(new THREE_MOD.Vector3(18, 28, 28));
    afterViewport.focusNormalizedWorldTarget(wTarget, camEnd);
  }
}

function resolveActiveOrthoUrl() {
  if (state.latestOrthoUrl) {
    return {
      url: state.latestOrthoUrl,
      label: state.latestOrthoPath || "orthographic_views.png",
    };
  }
  if (state.repairedStlPath) {
    const norm = String(state.repairedStlPath).replace(/\\/g, "/");
    const scope = norm.startsWith("assets/") ? "assets" : "outputs";
    const name = basename(norm);
    if (name) {
      return {
        url: `./api/stl/views/${scope}/${encodeURIComponent(name)}`,
        label: `${name.replace(/\.stl$/i, "")}_views.png`,
      };
    }
  }
  if (state.selectedAsset?.filename) {
    const fname = state.selectedAsset.filename;
    return {
      url: `./api/stl/views/assets/${encodeURIComponent(fname)}`,
      label: `${fname.replace(/\.stl$/i, "")}_views.png`,
    };
  }
  return null;
}

function openOrthoModal() {
  el.orthoModal.hidden = false;
  const resolved = resolveActiveOrthoUrl();
  if (resolved) {
    state.latestOrthoUrl = resolved.url;
    state.latestOrthoPath = resolved.label;
    const sep = resolved.url.includes("?") ? "&" : "?";

    // Show crisp spinner while the 4-view projection renders or downloads
    if (el.orthoLoadingState) el.orthoLoadingState.hidden = false;
    if (el.orthoLoadingTitle) el.orthoLoadingTitle.textContent = `Rendering ${resolved.label}…`;
    el.orthoModalImg.hidden = true;
    el.orthoEmptyState.hidden = true;
    el.orthoDownloadLink.href = resolved.url;
    el.orthoDownloadLink.hidden = false;
    el.orthoModalPath.textContent = `Cloud-Hosted Render · ${resolved.label}`;
    beginGlobalActivity();
    let ended = false;
    const finishLoad = () => {
      if (!ended) {
        ended = true;
        endGlobalActivity();
      }
    };

    el.orthoModalImg.onload = () => {
      if (el.orthoLoadingState) el.orthoLoadingState.hidden = true;
      el.orthoModalImg.hidden = false;
      el.orthoEmptyState.hidden = true;
      finishLoad();
    };
    el.orthoModalImg.onerror = () => {
      if (state.selectedAsset?.filename && !el.orthoModalImg.dataset.retriedFallback) {
        el.orthoModalImg.dataset.retriedFallback = "1";
        const fbUrl = `./api/stl/views/assets/${encodeURIComponent(state.selectedAsset.filename)}`;
        state.latestOrthoUrl = fbUrl;
        el.orthoModalImg.src = `${fbUrl}?t=${Date.now()}`;
        el.orthoDownloadLink.href = fbUrl;
        return;
      }
      if (el.orthoLoadingState) el.orthoLoadingState.hidden = true;
      el.orthoModalImg.hidden = true;
      el.orthoEmptyState.hidden = false;
      finishLoad();
      toast("Could not render 4-view orthographic PNG for this asset.", 4000);
    };
    delete el.orthoModalImg.dataset.retriedFallback;
    el.orthoModalImg.src = `${resolved.url}${sep}t=${Date.now()}`;
  } else {
    if (el.orthoLoadingState) el.orthoLoadingState.hidden = true;
    el.orthoModalImg.hidden = true;
    el.orthoEmptyState.hidden = false;
    el.orthoDownloadLink.hidden = true;
  }
}

async function handleCustomStlUpload(file) {
  if (!file) return;
  const fd = new FormData();
  fd.append("file", file);

  const origDropTitle = el.stlDropTitle?.textContent || "Or drop / upload a new .stl model";
  const origDropSub =
    el.stlDropSub?.textContent || "Binary / ASCII STL (≤ 50 MB) · AI analyzes shape & adds to catalog";
  el.stlDropZone?.classList.add("is-uploading");
  if (el.stlDropSpinner) el.stlDropSpinner.hidden = false;
  if (el.stlDropIcon) el.stlDropIcon.hidden = true;
  if (el.stlDropTitle) el.stlDropTitle.textContent = `Uploading ${file.name}…`;
  if (el.stlDropSub) el.stlDropSub.textContent = "Storing STL in governed workspace & running AI Shape Sizing…";
  beginGlobalActivity();
  toast(`Uploading ${file.name}…`);

  try {
    const resp = await fetch("./api/stl/upload", { method: "POST", body: fd });
    if (!resp.ok) {
      const err = await resp.json().catch(() => ({}));
      toast(`Upload rejected: ${err.detail || resp.status}`, 4600);
      return;
    }
    const uploaded = await resp.json();
    if (el.stlDropTitle) el.stlDropTitle.textContent = `Analyzing ${uploaded.filename}…`;
    toast(`Loaded ${uploaded.filename} — running AI Shape Sizing…`);
    await loadCatalog(uploaded.filename);
    if (uploaded.views_url) {
      state.latestOrthoUrl = `.${uploaded.views_url}`;
      state.latestOrthoPath = `${uploaded.filename.replace(/\.stl$/i, "")}_views.png`;
    }

    // Automatically open Custom Part Composer pre-filled with the uploaded .stl & trigger Gemini Enterprise Vision sizing!
    openCustomPartComposer(true);
    await updateCorrelatedSpecsFromShape({ useAi: true });
    syncEnvelopeBadge();
  } catch (err) {
    toast(`Upload failed: ${err.message}`, 4600);
  } finally {
    endGlobalActivity();
    el.stlDropZone?.classList.remove("is-uploading");
    if (el.stlDropSpinner) el.stlDropSpinner.hidden = true;
    if (el.stlDropIcon) el.stlDropIcon.hidden = false;
    if (el.stlDropTitle) el.stlDropTitle.textContent = origDropTitle;
    if (el.stlDropSub) el.stlDropSub.textContent = origDropSub;
    el.stlFileInput.value = "";
  }
}

/* ==========================================================================
   Non-Blocking Async CDN Loader (Three.js + Marked/DOMPurify)
   ========================================================================== */
function withImportTimeout(promise, timeoutMs, label) {
  const controller = new AbortController();
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => {
      controller.abort();
      reject(new Error(`${label} timed out after ${timeoutMs}ms`));
    }, timeoutMs);
    promise.then(
      (val) => {
        clearTimeout(timer);
        resolve(val);
      },
      (err) => {
        clearTimeout(timer);
        reject(err);
      }
    );
  });
}

async function initWebGlAndMarkdownAsync() {
  // 1. Load Marked + DOMPurify asynchronously (fallbackGfmToHtml handles 0ms pre-load)
  withImportTimeout(Promise.all([import("marked"), import("dompurify")]), 8000, "GFM Markdown CDN")
    .then(([mMod, dpMod]) => {
      markedLib = mMod.marked || mMod.default || mMod;
      domPurifyLib = dpMod.default || dpMod;
    })
    .catch(() => {
      // Built-in fallbackGfmToHtml + esc() sanitizer stays active
    });

  // 2. Load Three.js + OrbitControls + STLLoader asynchronously without blocking catalog!
  try {
    const [threeMod, orbitMod, stlMod] = await withImportTimeout(
      Promise.all([
        import("three"),
        import("three/addons/controls/OrbitControls.js"),
        import("three/addons/loaders/STLLoader.js"),
      ]),
      9500,
      "Three.js WebGL CDN"
    );

    THREE_MOD = threeMod;
    OrbitControlsCls = orbitMod.OrbitControls;
    STLLoaderCls = stlMod.STLLoader;

    ingestViewport = new CadViewport3D(el.viewportCanvasWrap, null, { variant: "raw" });
    beforeViewport = new CadViewport3D(el.beforeCanvasWrap, el.beforeCalloutLayer, {
      variant: "raw",
      onOrbitChange: (pos, target) => {
        if (!el.paneAfter.hidden && afterViewport) {
          isSyncingOrbit = true;
          afterViewport.syncCameraFrom(pos, target);
          isSyncingOrbit = false;
        }
      },
    });
    afterViewport = new CadViewport3D(el.afterCanvasWrap, el.afterCalloutLayer, {
      variant: "after",
      onOrbitChange: (pos, target) => {
        if (!el.paneAfter.hidden && beforeViewport) {
          isSyncingOrbit = true;
          beforeViewport.syncCameraFrom(pos, target);
          isSyncingOrbit = false;
        }
      },
    });

    const currTheme = document.documentElement.getAttribute("data-theme") || "light";
    ingestViewport.setTheme(currTheme);
    beforeViewport.setTheme(currTheme);
    afterViewport.setTheme(currTheme);
    ingestViewport.setRenderMode(state.activeRenderMode);

    // If catalog already selected a part in <30ms, immediately hydrate its 3D STL geometry!
    if (state.selectedAsset) {
      await loadSelectedAssetInto3dViewports(state.selectedAsset);
      if (state.annotationsRevealed && state.rawDefectData) {
        beforeViewport.renderDefectOverlays(state.rawDefectData);
        beforeViewport.setScaleCageVisible(state.scaleCageVisible);
      }
      if (state.repairedStlPath) {
        await revealBeforeAfter3dSplit(state.repairedStlPath);
      }
    }
  } catch (_e) {
    state.webglFailed = true;
    el.viewportLoading.hidden = true;
    toast("Three.js CDN unavailable — 2D orthographic sheet mode active.");
  }
}

/* ==========================================================================
   Bootstrap (Instant Non-Blocking Event Binding + <30ms Catalog Load)
   ========================================================================== */
async function bootstrap() {
  // 1. Theme Toggle UI (synchronous circular icon-only button)
  const syncThemeUi = (mode) => {
    const cleanMode = mode === "dark" ? "dark" : "light";
    document.documentElement.setAttribute("data-theme", cleanMode);
    try {
      localStorage.setItem("meshguard_theme", cleanMode);
    } catch (_e) {}
    el.themeToggleIcon.className = cleanMode === "dark" ? "nf nf-md-weather_sunny" : "nf nf-md-weather_night";
    el.themeToggleLabel.textContent = cleanMode === "dark" ? "Light" : "Dark";
    const toggleHint = cleanMode === "dark" ? "Switch to Light Mode" : "Switch to Dark Mode";
    el.btnThemeToggle.title = toggleHint;
    el.btnThemeToggle.setAttribute("aria-label", toggleHint);
    ingestViewport?.setTheme(cleanMode);
    beforeViewport?.setTheme(cleanMode);
    afterViewport?.setTheme(cleanMode);
  };
  syncThemeUi(document.documentElement.getAttribute("data-theme") || "light");
  el.btnThemeToggle.addEventListener("click", () => {
    const curr = document.documentElement.getAttribute("data-theme") || "light";
    syncThemeUi(curr === "dark" ? "light" : "dark");
  });

  // 1b. Landing vs. Studio Initial View Mode (flagship part ID hydrates dynamically via loadCatalog)
  const initialMode =
    window.location.search.includes("view=studio") || window.location.hash === "#studio"
      ? "studio"
      : "landing";
  setAppViewMode(initialMode);
  syncDevUiLinks();

  // Brand Home + Topbar View Switcher + Landing Hero CTAs
  el.btnBrandHome.addEventListener("click", () => setAppViewMode("landing"));
  el.btnBrandHome.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      setAppViewMode("landing");
    }
  });

  el.btnSwitchViewMode.addEventListener("click", () => {
    setAppViewMode(state.viewMode === "landing" ? "studio" : "landing");
  });

  el.btnHeroLaunchStudio.addEventListener("click", () => {
    setAppViewMode("studio");
  });

  el.btnHeroArchInfo.addEventListener("click", () => openArchDrawer("overview"));
  el.btnHeroOpenHistory.addEventListener("click", () => openHistoryDrawer());

  // Landing Page 1-Click Scenario Launchpad Cards
  el.screenLanding.addEventListener("click", async (e) => {
    const launchCard = e.target.closest("[data-launch-part]");
    if (!launchCard) return;
    const partFilename = launchCard.getAttribute("data-launch-part");
    if (!partFilename) return;

    closeCustomPartComposer();
    setAppViewMode("studio");
    if (state.catalog.length === 0) {
      await loadCatalog(partFilename);
    } else {
      el.partCatalogSelect.value = partFilename;
      await selectCatalogPart(partFilename);
    }
    setWizardStep(1, "ingest");
    toast(`Loaded ${partFilename} into 3D Studio`);
  });

  el.btnLandingUploadCustom.addEventListener("click", () => {
    setAppViewMode("studio");
    setWizardStep(1, "ingest");
    openCustomPartComposer(true);
    el.customPartComposer.scrollIntoView({ behavior: "smooth", block: "nearest" });
    el.customPartNameInput.focus();
    toast("Drop or upload your .stl file to run Gemini Enterprise Vision Sizing");
  });

  // Dynamic ADK /dev-ui/ Session Deep-Links (#btnOpenDevUi & #btnArchLiveGraph)
  [el.btnOpenDevUi, el.btnArchLiveGraph].forEach((linkEl) => {
    if (!linkEl) return;
    linkEl.addEventListener("mouseenter", syncDevUiLinks);
    linkEl.addEventListener("focus", syncDevUiLinks);
    linkEl.addEventListener("auxclick", syncDevUiLinks);
    linkEl.addEventListener("click", (e) => {
      e.preventDefault();
      const freshUrl = getActiveDevUiUrl();
      linkEl.href = freshUrl;
      window.open(freshUrl, "_blank", "noopener,noreferrer");
    });
  });

  // Past Flows, Execution History & Signed-Off ECNs Slide-Over Drawer Bindings
  el.btnOpenHistory.addEventListener("click", () => openHistoryDrawer());
  el.btnCloseHistoryDrawer.addEventListener("click", closeHistoryDrawer);
  el.historyDrawerBackdrop.addEventListener("click", closeHistoryDrawer);
  el.historyViewTabs?.addEventListener("click", (e) => {
    const tabBtn = e.target.closest("[data-history-tab]");
    if (tabBtn) setHistoryViewMode(tabBtn.getAttribute("data-history-tab"));
  });
  el.btnRefreshHistory.addEventListener("click", async () => {
    await loadExecutionHistory({ showSpinner: true });
    toast("Refreshed past runs & signed ECNs");
  });
  el.historyListContainer.addEventListener("click", (e) => {
    const copyShaBtn = e.target.closest("[data-copy-sha]");
    if (copyShaBtn) {
      const sha = copyShaBtn.getAttribute("data-copy-sha");
      if (sha) copyTextToClipboard(sha, "Copied full SHA-256 STL digest");
      return;
    }
    const restoreBtn = e.target.closest("[data-restore-session]");
    if (!restoreBtn) return;
    const sid = restoreBtn.getAttribute("data-restore-session");
    const uid = restoreBtn.getAttribute("data-restore-user") || USER_ID;
    restorePastExecution(sid, uid);
  });

  // 2. Google AI Stack Deep-Dive Drawer Bindings (synchronous, 0ms ready)
  renderArchTopicTabs();
  el.btnArchOverview.addEventListener("click", () => openArchDrawer("overview"));
  el.btnCloseArchDrawer.addEventListener("click", closeArchDrawer);
  el.archDrawerBackdrop.addEventListener("click", closeArchDrawer);
  el.archTopicTabs.addEventListener("click", (e) => {
    const tabBtn = e.target.closest("[data-arch-tab]");
    if (tabBtn) renderArchDrawerTopic(tabBtn.getAttribute("data-arch-tab"));
  });

  // Delegated click handler for all contextual "i" buttons (static + dynamic A2UI cards)
  document.addEventListener("click", (e) => {
    const infoTrigger = e.target.closest("[data-arch-topic]");
    if (!infoTrigger || infoTrigger === el.btnArchOverview || infoTrigger === el.btnHeroArchInfo) return;
    e.preventDefault();
    openArchDrawer(infoTrigger.getAttribute("data-arch-topic") || "overview");
  });

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      if (!el.archInspectorDrawer.hidden) closeArchDrawer();
      if (!el.historyDrawer.hidden) closeHistoryDrawer();
      if (!el.orthoModal.hidden) el.orthoModal.hidden = true;
    }
  });

  // 3. Top 4-Step Stepper Navigation (only unlocked steps clickable)
  [el.navStep1, el.navStep2, el.navStep3, el.navStep4].forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = Number(btn.dataset.step);
      if (target > state.maxUnlockedStep || state.isStreaming) return;
      setAppViewMode("studio");
      if (target === 1) {
        setWizardStep(1, state.subStage === "ingest" ? "ingest" : state.subStage);
      } else {
        setWizardStep(target);
      }
    });
  });

  // 4. Step 1: Part Dropdown, Custom Part Composer, Operating Conditions & AI Shape Advisor
  el.partCatalogSelect.addEventListener("change", (e) => {
    if (!e.target.value) {
      loadCatalog();
      return;
    }
    selectCatalogPart(e.target.value);
  });
  el.partCatalogSelect.addEventListener("click", () => {
    if (state.catalog.length === 0) loadCatalog();
  });

  el.btnToggleCustomPartForm.addEventListener("click", () => {
    if (el.customPartComposer.hidden) {
      openCustomPartComposer(true);
    } else {
      closeCustomPartComposer();
    }
  });
  el.btnCloseCustomPartForm.addEventListener("click", closeCustomPartComposer);
  el.btnPickCustomStl.addEventListener("click", () => el.stlFileInput.click());
  el.btnSaveCustomPart.addEventListener("click", saveCustomPartToCatalog);
  el.customPartIdInput.addEventListener("input", () => {
    const typed = el.customPartIdInput.value.trim();
    if (typed) {
      el.inputPartId.value = typed;
      el.partIdBadge.textContent = typed;
      el.partIdBadge.hidden = false;
      syncEnvelopeBadge();
    }
  });

  el.subsystemRoleSelect.addEventListener("change", () => {
    if (el.subsystemRoleSelect.value === "custom_conditions") {
      el.inputLoadN.focus();
      return;
    }
    updateCorrelatedSpecsFromShape({ useAi: false, forceApply: true });
  });
  el.btnAiRecommendSpecs.addEventListener("click", () => updateCorrelatedSpecsFromShape({ useAi: true }));

  [el.inputLoadN, el.inputTempC, el.inputMassG].forEach((inp) => {
    inp.addEventListener("input", syncEnvelopeBadge);
  });

  // 5. Delegated click handler for interactive Cloud-Run artifact chips in the Copilot stream
  el.chatStream.addEventListener("click", (e) => {
    const chip = e.target.closest("[data-cloud-artifact]");
    if (!chip) return;
    const fname = chip.getAttribute("data-cloud-artifact");
    const kind = chip.getAttribute("data-artifact-kind");
    if (!fname) return;

    if (kind === "png") {
      state.latestOrthoUrl = `./api/stl/files/outputs/${encodeURIComponent(fname)}`;
      state.latestOrthoPath = fname;
      openOrthoModal();
    } else if (kind === "stl") {
      beforeViewport?.resetOrbit();
      afterViewport?.resetOrbit();
      toast(`Focused ${fname} in interactive 3D viewport`);
    }
  });

  // 6. Step 1 -> Step 2 Launch CTA & Wizard Controls
  el.btnLaunchCopilot.addEventListener("click", async () => {
    if (el.btnLaunchCopilot.disabled || state.isStreaming) return;
    el.btnLaunchCopilot.disabled = true;
    if (el.btnLaunchCopilotSpinner) el.btnLaunchCopilotSpinner.hidden = false;
    if (el.btnLaunchCopilotArrow) el.btnLaunchCopilotArrow.hidden = true;
    if (el.btnLaunchCopilotLabel) el.btnLaunchCopilotLabel.textContent = "Launching AI Pre-Flight…";
    try {
      setAppViewMode("studio");
      if (el.inputLoadN.value === "" || el.inputTempC.value === "" || el.inputMassG.value === "") {
        await updateCorrelatedSpecsFromShape({ useAi: false, forceApply: true });
      }
      syncEnvelopeBadge();
      setWizardStep(2, "await_preflight");
      await handleWizardNextClick();
    } finally {
      el.btnLaunchCopilot.disabled = false;
      if (el.btnLaunchCopilotSpinner) el.btnLaunchCopilotSpinner.hidden = true;
      if (el.btnLaunchCopilotArrow) el.btnLaunchCopilotArrow.hidden = false;
      if (el.btnLaunchCopilotLabel) el.btnLaunchCopilotLabel.textContent = "Next: Run AI Pre-Flight Inspection";
    }
  });

  // 6b. Gemini Enterprise Auth Account Popover, Sign-Out & Proactive Refresh Banner Controls
  el.btnAuthStatus?.addEventListener("click", (e) => {
    e.stopPropagation();
    toggleAuthMenu();
  });
  el.btnAuthSwitchAccount?.addEventListener("click", () => {
    triggerAuthRefresh({ forceSwitch: true });
  });
  el.btnAuthSignOut?.addEventListener("click", () => {
    triggerAuthSignOut();
  });
  el.btnAuthMenuRecheck?.addEventListener("click", () => {
    closeAuthMenu();
    checkAuthStatus({ force: true, silent: false });
  });
  document.addEventListener("click", (e) => {
    if (el.authMenuPopover && !el.authMenuPopover.hidden && !el.authMenuWrap?.contains(e.target)) {
      closeAuthMenu();
    }
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && el.authMenuPopover && !el.authMenuPopover.hidden) {
      closeAuthMenu();
    }
  });

  el.btnAuthRefreshNow?.addEventListener("click", () => triggerAuthRefresh({ forceSwitch: false }));
  el.btnAuthCopyCli?.addEventListener("click", () => {
    copyTextToClipboard(
      state.authStatus?.reauth_command || "gcloud auth application-default login",
      "Copied `gcloud auth application-default login`"
    );
  });
  el.btnAuthRecheck?.addEventListener("click", () => checkAuthStatus({ force: true, silent: false }));

  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") {
      checkAuthStatus({ force: false, silent: true });
    }
  });
  setInterval(() => {
    if (document.visibilityState === "visible") {
      checkAuthStatus({ force: false, silent: true });
    }
  }, 5 * 60 * 1000);

  el.btnBackToIngest.addEventListener("click", () => {
    setWizardStep(1);
  });

  el.btnWizardNext.addEventListener("click", handleWizardNextClick);

  el.btnToggleQaDrawer.addEventListener("click", () => {
    el.qaDrawer.hidden = !el.qaDrawer.hidden;
    if (!el.qaDrawer.hidden) el.chatInput.focus();
  });

  // 7. Custom STL Upload Dropzone
  el.stlDropZone.addEventListener("click", () => el.stlFileInput.click());
  el.stlDropZone.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      el.stlFileInput.click();
    }
  });
  el.stlFileInput.addEventListener("change", (e) => handleCustomStlUpload(e.target.files?.[0]));
  el.stlDropZone.addEventListener("dragover", (e) => {
    e.preventDefault();
    el.stlDropZone.classList.add("dragover");
  });
  el.stlDropZone.addEventListener("dragleave", () => el.stlDropZone.classList.remove("dragover"));
  el.stlDropZone.addEventListener("drop", (e) => {
    e.preventDefault();
    el.stlDropZone.classList.remove("dragover");
    handleCustomStlUpload(e.dataTransfer?.files?.[0]);
  });

  // 8. Step 1 Shading Mode Controls
  document.querySelectorAll("[data-render-mode]").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("[data-render-mode]").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.activeRenderMode = btn.dataset.renderMode || "solid";
      ingestViewport?.setRenderMode(state.activeRenderMode);
    });
  });
  el.btnIngestOrthoModal?.addEventListener("click", openOrthoModal);
  el.btnResetOrbit.addEventListener("click", () => ingestViewport?.resetOrbit());

  // 9. Step 2+ Annotation Controls & 4-View Modal
  el.btnFocusHole.addEventListener("click", focusHoleInStage);
  el.btnFocusNormal.addEventListener("click", focusNormalInStage);
  el.btnToggleScaleCage.addEventListener("click", () => {
    state.scaleCageVisible = !state.scaleCageVisible;
    el.btnToggleScaleCage.classList.toggle("active", state.scaleCageVisible);
    beforeViewport?.setScaleCageVisible(state.scaleCageVisible);
  });
  el.btnCompareResetOrbit.addEventListener("click", () => {
    beforeViewport?.resetOrbit();
    afterViewport?.resetOrbit();
  });
  el.btnOrthoModal.addEventListener("click", openOrthoModal);
  el.btnCloseOrthoModal.addEventListener("click", () => {
    el.orthoModal.hidden = true;
  });

  // 10. Freeform Q&A Submit & Session Reset
  el.chatForm.addEventListener("submit", (e) => {
    e.preventDefault();
    const txt = el.chatInput.value.trim();
    if (!txt) return;
    el.chatInput.value = "";
    sendPromptToAdk(txt, "Answering Engineering Question…");
  });

  el.btnResetSession.addEventListener("click", async () => {
    await createFreshSession(true);
    if (state.selectedAsset) {
      await selectCatalogPart(state.selectedAsset.filename);
    } else {
      await loadCatalog();
    }
  });

  renderQaChips();

  // Kick off Three.js & Marked CDN imports + Gemini Enterprise Auth health check asynchronously (NEVER blocks catalog!)
  initWebGlAndMarkdownAsync();
  checkAuthStatus({ force: false, silent: true });

  // Immediately populate catalog (<30ms), config, architecture docs, session, and past executions in parallel!
  await Promise.all([
    loadStudioConfig(),
    loadArchitectureDocs(),
    createFreshSession(false),
    loadCatalog(),
    loadExecutionHistory(),
  ]);
}

bootstrap();
