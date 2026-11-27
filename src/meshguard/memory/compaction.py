"""Lossless Automotive Engineering Event Compaction Summarizer for MeshGuard NPD.

ADK's default `LlmEventSummarizer._MAX_TOOL_CONTENT_CHARS = 2000` truncates the ~3,471-char
5-material `evaluate_material_and_safety_factor` payload before the summarizer LLM ever sees
trailing candidates (`PA66-GF30`, `ABS-PC`). `EngineeringEventSummarizer` raises the tool payload
budget to `12000` chars, serializes structured tool dicts/lists as compact JSON, and applies a
domain-specific automotive DFM compaction constitution preserving every boundary condition and
material triage metric verbatim.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from google.adk.apps.llm_event_summarizer import LlmEventSummarizer
from google.adk.events.event import Event
from google.adk.models.base_llm import BaseLlm

from meshguard.observability.logging import log_structured_event

ENGINEERING_COMPACTION_PROMPT_TEMPLATE: str = (
    "You are compacting an automotive New Product Development (NPD) CAD pre-flight, "
    "DFM gatekeeping, and thermo-mechanical material triage conversation history. "
    "It may start from a prior compacted summary. Produce a concise, strictly factual "
    "engineering state digest preserving all deterministic tool evidence verbatim.\n\n"
    "CRITICAL PRESERVATION RULES (DO NOT OMIT, ROUND AWAY, OR INVENT VALUES):\n"
    "1. Explicitly state the primary conversation language at the top "
    "(e.g., 'Conversation Language: English').\n"
    "2. Accurately list every exact tool name invoked so far to preserve tool grounding.\n"
    "3. Preserve VERBATIM the active engineering identifiers and geometry state:\n"
    "   - part_id and target_revision\n"
    "   - unit scale (mm vs in/m, unit_scale_anomaly_detected, applied_scale_factor)\n"
    "   - watertightness (is_watertight, before_watertight -> after_watertight)\n"
    "   - repaired STL path, volume_mm3, and flange_thickness_mm when present\n"
    "4. Preserve VERBATIM all thermo-mechanical boundary conditions:\n"
    "   - applied_load_n\n"
    "   - operating_temp_c\n"
    "   - max_mass_budget_g\n"
    "   - minimum_safety_factor\n"
    "5. Preserve VERBATIM EVERY evaluated material candidate from "
    "evaluate_material_and_safety_factor (never drop disqualified or trailing materials "
    "such as PA66-GF30 or ABS-PC). For EACH material, retain:\n"
    "   - material_id\n"
    "   - computed_safety_factor\n"
    "   - computed_mass_g\n"
    "   - overall_qualified\n"
    "   - disqualification reason(s) (exact disqualification_reasons if disqualified)\n"
    "6. Preserve recommended_material_id, qualified_material_ids, ECN release / HITL "
    "approval status (ecn_id if released), and any unresolved engineer requests or tasks.\n\n"
    "{conversation_history}"
)


def _is_auth_event_safe(event: Event) -> bool:
    """Delegate to ADK's auth-event filter with a safe fallback if internal module layout changes."""
    try:
        from google.adk.flows.llm_flows.context._contents import _is_auth_event

        return bool(_is_auth_event(event))
    except Exception:
        return False


def _serialize_tool_payload(payload: Any) -> str:
    """Serialize structured tool arguments/responses as compact JSON to preserve density."""
    if isinstance(payload, (dict, list)):
        try:
            return json.dumps(payload, separators=(",", ":"), default=str)
        except Exception:
            return str(payload)
    return str(payload)


class EngineeringEventSummarizer(LlmEventSummarizer):
    """Domain-grounded ADK `LlmEventSummarizer` preventing truncation of 5-material physics outputs.

    Raises `_MAX_TOOL_CONTENT_CHARS` from ADK's 2,000-char default to `12000` chars so full
    multi-material physics evaluations (`6061-T6`, `DP600`, `ADC12`, `PA66-GF30`, `ABS-PC`) and
    geometry pre-flight payloads pass untruncated into the compaction summarizer prompt.
    """

    _DEFAULT_PROMPT_TEMPLATE: str = ENGINEERING_COMPACTION_PROMPT_TEMPLATE
    _MAX_TOOL_CONTENT_CHARS: int = 12000

    def __init__(
        self,
        llm: BaseLlm,
        prompt_template: str | None = None,
        max_tool_content_chars: int | None = None,
    ) -> None:
        super().__init__(
            llm=llm,
            prompt_template=prompt_template or self._DEFAULT_PROMPT_TEMPLATE,
        )
        if max_tool_content_chars is not None:
            self._MAX_TOOL_CONTENT_CHARS = max(1, int(max_tool_content_chars))

    def _format_events_for_prompt(self, events: list[Event]) -> str:
        """Format conversation events, prior compaction digests, and full tool payloads."""
        formatted_history: list[str] = []
        tool_responses_formatted = 0
        truncated_payloads = 0

        for event in events:
            if _is_auth_event_safe(event):
                continue

            compaction = event.actions.compaction if getattr(event, "actions", None) else None
            is_compaction = compaction is not None
            content = (
                compaction.compacted_content
                if is_compaction and compaction.compacted_content is not None
                else event.content
            )
            if not (content and content.parts):
                continue

            for part in content.parts:
                if part.thought and part.text:
                    if not is_compaction:
                        formatted_history.append(f"{event.author} (thought): {part.text}")
                elif part.text:
                    label = "Prior compacted summary" if is_compaction else str(event.author)
                    formatted_history.append(f"{label}: {part.text}")
                if part.function_call:
                    raw_args = _serialize_tool_payload(part.function_call.args)
                    args = self._truncate(raw_args)
                    if len(raw_args) > self._MAX_TOOL_CONTENT_CHARS:
                        truncated_payloads += 1
                    formatted_history.append(
                        f"{event.author} called tool: {part.function_call.name}({args})"
                    )
                if part.function_response:
                    tool_responses_formatted += 1
                    raw_response = _serialize_tool_payload(part.function_response.response)
                    response = self._truncate(raw_response)
                    if len(raw_response) > self._MAX_TOOL_CONTENT_CHARS:
                        truncated_payloads += 1
                    formatted_history.append(
                        f"Tool response from {part.function_response.name}: {response}"
                    )

        rendered = "\n".join(formatted_history)
        log_structured_event(
            event_type="engineering_events_compaction_formatted",
            message=(
                f"Formatted {len(events)} event(s) ({len(rendered)} chars) for engineering "
                f"compaction with max_tool_content_chars={self._MAX_TOOL_CONTENT_CHARS}."
            ),
            agent_name="memory_subsystem",
            level=logging.DEBUG if truncated_payloads == 0 else logging.WARNING,
            payload={
                "event_count": len(events),
                "formatted_chars": len(rendered),
                "max_tool_content_chars": self._MAX_TOOL_CONTENT_CHARS,
                "tool_responses_formatted": tool_responses_formatted,
                "truncated_payloads": truncated_payloads,
            },
        )
        return rendered


__all__ = [
    "ENGINEERING_COMPACTION_PROMPT_TEMPLATE",
    "EngineeringEventSummarizer",
]
