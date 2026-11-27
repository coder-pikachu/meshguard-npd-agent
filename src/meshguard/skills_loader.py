"""Native ADK `SkillToolset` Loader & Deterministic L1 Progressive-Disclosure Router.

Progressive Disclosure Architecture (`google.adk.skills` + `google.adk.tools.skill_toolset`):
- **L1 (Discovery):** Co-loaded skill `name` + verb-led `description` catalog (`< 500` tokens across
  all 5 skills), lazily exposed via ADK `ListSkillsTool` (`SkillDiscoveryMode.LAZY`).
- **L2 (Instructions):** Full `SKILL.md` procedural body loaded on demand via `LoadSkillTool`.
- **L3 (References):** Deep engineering playbooks, alloy/polymer tables, and HITL checklists in
  `skills/<name>/references/*.md` loaded on demand via `LoadSkillResourceTool`.
"""

from __future__ import annotations

import logging
import math
import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from google.adk.skills import Skill, load_skills_from_dir
from google.adk.tools.skill_toolset import SkillDiscoveryMode, SkillToolset

from meshguard.config.settings import get_settings
from meshguard.observability.logging import log_structured_event

CANONICAL_SKILL_NAMES: tuple[str, ...] = (
    "inspecting-stl-topology",
    "healing-non-manifold-meshes",
    "qualifying-automotive-polymers",
    "qualifying-automotive-metals",
    "publishing-governed-ecn",
)

_DO_NOT_USE_PATTERN = re.compile(r"\bdo\s+not\s+use\s+for\b", re.IGNORECASE)
_TOKEN_PATTERN = re.compile(r"[a-z0-9]+(?:[._-][a-z0-9]+)*")
_NON_CAD_OUT_OF_SCOPE_PHRASES: tuple[str, ...] = (
    "marketing blog",
    "blog post",
    "ev sales",
    "laptop password",
    "reset my password",
    "reset password",
    "corporate password",
    "weather in",
    "book a flight",
    "hotel room",
    "stock price",
    "quarterly revenue",
    "investor deck",
    "hr onboarding",
    "benefits policy",
    "tell me a joke",
    "sourdough",
    "recipe for",
    "sales email",
    "press release",
    "css flexbox",
    "translate this",
)

# Stopwords excluded from generic frontmatter lexical matching so ordinary non-CAD words
# (e.g., "ev", "use", "for", "notes", "sales") never cause false-positive skill activation.
_GENERIC_STOPWORDS: frozenset[str] = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "chat",
        "checks",
        "do",
        "ev",
        "for",
        "from",
        "in",
        "into",
        "is",
        "it",
        "mm",
        "non",
        "not",
        "notes",
        "of",
        "on",
        "only",
        "or",
        "packages",
        "raw",
        "requests",
        "the",
        "to",
        "use",
        "via",
        "with",
        "automotive",
        "structural",
        "open",
        "face",
        "wall",
        "mass",
        "thin",
    }
)

