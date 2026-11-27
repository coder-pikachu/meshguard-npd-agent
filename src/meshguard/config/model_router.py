"""Strategic Multi-Tier Gemini Enterprise Model Routing & ThinkingLevel Planner Factory for MeshGuard NPD.

Strategic Model Routing (aligned with *Introduction to Agents*, p. 20):
- Routes top-level multi-agent planning and delegation (`meshguard_coordinator`) via
  `get_coordinator_model()` / `get_coordinator_planner()` to `gemini-4-hydrogen` at
  `ThinkingLevel.MEDIUM` so orchestration budgets deliberate reasoning across CAD pre-flight,
  repair, physics triage, and HITL ECN gates.
- Routes high-volume sliding-window / token-threshold event compaction (`EngineeringEventSummarizer`)
  via `get_compaction_model()` to `gemini-4-hydrogen` at `ThinkingLevel.LOW` so mechanical
  structured summarization stays fast and low-cost without truncating the 5-material physics matrix.
- Preserves canonical `ModelTier` factories (`FAST_HIGH_THROUGHPUT`, `MULTIMODAL_VISION`,
  `DEEP_REASONING`) for deterministic ECN serialization, 4-view orthographic CAD inspection,
  and coupled thermo-mechanical DFM trade-off synthesis (`gemini-4-neon`, `ThinkingLevel.MEDIUM`).
- Enforces `types.ThinkingConfig(thinking_level=...)` (never legacy `thinking_budget`) via both
  ADK `BuiltInPlanner` and `TieredGemini` so agent turns and `LlmEventSummarizer` compaction calls
  comply strictly with Gemini 4 Gemini Enterprise `global` endpoint invariants.
"""

from __future__ import annotations

import os
from collections.abc import AsyncGenerator
from contextlib import aclosing
from enum import StrEnum
from typing import Any

from google.adk.models import Gemini, LlmRequest, LlmResponse
from google.adk.planners import BuiltInPlanner
from google.genai import types

from meshguard.config.settings import MeshGuardSettings, get_settings
from meshguard.observability.logging import log_structured_event
from meshguard.security.secrets import SecretResolver


class ModelTier(StrEnum):
    """Canonical model capability tiers mapped to MeshGuard NPD sub-agents and summarizers."""

    FAST_HIGH_THROUGHPUT = "fast_high_throughput"
    MULTIMODAL_VISION = "multimodal_vision"
    DEEP_REASONING = "deep_reasoning"


def parse_thinking_level(
    raw_level: str | types.ThinkingLevel | None,
) -> types.ThinkingLevel:
    """Parse string env thinking level case-insensitively into `google.genai.types.ThinkingLevel`."""
    if isinstance(raw_level, types.ThinkingLevel):
        return raw_level
    level_upper = (raw_level or "MEDIUM").strip().upper()
    if not level_upper or level_upper == "THINKING_LEVEL_UNSPECIFIED":
        return types.ThinkingLevel.MEDIUM
    return getattr(types.ThinkingLevel, level_upper, types.ThinkingLevel.MEDIUM)


class TieredGemini(Gemini):
    """ADK `Gemini` subclass injecting `ThinkingConfig(thinking_level=...)` for Gemini 3/4 calls.

    Ensures non-planner callers such as `LlmEventSummarizer` also transmit explicit `ThinkingLevel`
    without ever setting legacy integer `thinking_budget` fields.
    """

    thinking_level: str = "MEDIUM"

    async def generate_content_async(
        self,
        llm_request: LlmRequest,
        stream: bool = False,
    ) -> AsyncGenerator[LlmResponse, None]:
        """Attach `ThinkingConfig(thinking_level=...)` if unset on Gemini 3/4 requests."""
        effective_model = (llm_request.model or self.model or "").strip()
        model_leaf = effective_model.rsplit("/", 1)[-1].lower()
        if (
            (llm_request.config is None or llm_request.config.thinking_config is None)
            and (
                self.model.lower().startswith(("gemini-3", "gemini-4"))
                or model_leaf.startswith(("gemini-3", "gemini-4"))
            )
        ):
            resolved_enum = parse_thinking_level(self.thinking_level)
            llm_request.config = llm_request.config or types.GenerateContentConfig()
            llm_request.config.thinking_config = types.ThinkingConfig(
                thinking_level=resolved_enum,
            )

        async with aclosing(
            super().generate_content_async(llm_request, stream=stream)
        ) as agen:
            async for llm_response in agen:
                yield llm_response


