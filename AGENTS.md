# AGENTS.md — MeshGuard NPD Workspace Invariants & AgentOps Constitution

This repository implements **MeshGuard NPD**, an Enterprise Automotive New Product Development (NPD) 3D Asset Pre-Flight, DFM Gatekeeping, and Physics-Grounded Material Triage Agent built on Google Cloud Agent Development Kit (`google-adk`).

Every human contributor and coding agent operating in this workspace MUST strictly enforce the following non-negotiable invariants across all phases of development, testing, infrastructure provisioning, and documentation.

---

## 1. Repository Root Rule
- **Root-Level Project Layout:** All project configuration and source files (`pyproject.toml`, `Dockerfile`, `Makefile`, `README.md`, `AGENTS.md`, `.env.example`, `src/`, `skills/`, `scripts/`, `data/`, `assets/`, `outputs/`, `infra/`, `tests/`) MUST live directly at the repository root.
- **No Nested Project Wrappers:** Never nest the repository inside an extra wrapper subfolder. Anyone cloning the Git URL must immediately have a runnable root project.
- **Clean Git Hygiene:** Local scratch docs (`reference/`), local virtual environments (`.venv/`), SQLite databases (`*.db`), generated artifacts, and `.env` files must be excluded from version control via `.gitignore` (except deterministic golden test fixtures or explicitly tracked demo schemas).

## 2. ADK Version, Tooling & Zero-Secret Security
- **Framework & Dependency Manager:** Use Python `>=3.11`, `google-adk>=2.7.0`, and isolated virtual environments (`uv` via `pyproject.toml` in CI/Docker or `.venv` with `--only-binary=:all:` on binary-allowlisted workstations). Never run global `pip install`.
- **Zero Hardcoded Secrets:** Never hardcode API keys, OAuth tokens, service account JSON blobs, database passwords, or private GCP project credentials anywhere in `src/`, `scripts/`, `tests/`, `infra/`, or `.github/`.
- **Secret Injection Only:** All runtime credentials MUST resolve through `src/meshguard/security/secrets.py` (Google Cloud Secret Manager primary with Application Default Credentials / environment variable fallback for local development).

## 3. No Raw Prints & Structured Observability
- **Zero `print()` in `src/`:** Never use `print()` anywhere inside `src/meshguard/`.
- **Single-Line Structured JSON Logging:** All runtime events, tool invocations, guardrail checks, and memory operations MUST emit single-line JSON records via `src/meshguard/observability/logging.py` (`timestamp`, `severity`/`level`, `trace_id`, `span_id`, `agent_name`, `event_type`, `payload`) compatible with Google Cloud Logging.
- **Active PII Scrubbing:** Every log payload and memory persistence write MUST pass through `src/meshguard/security/pii_redactor.py` (Google Cloud DLP primary + deterministic regex fallback for emails, phone numbers, VINs, supplier contract IDs, and API keys) prior to serialization or storage.

## 4. Deterministic Physics & 1:1 Millimeter Discipline
- **Zero Hallucinated Engineering Numbers:** An LLM is strictly forbidden from inventing, estimating, or extrapolating bounding boxes, mesh volumes, surface areas, bending stresses, masses, or structural safety factors.
- **1:1 Millimeter World Law:** Automotive CAD pre-flight operates strictly in **1:1 millimeter (`mm`)** world coordinates (`N`, `mm`, `MPa = N/mm²`, `g`, `°C`). Any asset detected in inch scale (`~25.4x` dimensional anomaly) MUST be flagged and deterministically scaled via `repair_and_scale_stl` before structural sign-off.
- **Deterministic Tool Authority:** All mesh topology checks (`trimesh` + `numpy`) and cantilever/flange bending stress + safety-factor calculations MUST execute inside strongly typed Python tools, and post-model guardrails must verify cited safety factors against session state tool outputs.

## 5. Guided Error Recovery (Never Crash on Domain Failures)
- **Structured Recovery Payloads:** Every ADK tool MUST validate inputs/outputs with strict Pydantic v2 schemas (`extra="forbid"`, numeric bounds, path-confinement checks) and catch recoverable engineering or input failures.
- **Actionable LLM Guidance:** Instead of raising unhandled Python tracebacks on non-watertight meshes, inch-scale anomalies, missing STL files, or thermal ceiling violations, tools MUST return a structured JSON payload:
  - `status`: `"recoverable_error"`
  - `error_code`: Machine-readable domain code (e.g., `"UNIT_SCALE_INCH_ANOMALY"`, `"NON_WATERTIGHT_MESH"`, `"THERMAL_CEILING_EXCEEDED"`)
  - `diagnosis`: Human- and LLM-readable root-cause explanation with physical units
  - `recommended_next_tool`: Exact tool name to invoke next (or escalation instruction)
  - `suggested_parameters`: Concrete parameter dictionary to remediate the failure

## 6. Modular Architecture & Documentation Indexing
- **Dedicated Module Isolation:** Core AgentOps capabilities (tools, Pydantic schemas, prompt constitutions, model routing, multi-agent orchestration, guardrails, observability, PII redaction, secret management, memory fabric, evaluation suites, and IaC) MUST remain cleanly separated in dedicated, descriptively named modules without burying critical patterns in monolithic files.
- **Architecture Indexing:** `README.md` MUST maintain a clear **Enterprise AgentOps Architecture Index** linking each production capability to exact relative file paths, classes/functions, and automated verification tests.

## 7. Developer Commands & Progressive-Disclosure Skills Catalog

### Canonical Developer `Makefile` Targets
- `make setup` — Verify `.venv` or sync Python 3.11+ dependencies via `uv`.
- `make demo-asset` — Generate the synthetic flawed automotive STL (`assets/bracket_rev_a.stl`).
- `make fetch-stls` — Fetch real-world open-source automotive STL benchmarks into `assets/`.
- `make studio` — Launch the unified MeshGuard 3D Generative Studio + ADK server on `:8080`.
- `make test` — Run the full `pytest` unit, integration, and golden evaluation suite.
- `make eval` — Execute the deterministic Golden Dataset CLI regression harness (`scripts/run_evals.py`).
- `make lint` — Run Ruff lint checks plus the strict `T20` zero-`print()` gate on `src/`.
- `make secret-scan` — Scan governed source, test, CI, and IaC files for hardcoded keys or secrets.
- `make tf-check` — Validate Terraform formatting, HCL balance, and policy constraints in `infra/terraform`.

### Progressive-Disclosure Skills Catalog Router (`google.adk.tools.skill_toolset.SkillToolset`)
Loaded lazily (`SkillDiscoveryMode.LAZY` via `src/meshguard/skills_loader.py`) so all 5 L1 summaries stay under `< 500` co-loaded tokens while L2 `SKILL.md` procedures and L3 `references/*.md` engineering playbooks load strictly on demand:

| Skill Name | Tier | Owner | Path |
| --- | --- | --- | --- |
| `inspecting-stl-topology` | `read-only` | `cad-metrology-team` | `skills/inspecting-stl-topology/SKILL.md` |
| `healing-non-manifold-meshes` | `draft-only` | `cad-metrology-team` | `skills/healing-non-manifold-meshes/SKILL.md` |
| `qualifying-automotive-polymers` | `read-only` | `materials-dfm-team` | `skills/qualifying-automotive-polymers/SKILL.md` |
| `qualifying-automotive-metals` | `read-only` | `materials-dfm-team` | `skills/qualifying-automotive-metals/SKILL.md` |
| `publishing-governed-ecn` | `action-allowed` | `plm-compliance-team` | `skills/publishing-governed-ecn/SKILL.md` |