# High-precision L1 routing profiles aligned 1-to-1 with each skill's SKILL.md frontmatter
# triggers and "Do NOT use for..." anti-triggers.
_SKILL_ROUTING_PROFILES: dict[str, dict[str, Any]] = {
    "inspecting-stl-topology": {
        "strong_phrases": (
            ("inspect_stl_geometry", 7.0),
            ("pre-flight", 4.5),
            ("preflight", 4.5),
            ("pre flight", 4.5),
            ("geometry inspection", 4.5),
            ("topology inspection", 4.5),
            ("inspect stl", 4.0),
            ("audit stl", 4.0),
            ("4-view", 4.0),
            ("four-view", 4.0),
            ("orthographic", 3.8),
            ("unit scale", 3.5),
            ("unit-scale", 3.5),
            ("scale anomaly", 3.8),
            ("scale anomalies", 3.8),
            ("inch anomaly", 3.8),
            ("meter anomaly", 3.8),
            ("watertightness", 3.2),
            ("bounding box", 3.0),
            ("diagnose", 2.0),
            ("load_artifacts", 2.5),
            ("do not repair", 3.5),
            ("hold off on repair", 3.5),
            ("without modifying", 3.5),
            ("pre-flight-only", 4.0),
        ),
        "tokens": (
            ("inspect", 2.0),
            ("inspection", 2.0),
            ("metrology", 2.5),
            ("stl", 1.2),
            ("watertight", 1.8),
            ("normals", 1.4),
            ("topology", 1.6),
            ("25.4x", 1.2),
            ("1000x", 1.2),
            ("defects", 1.2),
        ),
        "anti_phrases": (
            ("repair_and_scale_stl", 6.5),
            ("reinforce_stl_flange", 6.5),
            ("evaluate_material_and_safety_factor", 6.5),
            ("prepare_hitl_ecn_brief", 7.0),
            ("export_approved_ecn_revision", 7.0),
            ("heal", 4.5),
            ("repair", 4.0),
            ("cap open", 4.5),
            ("close open", 4.5),
            ("close holes", 4.5),
            ("fill holes", 4.5),
            ("unify", 4.0),
            ("fix inverted", 4.5),
            ("fix normals", 4.5),
            ("normalize coordinates", 4.5),
            ("scale by 25.4", 4.5),
            ("scale by 1000", 4.5),
            ("flange reinforcement", 4.5),
            ("thicken", 4.0),
            ("pa66-gf30", 4.0),
            ("abs-pc", 4.0),
            ("6061-t6", 4.0),
            ("adc12", 4.0),
            ("dp600", 4.0),
            ("bending stress", 4.5),
            ("safety factor", 4.0),
            ("ecn", 6.0),
            ("engineering change notice", 6.0),
            ("rev_b", 5.0),
        ),
    },
    "healing-non-manifold-meshes": {
        "strong_phrases": (
            ("repair_and_scale_stl", 7.5),
            ("reinforce_stl_flange", 7.5),
            ("heal non-manifold", 5.0),
            ("healing non-manifold", 5.0),
            ("repair mesh", 4.5),
            ("repair stl", 4.5),
            ("repair open", 4.5),
            ("cap open boundary", 5.0),
            ("close open boundary", 5.0),
            ("close boundary holes", 5.0),
            ("fill missing face", 4.5),
            ("fill holes", 4.0),
            ("unify inverted", 5.0),
            ("unify normals", 4.5),
            ("fix inverted", 4.5),
            ("fix normals", 4.5),
            ("face windings", 4.0),
            ("inverted face", 3.5),
            ("inverted normals", 3.5),
            ("normalize coordinates", 4.5),
            ("normalize to mm", 4.5),
            ("normalize to 1:1", 4.5),
            ("isotropic", 3.5),
            ("scale by 25.4", 4.5),
            ("scale by 1000", 4.5),
            ("25.4x", 2.2),
            ("1000x", 2.2),
            ("flange reinforcement", 4.5),
            ("reinforce flange", 4.5),
            ("reinforce the", 3.5),
            ("thicken the", 3.8),
            ("thicken mounting", 4.2),
            ("thicken flange", 4.2),
            ("wall reinforcement", 4.0),
        ),
        "tokens": (
            ("heal", 3.0),
            ("healing", 3.0),
            ("repair", 2.8),
            ("non-manifold", 2.5),
            ("capping", 2.5),
            ("winding", 2.0),
            ("windings", 2.0),
            ("stl", 1.0),
            ("mesh", 1.2),
        ),
        "anti_phrases": (
            ("pre-flight-only", 6.5),
            ("pre-flight only", 6.5),
            ("do not repair", 6.5),
            ("hold off on repair", 6.5),
            ("without modifying", 6.5),
            ("prepare_hitl_ecn_brief", 7.0),
            ("export_approved_ecn_revision", 7.0),
            ("ecn", 6.0),
            ("engineering change notice", 6.0),
            ("rev_b", 5.0),
            ("evaluate_material_and_safety_factor", 5.0),
            ("thermal ceiling", 4.0),
            ("mass budget", 3.5),
        ),
    },
    "qualifying-automotive-polymers": {
        "strong_phrases": (
            ("pa66-gf30", 6.5),
            ("pa66", 5.5),
            ("abs-pc", 6.5),
            ("polyamide", 5.0),
            ("glass-fiber reinforced", 5.0),
            ("glass-filled", 4.5),
            ("injection molding", 5.0),
            ("injection-molding", 5.0),
            ("polymer qualification", 5.0),
            ("automotive polymer", 5.0),
            ("interior polymer", 5.0),
            ("polymer dfm", 4.5),
            ("polymer wall", 4.5),
            ("polymer flange", 4.5),
            ("mold the", 4.0),
            ("can we mold", 4.5),
            ("sink marks", 4.0),
            ("thermal derating", 3.2),
            ("thermal ceiling", 3.5),
            ("wall thickness", 2.5),
            ("2.0-6.5", 3.5),
            ("2.5-6.5", 3.5),
        ),
        "tokens": (
            ("polymer", 3.5),
            ("polymers", 3.5),
            ("thermoplastic", 3.5),
            ("molding", 3.0),
            ("nylon", 3.0),
            ("qualify", 1.2),
            ("evaluate", 1.0),
        ),
        "anti_phrases": (
            ("6061-t6", 5.5),
            ("adc12", 5.5),
            ("dp600", 5.5),
            ("wrought aluminum", 5.5),
            ("die-cast", 5.0),
            ("hpdc", 5.5),
            ("dual-phase steel", 5.5),
            ("sheet stamping", 5.0),
            ("stamping", 4.0),
            ("metal alloy", 4.5),
            ("repair_and_scale_stl", 6.0),
            ("reinforce_stl_flange", 5.0),
            ("prepare_hitl_ecn_brief", 7.0),
            ("export_approved_ecn_revision", 7.0),
            ("ecn", 6.0),
            ("engineering change notice", 6.0),
            ("rev_b", 5.0),
        ),
    },
    "qualifying-automotive-metals": {
        "strong_phrases": (
            ("6061-t6", 6.5),
            ("adc12", 6.5),
            ("dp600", 6.5),
            ("wrought aluminum", 5.5),
            ("extruded aluminum", 5.5),
            ("die-cast aluminum", 5.5),
            ("die cast aluminum", 5.5),
            ("high-pressure die casting", 5.5),
            ("high-pressure die-cast", 5.5),
            ("hpdc", 5.5),
            ("dual-phase steel", 5.5),
            ("dual phase steel", 5.5),
            ("structural steel", 5.0),
            ("sheet stamping", 4.8),
            ("progressive stamping", 4.8),
            ("metal alloy", 4.8),
            ("metal qualification", 4.8),
            ("alloy qualification", 4.8),
            ("cantilever bending", 4.5),
            ("bending stress", 4.0),
            ("ev lightweighting", 4.5),
            ("lightweighting mass", 4.5),
            ("mass budget", 3.5),
            ("cyclic mounting load", 3.5),
            ("cyclic load", 3.0),
            ("evaluate_material_and_safety_factor", 3.5),
            ("safety factor", 2.5),
        ),
        "tokens": (
            ("aluminum", 3.2),
            ("aluminium", 3.2),
            ("steel", 3.2),
            ("alloy", 3.0),
            ("alloys", 3.0),
            ("stamping", 3.0),
            ("cast", 1.8),
            ("wrought", 2.8),
            ("lightweighting", 2.8),
            ("cantilever", 2.8),
            ("qualify", 1.2),
            ("evaluate", 1.0),
        ),
        "anti_phrases": (
            ("pa66-gf30", 5.5),
            ("pa66", 4.5),
            ("abs-pc", 5.5),
            ("injection molding", 5.5),
            ("injection-molding", 5.5),
            ("polymer", 4.5),
            ("polymers", 4.5),
            ("polyamide", 5.0),
            ("repair_and_scale_stl", 6.0),
            ("reinforce_stl_flange", 5.5),
            ("prepare_hitl_ecn_brief", 7.0),
            ("export_approved_ecn_revision", 7.0),
            ("ecn", 6.0),
            ("engineering change notice", 6.0),
            ("rev_b", 5.0),
        ),
    },
    "publishing-governed-ecn": {
        "strong_phrases": (
            ("prepare_hitl_ecn_brief", 8.0),
            ("export_approved_ecn_revision", 8.0),
            ("engineering change notice", 6.5),
            ("ecn release", 6.0),
            ("release rev_b", 6.0),
            ("publish rev_b", 6.0),
            ("export rev_b", 6.0),
            ("rev_b ecn", 6.5),
            ("hitl sign-off", 5.5),
            ("hitl approval", 5.5),
            ("hitl confirmation", 5.5),
            ("human-in-the-loop", 4.5),
            ("sign-off brief", 5.5),
            ("sign-off packet", 5.5),
            ("sign-off note", 4.5),
            ("signoff note", 4.5),
            ("sha-256", 5.0),
            ("sha256", 5.0),
            ("pii-scrubbed", 4.5),
            ("scrubbing pii", 4.5),
            ("scrub pii", 4.5),
            ("release package", 4.5),
            ("governed ecn", 6.0),
        ),
        "tokens": (
            ("ecn", 5.0),
            ("rev_b", 4.5),
            ("rev_c", 4.0),
            ("hitl", 3.5),
            ("publish", 1.8),
            ("publishing", 1.8),
            ("release", 1.5),
            ("signed", 1.5),
        ),
        "anti_phrases": (
            ("inspect_stl_geometry", 5.5),
            ("repair_and_scale_stl", 5.5),
            ("reinforce_stl_flange", 5.5),
            ("pre-flight-only", 6.0),
            ("pre-flight only", 6.0),
            ("raw pre-flight", 6.0),
            ("speculative", 4.5),
        ),
    },
}