def resolve_model_name(
    tier: ModelTier,
    settings: MeshGuardSettings | None = None,
) -> str:
    """Resolve the concrete Gemini model identifier for a given `ModelTier`."""
    active_settings = settings or get_settings()
    mapping: dict[ModelTier, str] = {
        ModelTier.FAST_HIGH_THROUGHPUT: active_settings.model_fast,
        ModelTier.MULTIMODAL_VISION: active_settings.model_vision,
        ModelTier.DEEP_REASONING: active_settings.model_reasoning,
    }
    return mapping[tier]


def resolve_thinking_level(
    tier: ModelTier,
    settings: MeshGuardSettings | None = None,
) -> types.ThinkingLevel:
    """Resolve the `google.genai.types.ThinkingLevel` enum configured for a given `ModelTier`."""
    active_settings = settings or get_settings()
    mapping: dict[ModelTier, str] = {
        ModelTier.FAST_HIGH_THROUGHPUT: active_settings.thinking_level_fast,
        ModelTier.MULTIMODAL_VISION: active_settings.thinking_level_vision,
        ModelTier.DEEP_REASONING: active_settings.thinking_level_reasoning,
    }
    return parse_thinking_level(mapping[tier])


def _resolve_coordinator_thinking_level() -> types.ThinkingLevel:
    """Resolve `ThinkingLevel` for coordinator orchestration (defaults to `MEDIUM`)."""
    raw = os.environ.get("MESHGUARD_THINKING_LEVEL_COORDINATOR", "").strip()
    return parse_thinking_level(raw or types.ThinkingLevel.MEDIUM)


def _resolve_compaction_thinking_level() -> types.ThinkingLevel:
    """Resolve `ThinkingLevel` for sliding-window event compaction (defaults to `LOW`)."""
    raw = os.environ.get("MESHGUARD_THINKING_LEVEL_COMPACTION", "").strip()
    return parse_thinking_level(raw or types.ThinkingLevel.LOW)


def get_model_for_tier(
    tier: ModelTier,
    settings: MeshGuardSettings | None = None,
) -> TieredGemini:
    """Instantiate a configured `TieredGemini` (`google.adk.models.Gemini`) for the requested tier."""
    active_settings = settings or get_settings()
    SecretResolver(gcp_project=active_settings.google_cloud_project).configure_genai_environment()
    model_name = resolve_model_name(tier=tier, settings=active_settings)
    thinking_enum = resolve_thinking_level(tier=tier, settings=active_settings)
    log_structured_event(
        event_type="model_tier_routed",
        message=(
            f"Provisioned ADK Gemini model '{model_name}' "
            f"(thinking_level={thinking_enum.value}) for tier '{tier.value}'."
        ),
        agent_name="model_router",
        payload={
            "tier": tier.value,
            "model_name": model_name,
            "thinking_level": thinking_enum.value,
            "use_vertexai": active_settings.google_genai_use_vertexai,
            "location": active_settings.google_cloud_location,
        },
    )
    return TieredGemini(model=model_name, thinking_level=thinking_enum.value)


def get_planner_for_tier(
    tier: ModelTier,
    settings: MeshGuardSettings | None = None,
) -> BuiltInPlanner:
    """Instantiate an ADK `BuiltInPlanner` with `ThinkingConfig(thinking_level=...)` for `tier`."""
    thinking_enum = resolve_thinking_level(tier=tier, settings=settings)
    return BuiltInPlanner(
        thinking_config=types.ThinkingConfig(thinking_level=thinking_enum),
    )


