## Summary

<!-- Describe what changed, why it was needed, and any architectural or physics trade-offs. -->

## Linked Issue / Feedback Item

<!-- Reference issue ID, bug tracker ID, or exported `EVAL-FB-*` feedback case ID if applicable. -->

## Verification Evidence

<!-- Paste local command summaries (`make lint`, `make secret-scan`, `make tf-check`, `pytest`, `run_evals.py`). -->
- [ ] `make lint` (Ruff + strict `T20` zero-`print()` check on `src/`)
- [ ] `uv run mypy src/meshguard`
- [ ] `make secret-scan`
- [ ] `make tf-check`
- [ ] `uv run pytest -v --cov=meshguard --cov-report=term-missing`
- [ ] `uv run python scripts/run_evals.py --mode deterministic` (`28/28`)

---

## AgentOps & AI-Generated Code Review Checklist

Every PR (especially AI-assisted or agent-authored changes) MUST verify all invariants from `AGENTS.md`:

- [ ] **Deterministic Physics & 1:1 Millimeter Discipline Verified:** Zero LLM-estimated bounding boxes, volumes, bending stresses, masses, or safety factors; all engineering numbers originate from deterministic Python tools in `N`, `mm`, `MPa`, `g`, `°C`.
- [ ] **Zero Raw `print()` in `src/`:** All runtime events use single-line structured JSON logging via `src/meshguard/observability/logging.py` (`ruff check --select T20 src` passes with 0 violations).
- [ ] **Zero Hardcoded Secrets & Active PII Scrubbing:** No API keys, OAuth tokens, passwords, or private GCP project IDs in source, scripts, tests, IaC, or workflows; all logs, session writes, ECN artifacts, feedback rows, and memory writes pass through `PIIRedactor`.
- [ ] **Strict Pydantic v2 Schemas & Guided Error Recovery:** All tool inputs/outputs enforce `extra="forbid"`, numeric bounds, and `assets/` / `outputs/` path confinement; recoverable domain failures return `GuidedErrorResponse` (`status="recoverable_error"`).
- [ ] **28-Case Golden Evals & Mocked-LLM E2E Trajectory Green:** All 28 golden scenarios (`EVAL-001..EVAL-028`) and offline ADK `Runner` trajectory tests pass 100% without GCP credentials.
- [ ] **HITL Governance & Prompt-Injection Resilience:** Irreversible ECN release remains gated by `FunctionTool(..., require_confirmation=True)` and authoritative session-state checks; direct/indirect prompt injection and memory poisoning defenses remain covered.
- [ ] **Human Line-by-Line Review of AI-Generated Code:** All AI-generated code, prompts, skills (`SKILL.md`), Terraform HCL, and eval assertions were inspected line-by-line for correctness, over-fitting, and hidden regressions.