_MIN_ACTIVATION_SCORE: float = 3.0


def get_skills_root() -> Path:
    """Resolve the repository's canonical `skills/` directory via `settings.repo_root`."""
    candidate = (get_settings().repo_root / "skills").resolve()
    if candidate.is_dir():
        return candidate
    fallback = (Path(__file__).resolve().parents[2] / "skills").resolve()
    if fallback.is_dir():
        return fallback
    return candidate


def _estimate_l1_tokens(name: str, description: str) -> int:
    """Deterministic L1 token estimate (`ceil(chars / 4)`) for co-loaded skill summaries."""
    return max(1, math.ceil(len(f"{name}: {description}") / 4))


def load_all_meshguard_skills(skill_names: Sequence[str] | None = None) -> list[Skill]:
    """Load canonical ADK `Skill` objects from `skills/` via `load_skills_from_dir`.

    Args:
        skill_names: Optional subset of skill names to return (preserving requested order).
            When omitted, returns all loaded skills with canonical MeshGuard workflow ordering.

    Returns:
        List of validated `google.adk.skills.Skill` instances.

    Raises:
        FileNotFoundError: If the `skills/` directory does not exist.
        ValueError: If any requested skill name is not present under `skills/` or fails validation.
    """
    skills_root = get_skills_root()
    loaded = load_skills_from_dir(skills_root)
    by_name = {skill.name: skill for skill in loaded}

    if skill_names is not None:
        selected: list[Skill] = []
        seen: set[str] = set()
        for raw_name in skill_names:
            name = raw_name.strip()
            if name not in by_name:
                available = ", ".join(sorted(by_name))
                raise ValueError(
                    f"Unknown MeshGuard skill '{name}'. Available skills: [{available}]."
                )
            if name not in seen:
                selected.append(by_name[name])
                seen.add(name)
        result = selected
    else:
        canonical_index = {name: idx for idx, name in enumerate(CANONICAL_SKILL_NAMES)}
        result = sorted(
            loaded,
            key=lambda s: (canonical_index.get(s.name, len(CANONICAL_SKILL_NAMES)), s.name),
        )

    log_structured_event(
        event_type="skills_loaded",
        message=f"Loaded {len(result)} MeshGuard ADK skill(s) from skills directory.",
        agent_name="meshguard_skills_loader",
        level=logging.DEBUG,
        payload={
            "skill_count": len(result),
            "skill_names": [skill.name for skill in result],
        },
    )
    return result