def get_fast_model(settings: MeshGuardSettings | None = None) -> TieredGemini:
    """Return high-throughput `gemini-4-hydrogen` (`MEDIUM`) model for governed ECN formatting."""
    return get_model_for_tier(ModelTier.FAST_HIGH_THROUGHPUT, settings=settings)


def get_vision_model(settings: MeshGuardSettings | None = None) -> TieredGemini:
    """Return multimodal `gemini-4-hydrogen` (`LOW`) model for 4-view orthographic CAD inspection."""
    return get_model_for_tier(ModelTier.MULTIMODAL_VISION, settings=settings)


def get_reasoning_model(settings: MeshGuardSettings | None = None) -> TieredGemini:
    """Return deep-reasoning `gemini-4-neon` (`MEDIUM`) model for DFM & thermo-mechanical triage."""
    return get_model_for_tier(ModelTier.DEEP_REASONING, settings=settings)


def get_coordinator_model(settings: MeshGuardSettings | None = None) -> TieredGemini:
    """Return dedicated `gemini-4-hydrogen` (`MEDIUM`) model for multi-agent planning & orchestration."""
    active_settings = settings or get_settings()
    SecretResolver(gcp_project=active_settings.google_cloud_project).configure_genai_environment()
    model_name = active_settings.model_vision
    thinking_enum = _resolve_coordinator_thinking_level()
    log_structured_event(
        event_type="model_tier_routed",
        message=(
            f"Provisioned ADK Gemini model '{model_name}' "
            f"(thinking_level={thinking_enum.value}) for role 'coordinator_orchestration'."
        ),
        agent_name="model_router",
        payload={
            "role": "coordinator_orchestration",
            "tier": ModelTier.MULTIMODAL_VISION.value,
            "model_name": model_name,
            "thinking_level": thinking_enum.value,
            "use_vertexai": active_settings.google_genai_use_vertexai,
            "location": active_settings.google_cloud_location,
        },
    )
    return TieredGemini(model=model_name, thinking_level=thinking_enum.value)


def get_coordinator_planner(settings: MeshGuardSettings | None = None) -> BuiltInPlanner:
    """Return ADK `BuiltInPlanner` (`MEDIUM` default) for `meshguard_coordinator` orchestration."""
    _ = settings
    thinking_enum = _resolve_coordinator_thinking_level()
    return BuiltInPlanner(
        thinking_config=types.ThinkingConfig(thinking_level=thinking_enum),
    )


def get_compaction_model(settings: MeshGuardSettings | None = None) -> TieredGemini:
    """Return fast, low-cost `gemini-4-hydrogen` (`LOW`) model for sliding-window event compaction."""
    active_settings = settings or get_settings()
    SecretResolver(gcp_project=active_settings.google_cloud_project).configure_genai_environment()
    model_name = active_settings.model_fast
    thinking_enum = _resolve_compaction_thinking_level()
    log_structured_event(
        event_type="model_tier_routed",
        message=(
            f"Provisioned ADK Gemini model '{model_name}' "
            f"(thinking_level={thinking_enum.value}) for role 'events_compaction_summarizer'."
        ),
        agent_name="model_router",
        payload={
            "role": "events_compaction_summarizer",
            "tier": ModelTier.FAST_HIGH_THROUGHPUT.value,
            "model_name": model_name,
            "thinking_level": thinking_enum.value,
            "use_vertexai": active_settings.google_genai_use_vertexai,
            "location": active_settings.google_cloud_location,
        },
    )
    return TieredGemini(model=model_name, thinking_level=thinking_enum.value)


def get_fast_planner(settings: MeshGuardSettings | None = None) -> BuiltInPlanner:
    """Return ADK `BuiltInPlanner` (`MEDIUM` default) for `FAST_HIGH_THROUGHPUT` agents."""
    return get_planner_for_tier(ModelTier.FAST_HIGH_THROUGHPUT, settings=settings)


