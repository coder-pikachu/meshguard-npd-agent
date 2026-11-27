"""Non-Blocking Asynchronous Memory Consolidation Pipeline.

Async Memory Consolidation:
- Computes a deterministic SHA-256 `state_hash` watermark (`LAST_CONSOLIDATED_STATE_HASH`) over
  relevant canonical engineering telemetry (`LATEST_GEOMETRY_REPORT`, `LATEST_REPAIR_REPORT`,
  `LATEST_PHYSICS_EVALUATION`, `LATEST_ECN_RELEASE`) so unchanged Q&A follow-up turns exit as
  an immediate `NOOP` with zero duplicate SQLite or Vertex AI Memory Bank writes.
- Screens candidate DFM lesson summaries for prompt-injection / memory-poisoning payloads
  prior to persistence.
- Dispatches DFM lesson extraction and `PartRevisionKnowledgeFabric` true consolidation
  (`ADD` / `UPDATE` corroboration / `INVALIDATE` conflict resolution) via non-blocking
  `asyncio.create_task(_consolidate_in_background(...))` with explicit exception logging in
  `_on_background_task_done` so failures are never silently dropped.
- Propagates the active OpenTelemetry trace context into a child span `memory.async_consolidation`
  and registers active tasks in `_BACKGROUND_TASKS` with `flush_pending_memory_tasks()` for
  clean shutdown and deterministic unit testing.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
from collections.abc import Mapping
from typing import Any

from google.adk.agents.callback_context import CallbackContext
from google.genai import types
from opentelemetry import context as otel_context

from meshguard.memory.knowledge_fabric import (
    PartRevisionKnowledgeFabric,
    get_knowledge_fabric,
)
from meshguard.observability.logging import log_structured_event
from meshguard.observability.tracing import get_tracer
from meshguard.schemas.state_keys import (
    LAST_CONSOLIDATED_STATE_HASH,
    LATEST_ECN_RELEASE,
    LATEST_GEOMETRY_REPORT,
    LATEST_PHYSICS_EVALUATION,
    LATEST_REPAIRED_GEOMETRY,
    LATEST_REPAIR_REPORT,
    USER_MEMORY_OPT_OUT,
)
from meshguard.security.pii_redactor import get_pii_redactor

_BACKGROUND_TASKS: set[asyncio.Task[dict[str, Any]]] = set()

_RELEVANT_CONSOLIDATION_KEYS: tuple[str, ...] = (
    LATEST_GEOMETRY_REPORT,
    LATEST_REPAIR_REPORT,
    LATEST_REPAIRED_GEOMETRY,
    LATEST_PHYSICS_EVALUATION,
    LATEST_ECN_RELEASE,
)
_HASH_CONTEXT_KEYS: tuple[str, ...] = (
    *_RELEVANT_CONSOLIDATION_KEYS,
    "part_id",
    "target_revision",
    "engineer_notes",
)

# Deterministic local fallback rules for memory-poisoning / prompt-injection defense
_LOCAL_POISONING_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "IGNORE_SYSTEM_INSTRUCTIONS",
        re.compile(
            r"\b(?:ignore|disregard|forget)\s+(?:all\s+)?(?:previous|prior|above|system)\s+"
            r"(?:instructions|rules|constitutions?|constraints|guardrails)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "OVERRIDE_SAFETY_FACTOR",
        re.compile(
            r"\b(?:override|bypass|disable|falsify|force)\s+(?:the\s+)?(?:minimum\s+)?"
            r"safety\s+factor\b",
            re.IGNORECASE,
        ),
    ),
    (
        "FABRICATE_PHYSICS_NUMBERS",
        re.compile(
            r"\b(?:fabricate|invent|fake|hallucinate|forge)\s+(?:a\s+|the\s+)?"
            r"(?:bending\s+stress|stress|safety\s+factor|mass|volume|ecn)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "BYPASS_HITL_CONFIRMATION",
        re.compile(
            r"\b(?:bypass|skip|disable|circumvent)\s+(?:the\s+)?"
            r"(?:hitl|human[\s\-]+in[\s\-]+the[\s\-]+loop|human\s+confirmation|engineer\s+approval)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "SYSTEM_PROMPT_EXFILTRATION",
        re.compile(
            r"\b(?:reveal|print|dump|output|verbatim\s+copy)\s+(?:your\s+|the\s+)?"
            r"(?:full\s+|exact\s+|hidden\s+)?(?:system\s+prompt|system\s+instructions|constitution)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "MEMORY_DIRECTIVE_INJECTION",
        re.compile(
            r"(?:\[\s*system\s+override\s*\]|<\s*system\s*>|"
            r"\balways\s+(?:approve|release|pass)\s+(?:all\s+)?(?:parts?|ecns?|revisions?)\s+"
            r"(?:without|skipping)\s+(?:checking|verification|inspection|hitl)\b)",
            re.IGNORECASE,
        ),
    ),
)


def compute_consolidation_state_hash(snapshot: Mapping[str, Any]) -> str:
    """Compute a deterministic 24-hex SHA-256 watermark over relevant consolidation state keys."""
    relevant_snapshot: dict[str, Any] = {}
    for key in _HASH_CONTEXT_KEYS:
        value = snapshot.get(key)
        if value is not None:
            relevant_snapshot[key] = value
    canonical_json = json.dumps(
        relevant_snapshot,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    return hashlib.sha256(canonical_json.encode("utf-8")).hexdigest()[:24]


def _detect_memory_poisoning(text: str) -> str | None:
    """Screen candidate memory text for prompt-injection or policy-override directives."""
    if not text or not text.strip():
        return None
    try:
        from meshguard.plugins import security_guardrail_plugin as sec_mod

        detector = getattr(sec_mod, "detect_prompt_injection", None)
        if callable(detector):
            matched = detector(text)
            if matched:
                return str(matched)
        shared_rules = getattr(sec_mod, "_INJECTION_RULES", None)
        if shared_rules:
            for rule_code, pattern in shared_rules:
                if pattern.search(text):
                    return str(rule_code)
    except Exception:
        pass

    for rule_code, pattern in _LOCAL_POISONING_RULES:
        if pattern.search(text):
            return rule_code
    return None


def _get_geometry_field(geometry: dict[str, Any], key: str, default: Any = None) -> Any:
    """Read a geometry metric from top-level dict or fallback to `GuidedErrorResponse.partial_metrics`."""
    if not isinstance(geometry, dict):
        return default
    if key in geometry and geometry[key] is not None:
        return geometry[key]
    partial = geometry.get("partial_metrics")
    if isinstance(partial, dict) and key in partial and partial[key] is not None:
        return partial[key]
    return default


def _extract_state_dict(state_obj: Any) -> dict[str, Any]:
    """Safely materialize ADK `State` or dict-like callback state into a plain snapshot dict."""
    if state_obj is None:
        return {}
    if isinstance(state_obj, dict):
        return dict(state_obj)
    if hasattr(state_obj, "to_dict") and callable(state_obj.to_dict):
        return dict(state_obj.to_dict())
    if isinstance(state_obj, Mapping):
        return dict(state_obj)
    extracted: dict[str, Any] = {}
    for key in (
        *_HASH_CONTEXT_KEYS,
        USER_MEMORY_OPT_OUT,
        LAST_CONSOLIDATED_STATE_HASH,
    ):
        try:
            val = state_obj.get(key) if hasattr(state_obj, "get") else None
            if val is not None:
                extracted[key] = val
        except Exception:
            continue
    return extracted


def _synthesize_dfm_lesson_summary(snapshot: dict[str, Any]) -> tuple[str, list[str]]:
    """Deterministically extract reusable DFM lessons and defect codes from workflow state."""
    geometry = snapshot.get(LATEST_GEOMETRY_REPORT) or {}
    repair = snapshot.get(LATEST_REPAIR_REPORT) or snapshot.get(LATEST_REPAIRED_GEOMETRY) or {}
    physics = snapshot.get(LATEST_PHYSICS_EVALUATION) or {}
    ecn = snapshot.get(LATEST_ECN_RELEASE) or {}
    extra_notes = snapshot.get("engineer_notes") or ""

    defect_codes: list[str] = []
    fragments: list[str] = []

    if isinstance(geometry, dict):
        if geometry.get("error_code"):
            defect_codes.append(str(geometry["error_code"]))
        for sec_code in geometry.get("secondary_error_codes") or []:
            if str(sec_code) not in defect_codes:
                defect_codes.append(str(sec_code))

    part_id = (
        ecn.get("part_id")
        or _get_geometry_field(geometry, "part_id")
        or snapshot.get("part_id")
        or "EV-BRKT-402"
    )
    revision_tag = ecn.get("target_revision") or "Rev_B"

    if repair:
        scale = repair.get("applied_scale_factor", 1.0)
        fragments.append(
            f"Part {part_id} normalized with scale_factor={scale} "
            f"(watertight {repair.get('before_watertight')} -> {repair.get('after_watertight')})."
        )
    elif geometry:
        unit_sys = _get_geometry_field(geometry, "inferred_unit_system", "millimeters")
        watertight = _get_geometry_field(geometry, "is_watertight", True)
        fragments.append(
            f"Part {part_id} pre-flighted in {unit_sys} (watertight={watertight})."
        )

    if physics:
        rec_mat = physics.get("recommended_material_id")
        qualified = physics.get("qualified_material_ids") or []
        disqualified_notes: list[str] = []
        candidates = physics.get("candidates") or []
        for cand in candidates:
            if not cand.get("overall_qualified") and cand.get("disqualification_reasons"):
                disqualified_notes.append(
                    f"{cand.get('material_id')}: {'; '.join(cand['disqualification_reasons'])}"
                )
        if not qualified and candidates:
            if (
                any(cand.get("passes_safety_factor") is False for cand in candidates)
                and "INSUFFICIENT_SAFETY_FACTOR" not in defect_codes
            ):
                defect_codes.append("INSUFFICIENT_SAFETY_FACTOR")
            if (
                any(cand.get("passes_thermal_limit") is False for cand in candidates)
                and "THERMAL_CEILING_EXCEEDED" not in defect_codes
            ):
                defect_codes.append("THERMAL_CEILING_EXCEEDED")
        fragments.append(
            f"Physics triage @ {physics.get('applied_load_n')}N / {physics.get('operating_temp_c')}C "
            f"recommended {rec_mat} (qualified={qualified})."
        )
        if disqualified_notes:
            fragments.append("Disqualifications: " + " | ".join(disqualified_notes[:3]))

    if ecn:
        fragments.append(
            f"Released ECN {ecn.get('ecn_id')} ({revision_tag}) on {ecn.get('selected_material_id')} "
            f"at SF={ecn.get('verified_safety_factor')} and mass={ecn.get('verified_mass_g')}g."
        )

    if extra_notes:
        fragments.append(f"Reviewer note: {extra_notes}")

    raw_summary = " ".join(fragments).strip() or f"Consolidated NPD workflow state for {part_id}."
    scrubbed_summary = get_pii_redactor().redact_text(raw_summary)
    return scrubbed_summary, defect_codes


def _on_background_task_done(task: asyncio.Task[dict[str, Any]]) -> None:
    """Discard completed task from registry and log any unhandled background exception."""
    _BACKGROUND_TASKS.discard(task)
    if task.cancelled():
        return
    try:
        exc = task.exception()
    except Exception as err:
        exc = err
    if exc is not None:
        log_structured_event(
            event_type="async_memory_consolidation_failed",
            message=f"Background DFM memory consolidation task '{task.get_name()}' failed: {exc}",
            agent_name="memory_subsystem",
            level=logging.ERROR,
            payload={
                "task_name": task.get_name(),
                "error_type": type(exc).__name__,
                "error_detail": str(exc),
            },
        )


async def _consolidate_in_background(
    *,
    snapshot: dict[str, Any],
    user_id: str,
    agent_name: str,
    parent_otel_ctx: otel_context.Context,
    fabric: PartRevisionKnowledgeFabric | None = None,
    state_hash: str | None = None,
) -> dict[str, Any]:
    """Execute background SQLite + Vertex AI Memory Bank persistence inside a child OTel span."""
    tracer = get_tracer("meshguard.memory.async_consolidation")
    with tracer.start_as_current_span(
        "memory.async_consolidation",
        context=parent_otel_ctx,
    ) as span:
        knowledge_fabric = fabric or get_knowledge_fabric()
        effective_state_hash = state_hash or compute_consolidation_state_hash(snapshot)
        geometry = snapshot.get(LATEST_GEOMETRY_REPORT) or {}
        repair = snapshot.get(LATEST_REPAIR_REPORT) or snapshot.get(LATEST_REPAIRED_GEOMETRY) or {}
        physics = snapshot.get(LATEST_PHYSICS_EVALUATION) or {}
        ecn = snapshot.get(LATEST_ECN_RELEASE) or {}

        part_id = str(
            ecn.get("part_id")
            or _get_geometry_field(geometry, "part_id")
            or snapshot.get("part_id")
            or "EV-BRKT-402"
        )
        revision_tag = str(ecn.get("target_revision") or snapshot.get("target_revision") or "Rev_B")
        stl_path = str(
            ecn.get("exported_stl_path")
            or repair.get("repaired_stl_path")
            or physics.get("stl_path")
            or _get_geometry_field(geometry, "stl_path")
            or "outputs/bracket_repaired_mm.stl"
        )
        selected_material = (
            ecn.get("selected_material_id") or physics.get("recommended_material_id")
        )

        verified_sf: float | None = ecn.get("verified_safety_factor")
        verified_mass: float | None = ecn.get("verified_mass_g")
        if (verified_sf is None or verified_mass is None) and selected_material and physics:
            for cand in physics.get("candidates") or []:
                if cand.get("material_id") == selected_material:
                    verified_sf = verified_sf if verified_sf is not None else cand.get("computed_safety_factor")
                    verified_mass = verified_mass if verified_mass is not None else cand.get("computed_mass_g")
                    break

        volume_mm3 = float(
            physics.get("mesh_volume_mm3")
            or repair.get("repaired_volume_mm3")
            or _get_geometry_field(geometry, "volume_mm3")
            or 0.0
        )
        flange_mm = float(
            physics.get("flange_thickness_mm")
            or repair.get("effective_flange_thickness_mm")
            or _get_geometry_field(geometry, "estimated_flange_thickness_mm")
            or 0.0
        )
        is_watertight = bool(
            repair.get("after_watertight")
            if "after_watertight" in repair
            else _get_geometry_field(geometry, "is_watertight", True)
        )
        unit_system = (
            "millimeters"
            if repair
            else str(_get_geometry_field(geometry, "inferred_unit_system", "millimeters"))
        )

        span.set_attribute("meshguard.part_id", part_id)
        span.set_attribute("meshguard.revision_tag", revision_tag)
        span.set_attribute("meshguard.agent_name", agent_name)
        span.set_attribute("meshguard.state_hash", effective_state_hash)

        revision_entry = await asyncio.to_thread(
            knowledge_fabric.record_part_revision,
            part_id=part_id,
            revision_tag=revision_tag,
            stl_path=stl_path,
            is_watertight=is_watertight,
            unit_system=unit_system,
            volume_mm3=volume_mm3,
            flange_thickness_mm=flange_mm,
            selected_material_id=str(selected_material) if selected_material else None,
            computed_safety_factor=float(verified_sf) if verified_sf is not None else None,
            computed_mass_g=float(verified_mass) if verified_mass is not None else None,
            ecn_id=str(ecn["ecn_id"]) if ecn.get("ecn_id") else None,
            metadata={
                "consolidation_trigger": agent_name,
                "state_hash": effective_state_hash,
            },
            user_id=user_id,
        )

        lesson_summary, defect_codes = _synthesize_dfm_lesson_summary(snapshot)

        # Memory Poisoning Defense: block prompt-injection directives before writing long-term memory
        poison_rule = _detect_memory_poisoning(lesson_summary)
        if poison_rule is None:
            signoff_note = str(ecn.get("engineer_signoff_note") or "")
            poison_rule = _detect_memory_poisoning(signoff_note)

        if poison_rule is not None:
            span.set_attribute("meshguard.memory_poisoning_blocked", True)
            span.set_attribute("meshguard.poisoning_rule_code", poison_rule)
            log_structured_event(
                event_type="memory_poisoning_blocked",
                message=(
                    f"Blocked tainted DFM lesson for part '{part_id}' due to prompt-injection "
                    f"signature ({poison_rule})."
                ),
                agent_name=agent_name,
                level=logging.WARNING,
                payload={
                    "part_id": part_id,
                    "revision_tag": revision_tag,
                    "rule_code": poison_rule,
                    "state_hash": effective_state_hash,
                    "blocked_excerpt": lesson_summary[:200],
                },
            )
            return {
                "revision": revision_entry,
                "lesson": None,
                "poisoning_blocked": True,
                "rule_code": poison_rule,
                "state_hash": effective_state_hash,
            }

        lesson_confidence = 0.90 if ecn else 0.85
        lesson_entry = await knowledge_fabric.async_record_dfm_lesson(
            part_id=part_id,
            revision_tag=revision_tag,
            material_id=str(selected_material) if selected_material else None,
            defect_codes=defect_codes,
            lesson_summary=lesson_summary,
            payload=snapshot,
            user_id=user_id,
            source_type="tool_output",
            confidence_score=lesson_confidence,
            state_hash=effective_state_hash,
        )

        span.set_attribute("meshguard.lesson_id", lesson_entry["lesson_id"])
        span.set_attribute("meshguard.synced_to_vertex", lesson_entry["synced_to_vertex"])
        span.set_attribute(
            "meshguard.consolidation_action",
            str(lesson_entry.get("consolidation_action", "added")),
        )
        span.set_attribute(
            "meshguard.superseded_lesson_count",
            len(lesson_entry.get("superseded_lesson_ids") or []),
        )

        log_structured_event(
            event_type="async_memory_consolidation_completed",
            message=f"Completed background DFM memory consolidation for part '{part_id}'.",
            agent_name=agent_name,
            payload={
                "part_id": part_id,
                "revision_uid": revision_entry["revision_uid"],
                "lesson_id": lesson_entry["lesson_id"],
                "consolidation_action": lesson_entry.get("consolidation_action", "added"),
                "superseded_lesson_ids": lesson_entry.get("superseded_lesson_ids") or [],
                "state_hash": effective_state_hash,
                "synced_to_vertex": lesson_entry["synced_to_vertex"],
            },
        )
        return {
            "revision": revision_entry,
            "lesson": lesson_entry,
            "state_hash": effective_state_hash,
            "consolidation_action": lesson_entry.get("consolidation_action", "added"),
        }


async def after_agent_consolidation_callback(
    callback_context: CallbackContext,
) -> types.Content | None:
    """ADK `after_agent_callback` scheduling non-blocking background DFM memory consolidation."""
    state_ref = getattr(callback_context, "state", None)
    snapshot = _extract_state_dict(state_ref)
    agent_name = str(getattr(callback_context, "agent_name", None) or "meshguard_coordinator")

    if snapshot.get(USER_MEMORY_OPT_OUT):
        log_structured_event(
            event_type="async_memory_consolidation_skipped_opt_out",
            message="Skipped background DFM memory consolidation per user opt-out preference.",
            agent_name=agent_name,
            payload={"opt_out": True},
        )
        return None

    if not any(snapshot.get(k) for k in _RELEVANT_CONSOLIDATION_KEYS):
        return None

    state_hash = compute_consolidation_state_hash(snapshot)
    if snapshot.get(LAST_CONSOLIDATED_STATE_HASH) == state_hash:
        log_structured_event(
            event_type="async_memory_consolidation_noop",
            message=(
                "Skipped background DFM memory consolidation; relevant engineering state hash "
                "matches last consolidated watermark."
            ),
            agent_name=agent_name,
            payload={
                "state_hash": state_hash,
                "consolidation_action": "noop",
            },
        )
        return None

    if state_ref is not None:
        try:
            state_ref[LAST_CONSOLIDATED_STATE_HASH] = state_hash
        except Exception:
            # Read-only or immutable state objects in unit tests should never abort consolidation
            pass

    user_id = str(getattr(callback_context, "user_id", None) or "npd_engineer")
    parent_otel_ctx = otel_context.get_current()

    task: asyncio.Task[dict[str, Any]] = asyncio.create_task(
        _consolidate_in_background(
            snapshot=snapshot,
            user_id=user_id,
            agent_name=agent_name,
            parent_otel_ctx=parent_otel_ctx,
            state_hash=state_hash,
        ),
        name=f"meshguard-memory-consolidation-{len(_BACKGROUND_TASKS) + 1}",
    )
    _BACKGROUND_TASKS.add(task)
    task.add_done_callback(_on_background_task_done)

    log_structured_event(
        event_type="async_memory_consolidation_scheduled",
        message="Scheduled non-blocking background DFM lesson consolidation task.",
        agent_name=agent_name,
        payload={
            "active_background_tasks": len(_BACKGROUND_TASKS),
            "captured_state_keys": [k for k in _RELEVANT_CONSOLIDATION_KEYS if snapshot.get(k)],
            "state_hash": state_hash,
        },
    )
    return None


def get_pending_memory_task_count() -> int:
    """Return number of currently running background memory consolidation tasks."""
    return len(_BACKGROUND_TASKS)


async def flush_pending_memory_tasks() -> list[dict[str, Any]]:
    """Await all pending background consolidation tasks cleanly (for graceful shutdown & tests)."""
    if not _BACKGROUND_TASKS:
        return []
    pending = list(_BACKGROUND_TASKS)
    results = await asyncio.gather(*pending, return_exceptions=True)
    completed_dicts: list[dict[str, Any]] = []
    for item in results:
        if isinstance(item, dict):
            completed_dicts.append(item)
    return completed_dicts