def build_meshguard_skill_toolset(skill_names: Sequence[str] | None = None) -> SkillToolset:
    """Construct a native ADK `SkillToolset` in `LAZY` 3-level progressive-disclosure mode.

    Exposes `list_skills` (L1), `load_skill` (L2), and `load_skill_resource` (L3) for the
    scoped subset of MeshGuard NPD skills (or all 5 canonical skills when `skill_names=None`).
    """
    skills = load_all_meshguard_skills(skill_names=skill_names)
    toolset = SkillToolset(
        skills=skills,
        discovery_mode=SkillDiscoveryMode.LAZY,
        tool_filter=["list_skills", "load_skill", "load_skill_resource"],
    )
    log_structured_event(
        event_type="skill_toolset_built",
        message=(
            f"Built ADK SkillToolset (discovery_mode=LAZY) with {len(skills)} skill(s)."
        ),
        agent_name="meshguard_skills_loader",
        level=logging.DEBUG,
        payload={
            "discovery_mode": SkillDiscoveryMode.LAZY.value,
            "skill_names": [skill.name for skill in skills],
        },
    )
    return toolset


def list_skills_catalog() -> list[dict[str, Any]]:
    """Return L1 skill catalog metadata and token-budget estimates for audits and routing."""
    skills = load_all_meshguard_skills()
    catalog: list[dict[str, Any]] = []
    for skill in skills:
        meta = skill.frontmatter.metadata or {}
        allowed_raw = skill.frontmatter.allowed_tools or ""
        allowed_tools = [tok for tok in allowed_raw.split() if tok]
        references = sorted(
            f"references/{ref_name}" for ref_name in skill.resources.list_references()
        )
        catalog.append(
            {
                "name": skill.name,
                "description": skill.description,
                "tier": str(meta.get("tier", "read-only")),
                "owner": str(meta.get("owner", "meshguard-team")),
                "version": str(meta.get("version", "1.0.0")),
                "allowed_tools": allowed_tools,
                "path": f"skills/{skill.name}/SKILL.md",
                "l1_token_estimate": _estimate_l1_tokens(skill.name, skill.description),
                "references": references,
            }
        )
    return catalog