def get_vision_planner(settings: MeshGuardSettings | None = None) -> BuiltInPlanner:
    """Return ADK `BuiltInPlanner` (`LOW` default) for `MULTIMODAL_VISION` agents."""
    return get_planner_for_tier(ModelTier.MULTIMODAL_VISION, settings=settings)


def get_reasoning_planner(settings: MeshGuardSettings | None = None) -> BuiltInPlanner:
    """Return ADK `BuiltInPlanner` (`MEDIUM` default) for `DEEP_REASONING` agents."""
    return get_planner_for_tier(ModelTier.DEEP_REASONING, settings=settings)


def describe_routing_table(settings: MeshGuardSettings | None = None) -> dict[str, Any]:
    """Return an auditable routing matrix documenting model assignments, ThinkingLevel, and rationale."""
    active_settings = settings or get_settings()
    coordinator_thinking = _resolve_coordinator_thinking_level().value
    compaction_thinking = _resolve_compaction_thinking_level().value
    return {
        "tiers": {
            ModelTier.FAST_HIGH_THROUGHPUT.value: {
                "model": active_settings.model_fast,
                "thinking_level": resolve_thinking_level(
                    ModelTier.FAST_HIGH_THROUGHPUT,
                    settings=active_settings,
                ).value,
                "assigned_components": [
                    "governed_revision_publisher",
                ],
                "rationale": (
                    "High-throughput Gemini 4 Hydrogen tier for deterministic HITL Engineering "
                    "Change Notice (ECN) serialization and parameter verification; background "
                    "event compaction uses dedicated `get_compaction_model()` at LOW thinking."
                ),
            },
            ModelTier.MULTIMODAL_VISION.value: {
                "model": active_settings.model_vision,
                "thinking_level": resolve_thinking_level(
                    ModelTier.MULTIMODAL_VISION,
                    settings=active_settings,
                ).value,
                "assigned_components": [
                    "geometry_vision_inspector",
                ],
                "rationale": (
                    "Multimodal vision-capable Gemini 4 Hydrogen tier at LOW thinking latency for "
                    "4-view orthographic PNG CAD anomaly verification; top-level coordinator "
                    "orchestration uses dedicated `get_coordinator_model()` at MEDIUM thinking."
                ),
            },
            ModelTier.DEEP_REASONING.value: {
                "model": active_settings.model_reasoning,
                "thinking_level": resolve_thinking_level(
                    ModelTier.DEEP_REASONING,
                    settings=active_settings,
                ).value,
                "assigned_components": [
                    "materials_physics_strategist",
                ],
                "rationale": (
                    "High-reasoning Gemini 4 Neon tier for multi-objective automotive DFM trade-offs "
                    "balancing cantilever bending stress, thermal derating, mass limits, and wall thickness."
                ),
            },
        },
        "specialized_roles": {
            "coordinator_orchestration": {
                "model": active_settings.model_vision,
                "thinking_level": coordinator_thinking,
                "factory": "get_coordinator_model / get_coordinator_planner",
                "assigned_components": [
                    "meshguard_coordinator",
                ],
                "rationale": (
                    "Multi-agent planning and delegation requires deliberate MEDIUM thinking to "
                    "sequence CAD pre-flight, 25.4x scale/watertight repair, 5-material physics "
                    "triage, and HITL ECN gating without misrouting (Introduction to Agents, p. 20)."
                ),
            },
            "events_compaction_summarizer": {
                "model": active_settings.model_fast,
                "thinking_level": compaction_thinking,
                "factory": "get_compaction_model",
                "assigned_components": [
                    "engineering_event_summarizer",
                ],
                "rationale": (
                    "High-volume sliding-window and token-threshold event compaction performs "
                    "structured extraction rather than open-ended planning; LOW thinking minimizes "
                    "compaction latency and cost while preserving verbatim physics metrics "
                    "(Introduction to Agents, p. 20)."
                ),
            },
        },
    }