def _split_frontmatter_triggers(description: str) -> tuple[str, str]:
    """Split a skill's L1 description into `(positive_clause, anti_trigger_clause)`."""
    parts = _DO_NOT_USE_PATTERN.split(description, maxsplit=1)
    if len(parts) == 2:
        return parts[0].strip(), parts[1].strip()
    return description.strip(), ""


def _phrase_present(normalized_prompt: str, phrase: str) -> bool:
    """Match a trigger or anti-trigger phrase with word-aware boundaries."""
    escaped = re.escape(phrase.lower())
    pattern = rf"(?<![a-z0-9_]){escaped}(?![a-z0-9_])"
    return re.search(pattern, normalized_prompt) is not None


def _score_skill_against_prompt(
    skill: Skill,
    normalized_prompt: str,
    prompt_tokens: set[str],
) -> float:
    """Compute a deterministic L1 trigger minus anti-trigger score for one skill."""
    score = 0.0
    positive_clause, anti_clause = _split_frontmatter_triggers(skill.description)

    # 1. Generic L1 frontmatter lexical overlap (kept modest so curated domain phrases dominate)
    frontmatter_pos_tokens = {
        tok
        for tok in _TOKEN_PATTERN.findall(positive_clause.lower())
        if len(tok) >= 4 and tok not in _GENERIC_STOPWORDS
    }
    overlap = prompt_tokens & frontmatter_pos_tokens
    score += min(len(overlap) * 0.65, 2.6)

    # 2. Frontmatter anti-trigger clause phrases ("Do NOT use for X, Y, or Z.")
    if anti_clause:
        anti_segments = [
            seg.strip(" .")
            for seg in re.split(r",|\bor\b", anti_clause.lower())
            if seg.strip(" .")
        ]
        for segment in anti_segments:
            if len(segment) >= 5 and _phrase_present(normalized_prompt, segment):
                score -= 3.5

    # 3. Skill-specific weighted phrases, technical tokens, and anti-triggers
    profile = _SKILL_ROUTING_PROFILES.get(skill.name, {})
    for phrase, weight in profile.get("strong_phrases", ()):
        if _phrase_present(normalized_prompt, phrase):
            score += float(weight)

    for token, weight in profile.get("tokens", ()):
        if token in prompt_tokens:
            score += float(weight)

    for anti_phrase, penalty in profile.get("anti_phrases", ()):
        if _phrase_present(normalized_prompt, anti_phrase):
            score -= float(penalty)

    return round(score, 4)


def route_prompt_to_skill(prompt: str) -> str | None:
    """Deterministically route a user prompt to the best-matching MeshGuard L1 skill, or `None`.

    Evaluates each skill's L1 `SKILL.md` frontmatter trigger and `"Do NOT use for..."`
    anti-trigger clauses. Out-of-scope, non-CAD, or anti-triggered prompts (e.g.,
    `"Write a marketing blog post about EV sales"` or `"Reset my corporate laptop password"`)
    fail to cross the activation threshold and cleanly return `None`.
    """
    if not isinstance(prompt, str) or not prompt.strip():
        return None

    normalized = re.sub(r"\s+", " ", prompt.strip().lower())
    prompt_tokens = set(_TOKEN_PATTERN.findall(normalized))
    if not prompt_tokens:
        return None

    # Fast-reject obvious non-CAD / out-of-scope business/IT prompts unless explicit CAD/NPD tools appear.
    explicit_cad_anchors = (
        ".stl",
        "inspect_stl_geometry",
        "repair_and_scale_stl",
        "reinforce_stl_flange",
        "evaluate_material_and_safety_factor",
        "prepare_hitl_ecn_brief",
        "export_approved_ecn_revision",
        "pa66-gf30",
        "abs-pc",
        "6061-t6",
        "adc12",
        "dp600",
        "watertight",
        "non-manifold",
    )
    has_explicit_anchor = any(anchor in normalized for anchor in explicit_cad_anchors)
    if not has_explicit_anchor and any(
        phrase in normalized for phrase in _NON_CAD_OUT_OF_SCOPE_PHRASES
    ):
        return None

    skills = load_all_meshguard_skills()
    scored: list[tuple[float, str]] = [
        (_score_skill_against_prompt(skill, normalized, prompt_tokens), skill.name)
        for skill in skills
    ]
    scored.sort(key=lambda item: item[0], reverse=True)

    best_score, best_skill = scored[0]
    routed: str | None = best_skill if best_score >= _MIN_ACTIVATION_SCORE else None

    log_structured_event(
        event_type="skill_l1_route_evaluated",
        message=f"L1 skill router selected {routed!r} (top_score={best_score:.2f}).",
        agent_name="meshguard_skills_loader",
        level=logging.DEBUG,
        payload={
            "selected_skill": routed,
            "top_score": best_score,
            "scores": {name: val for val, name in scored},
        },
    )
    return routed


__all__ = [
    "CANONICAL_SKILL_NAMES",
    "build_meshguard_skill_toolset",
    "get_skills_root",
    "list_skills_catalog",
    "load_all_meshguard_skills",
    "route_prompt_to_skill",
]
