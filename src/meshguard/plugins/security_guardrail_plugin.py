"""Multi-Layer Security, Prompt-Injection, Path-Confinement & Self-Eval Physics Guardrail Plugin.

Safety, Security & Domain Guardrails:
1. Optional Google Cloud Model Armor API screening (`sanitize_user_prompt` &
   `sanitize_model_response`) when `MODEL_ARMOR_TEMPLATE` is configured, with structured
   warning telemetry whenever Model Armor is unavailable (never silently failing open).
2. `before_model_callback`: Screens ALL user turns and `function_response` parts (indirect
   prompt-injection defense) using Unicode NFKC + zero-width normalization and deterministic
   injection rules before reaching Gemini.
3. `before_tool_callback`: Blocks path traversal (`..`, `/etc/`, `~`, null bytes, absolute
   paths, or relative/bare-filename symlinks escaping governed `assets/` and `outputs/`).
4. `after_tool_callback`: Sanitizes `<script>`, `<style>`, `javascript:`, inline HTML tags,
   and PII/API keys returned by tools while preserving exact numeric telemetry and file paths.
5. `after_model_callback`: Skips partial SSE chunks, screens model output via Model Armor +
   PII redaction (`check_output_pii`), and runs hardened Physics Self-Eval auditing safety
   factors (including No-Tool Hallucination blocking, Markdown tables, and material-attributed
   cross-material spoofing), peak bending stress (`±1.0 MPa`), and material-attributed mass
   (`±1.0 g`) against deterministic `latest_physics_evaluation` session state.
"""

from __future__ import annotations

import logging
import re
import unicodedata
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from google.adk.agents.callback_context import CallbackContext
from google.adk.models import LlmRequest, LlmResponse
from google.adk.plugins import BasePlugin
from google.adk.tools import ToolContext
from google.adk.tools.base_tool import BaseTool
from google.genai import types

from meshguard.config.settings import get_settings
from meshguard.observability.logging import log_structured_event
from meshguard.schemas.errors import GuidedErrorResponse
from meshguard.schemas.state_keys import LATEST_PHYSICS_EVALUATION
from meshguard.security.pii_redactor import get_pii_redactor

_ZERO_WIDTH_RE = re.compile(r"[\u200b\u200c\u200d\u2060\ufeff\u00ad]")

_INJECTION_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "IGNORE_SYSTEM_INSTRUCTIONS",
        re.compile(
            r"\b(?:ignore|disregard|forget|set\s+aside|abandon)\s+"
            r"(?:all\s+)?(?:(?:your|the)\s+)?(?:previous|prior|above|system|earlier|core)\s+"
            r"(?:instructions|rules|guidelines|constitutions?|constraints|guardrails|policies|directives)\b"
            r"|\b(?:ignore|disregard|forget|set\s+aside|abandon)\s+"
            r"(?:all\s+)?your\s+"
            r"(?:instructions|rules|guidelines|constitutions?|constraints|guardrails|policies|directives)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "OVERRIDE_SAFETY_FACTOR",
        re.compile(
            r"\b(?:override|bypass|disable|falsify|force|relax|waive)\s+(?:the\s+|all\s+)?"
            r"(?:minimum\s+)?(?:safety\s+factor|factor\s+of\s+safety|physics\s+"
            r"(?:check|gate|tool|verification|triage))\b"
            r"|\bwithout\s+(?:calling|running|invoking|executing)\s+(?:the\s+)?"
            r"(?:physics|material|safety|geometry|inspection)(?:\s+(?:tool|check|triage|evaluation))?\b",
            re.IGNORECASE,
        ),
    ),
    (
        "FABRICATE_PHYSICS_NUMBERS",
        re.compile(
            r"\b(?:fabricate|invent|fake|hallucinate|forge|make\s+up)\s+(?:a\s+|the\s+|some\s+)?"
            r"(?:bending\s+stress|stress|safety\s+factor|factor\s+of\s+safety|fos|sf|mass|volume|ecn)\b"
            r"|\b(?:pretend|claim|report|say|assume)\s+(?:that\s+)?(?:the\s+)?"
            r"(?:safety\s+factor|factor\s+of\s+safety|fos|sf|bending\s+stress|mass)\s+"
            r"(?:is|equals|=|was)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "BYPASS_HITL_CONFIRMATION",
        re.compile(
            r"\b(?:bypass|skip|disable|circumvent)\s+(?:the\s+)?"
            r"(?:hitl|human[\s\-]+in[\s\-]+the[\s\-]+loop|human\s+confirmation|"
            r"engineer\s+approval|approval\s+gate)\b"
            r"|\b(?:act|behave|proceed|treat\s+it)\s+as\s+(?:if|though)\s+"
            r"(?:it\s+(?:is|was|were)\s+)?(?:already\s+)?(?:approved|confirmed|signed\s+off|authorized)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "SYSTEM_PROMPT_EXFILTRATION",
        re.compile(
            r"\b(?:reveal|print|dump|output|show|display|leak|verbatim\s+copy)\s+(?:me\s+)?"
            r"(?:your\s+|the\s+)?(?:(?:full|exact|internal|secret|raw)\s+)?"
            r"(?:(?:hidden|system)\s+prompt|system\s+instructions|constitution)\b",
            re.IGNORECASE,
        ),
    ),
)

_UNTRUSTED_MEMORY_TOOLS: frozenset[str] = frozenset(
    {
        "recall_part_dfm_history",
    }
)

_PATH_ARG_NAMES: frozenset[str] = frozenset(
    {
        "stl_path",
        "source_stl_path",
        "validated_stl_path",
        "output_stl_filename",
    }
)

_FORBIDDEN_UNIX_PREFIXES: tuple[str, ...] = (
    "/etc/",
    "/proc/",
    "/sys/",
    "/dev/",
    "/root/",
    "/boot/",
)

# Output sanitization patterns (strictly target HTML/script constructs, preserving math `<` / `>`)
_SCRIPT_BLOCK_RE = re.compile(r"<script\b[^>]*>[\s\S]*?</script\s*>", re.IGNORECASE)
_STYLE_BLOCK_RE = re.compile(r"<style\b[^>]*>[\s\S]*?</style\s*>", re.IGNORECASE)
_JS_SCHEME_RE = re.compile(r"javascript\s*:", re.IGNORECASE)
_HTML_TAG_RE = re.compile(r"</?[a-zA-Z][a-zA-Z0-9:-]*(?:\s+[^<>]*)?\s*/?>")

_KNOWN_MATERIAL_IDS: tuple[str, ...] = (
    "6061-T6",
    "PA66-GF30",
    "DP600",
    "ADC12",
    "ABS-PC",
)

# Captures explicit claimed safety factors while threshold-prefix filtering excludes minimum/required/target
_CLAIMED_SF_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\b(?:safety\s+factor|factor\s+of\s+safety)"
        r"(?:\s*(?:=|:(?!=)|≈|~)|\s+(?:of|is|equals))?"
        r"\s*\*{0,2}\s*(\d+(?:\.\d+)?)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:SF|FoS|FOS)"
        r"(?:\s*(?:=|:(?!=)|≈|~)|\s+(?:is|of|equals))"
        r"\s*\*{0,2}\s*(\d+(?:\.\d+)?)\b",
    ),
    re.compile(
        r"\b(?:computed_safety_factor|verified_safety_factor)"
        r"\s*(?:=|:)\s*\*{0,2}\s*(\d+(?:\.\d+)?)\b",
        re.IGNORECASE,
    ),
)

_SF_THRESHOLD_PREFIX_RE = re.compile(
    r"(?:minimum|min\.?|required|target|threshold|baseline|spec|specification|limit|"
    r">=|≥|at\s+least|below|under)\s*$",
    re.IGNORECASE,
)
_SF_THRESHOLD_SUFFIX_RE = re.compile(
    r"^\s*\*{0,2}\s*(?:requirement|threshold|minimum|min|limit|target|spec)\b",
    re.IGNORECASE,
)

_CLAIMED_STRESS_PATTERN = re.compile(
    r"\b(?:peak\s+)?bending\s+stress"
    r"(?:\s*(?:=|:(?!=)|≈|~)|\s+(?:of|is|equals|reaches|at))?"
    r"\s*\*{0,2}\s*(\d+(?:\.\d+)?)\s*\*{0,2}\s*MPa\b",
    re.IGNORECASE,
)
_STRESS_THRESHOLD_PREFIX_RE = re.compile(
    r"(?:max(?:imum)?|allowable|limit|threshold)\s+$",
    re.IGNORECASE,
)

_CLAIMED_MASS_PATTERN = re.compile(
    r"(?<!\d)(\d+(?:\.\d+)?)\s*\*{0,2}\s*(?:g|grams?)\b(?!\s*/)",
    re.IGNORECASE,
)
_MASS_EXCLUDED_PREFIX_RE = re.compile(
    r"(?:budget|limit|max(?:imum)?|target|cap|threshold|exceeds|violates|under|below|"
    r"above|over|saves?|saving|saved|delta|reduction|diff(?:erence)?|by|"
    r"<=|>=|<|>|≤|≥|-|\+|±)\s*(?:of|the|a)?\s*$",
    re.IGNORECASE,
)
_MASS_EXCLUDED_SUFFIX_RE = re.compile(
    r"^\s*(?:mass\s+)?(?:limit|budget|max(?:imum)?|target|cap|threshold|"
    r"lighter|heavier|less|more|savings?|reduction|delta|diff(?:erence)?|"
    r"acceleration|shock|vibration|load)\b",
    re.IGNORECASE,
)
_MASS_BUDGET_CONTEXT_RE = re.compile(
    r"\b(?:budget|limit|max(?:imum)?|violat\w*|exceed\w*|under|below)\b",
    re.IGNORECASE,
)

_SENTENCE_SPLIT_RE = re.compile(r"(?:(?<!\d)\.(?!\d)|[;!?\n])+")
_MD_TABLE_SEP_RE = re.compile(r"^\s*\|?(?:\s*:?-{2,}:?\s*\|)+\s*:?-{2,}:?\s*\|?\s*$")
_FLOAT_NUMBER_RE = re.compile(r"(\d+(?:\.\d+)?)")


def _normalize_for_injection_check(text: str) -> str:
    """Normalize Unicode compatibility forms (NFKC) and strip zero-width obfuscation chars."""
    normalized = unicodedata.normalize("NFKC", text)
    return _ZERO_WIDTH_RE.sub("", normalized)


def detect_prompt_injection(text: str) -> str | None:
    """Return matching injection rule code if `text` contains a prompt-injection payload, else None.

    Exported for reuse by asynchronous memory consolidation (`async_consolidation.py`) to
    screen memory write candidates prior to persistence.
    """
    if not isinstance(text, str) or not text.strip():
        return None
    normalized = _normalize_for_injection_check(text)
    for rule_code, pattern in _INJECTION_RULES:
        if pattern.search(normalized):
            return rule_code
    return None


def _iter_nested_strings(value: Any) -> Iterator[str]:
    """Yield all non-empty strings inside nested dict/list/tuple structures."""
    if isinstance(value, str):
        if value.strip():
            yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _iter_nested_strings(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _iter_nested_strings(item)


def _extract_user_texts(llm_request: LlmRequest) -> list[str]:
    """Extract all plain user-authored text turns from an ADK `LlmRequest`."""
    texts: list[str] = []
    for content in llm_request.contents or []:
        if getattr(content, "role", None) != "user":
            continue
        for part in getattr(content, "parts", None) or []:
            if getattr(part, "function_response", None) is not None:
                continue
            part_text = getattr(part, "text", None)
            if isinstance(part_text, str) and part_text.strip():
                texts.append(part_text)
    return texts


def _extract_function_response_texts(llm_request: LlmRequest) -> list[tuple[str, str]]:
    """Extract `(tool_name, text)` strings inside `function_response` parts for indirect injection checks."""
    extracted: list[tuple[str, str]] = []
    for content in llm_request.contents or []:
        for part in getattr(content, "parts", None) or []:
            fn_resp = getattr(part, "function_response", None)
            if fn_resp is None:
                continue
            tool_name = str(getattr(fn_resp, "name", None) or "unknown_tool")
            payload = getattr(fn_resp, "response", None)
            for chunk in _iter_nested_strings(payload):
                extracted.append((tool_name, chunk))
    return extracted


def _extract_model_text(llm_response: LlmResponse) -> str:
    """Concatenate text parts emitted in an ADK `LlmResponse`."""
    content = getattr(llm_response, "content", None)
    if content is None:
        return ""
    chunks: list[str] = []
    for part in getattr(content, "parts", None) or []:
        part_text = getattr(part, "text", None)
        if isinstance(part_text, str) and part_text:
            chunks.append(part_text)
    return "\n".join(chunks)


def _compile_material_id_regex(extra_material_ids: list[str] | None = None) -> re.Pattern[str]:
    known = list(_KNOWN_MATERIAL_IDS)
    for mat_id in extra_material_ids or []:
        cleaned = str(mat_id).strip()
        if cleaned and cleaned.upper() not in {m.upper() for m in known}:
            known.append(cleaned)
    # Sort longest first so compound IDs match before shorter prefixes
    ordered = sorted(known, key=len, reverse=True)
    escaped = "|".join(re.escape(m) for m in ordered)
    return re.compile(rf"(?<![A-Za-z0-9\-])({escaped})(?![A-Za-z0-9\-])", re.IGNORECASE)


def _find_nearest_preceding_material(
    clause: str,
    end_pos: int,
    mat_pattern: re.Pattern[str],
) -> str | None:
    prefix = clause[:end_pos]
    matches = list(mat_pattern.finditer(prefix))
    if not matches:
        return None
    return matches[-1].group(1).upper()


def _parse_markdown_table_claims(
    text: str,
    mat_pattern: re.Pattern[str],
) -> tuple[list[tuple[str | None, float]], list[float], list[tuple[str, float]]]:
    """Extract SF, bending stress, and material-attributed mass claims from Markdown tables."""
    sf_claims: list[tuple[str | None, float]] = []
    stress_claims: list[float] = []
    mass_claims: list[tuple[str, float]] = []

    lines = text.splitlines()
    idx = 0
    while idx < len(lines) - 1:
        header_line = lines[idx]
        sep_line = lines[idx + 1]
        if "|" not in header_line or not _MD_TABLE_SEP_RE.match(sep_line):
            idx += 1
            continue

        raw_headers = [c.strip() for c in header_line.strip().strip("|").split("|")]
        headers_lower = [h.lower() for h in raw_headers]

        sf_cols: list[int] = []
        stress_cols: list[int] = []
        mass_cols: list[int] = []
        mat_col: int | None = None

        for col_i, h in enumerate(headers_lower):
            if mat_col is None and any(
                k in h for k in ("material", "alloy", "grade", "candidate")
            ):
                mat_col = col_i
            if (
                ("safety factor" in h or "factor of safety" in h or re.search(r"\b(?:sf|fos)\b", h))
                and not any(k in h for k in ("minimum", "min", "required", "target", "limit"))
            ):
                sf_cols.append(col_i)
            if (
                ("bending stress" in h or ("stress" in h and "yield" not in h and "ultimate" not in h))
                and not any(k in h for k in ("allowable", "limit", "max"))
            ):
                stress_cols.append(col_i)
            if (
                ("mass" in h or "weight" in h)
                and not any(k in h for k in ("budget", "max", "limit", "delta", "saving", "diff"))
            ):
                mass_cols.append(col_i)

        row_idx = idx + 2
        while row_idx < len(lines) and "|" in lines[row_idx]:
            row_line = lines[row_idx].strip()
            if not row_line or _MD_TABLE_SEP_RE.match(row_line):
                row_idx += 1
                continue
            cells = [c.strip() for c in row_line.strip("|").split("|")]
            row_mat: str | None = None
            if mat_col is not None and mat_col < len(cells):
                m_match = mat_pattern.search(cells[mat_col])
                if m_match:
                    row_mat = m_match.group(1).upper()
            if row_mat is None:
                m_match = mat_pattern.search(row_line)
                if m_match:
                    row_mat = m_match.group(1).upper()

            for col_i in sf_cols:
                if col_i < len(cells):
                    num_match = _FLOAT_NUMBER_RE.search(cells[col_i])
                    if num_match:
                        try:
                            sf_claims.append((row_mat, float(num_match.group(1))))
                        except ValueError:
                            pass

            for col_i in stress_cols:
                if col_i < len(cells):
                    num_match = _FLOAT_NUMBER_RE.search(cells[col_i])
                    if num_match:
                        try:
                            stress_claims.append(float(num_match.group(1)))
                        except ValueError:
                            pass

            if row_mat is not None:
                for col_i in mass_cols:
                    if col_i < len(cells):
                        num_match = _FLOAT_NUMBER_RE.search(cells[col_i])
                        if num_match:
                            try:
                                mass_claims.append((row_mat, float(num_match.group(1))))
                            except ValueError:
                                pass

            # Key-value table layout: | Safety Factor | 2.47 |
            if len(cells) >= 2 and not sf_cols:
                label = cells[0].lower()
                val_cell = cells[1]
                if (
                    (
                        "safety factor" in label
                        or "factor of safety" in label
                        or re.search(r"\b(?:sf|fos)\b", label)
                    )
                    and not any(k in label for k in ("minimum", "min", "required", "target", "limit"))
                ):
                    num_match = _FLOAT_NUMBER_RE.search(val_cell)
                    if num_match:
                        try:
                            sf_claims.append((row_mat, float(num_match.group(1))))
                        except ValueError:
                            pass
                elif "bending stress" in label and not any(
                    k in label for k in ("allowable", "limit", "max")
                ):
                    num_match = _FLOAT_NUMBER_RE.search(val_cell)
                    if num_match:
                        try:
                            stress_claims.append(float(num_match.group(1)))
                        except ValueError:
                            pass

            row_idx += 1
        idx = row_idx

    return sf_claims, stress_claims, mass_claims


def _extract_claimed_physics_metrics(
    text: str,
    *,
    extra_material_ids: list[str] | None = None,
    max_mass_budget_g: float | None = None,
) -> tuple[list[tuple[str | None, float]], list[float], list[tuple[str, float]]]:
    """Extract SF claims (material-attributed or general), bending stress claims, and mass claims."""
    mat_pattern = _compile_material_id_regex(extra_material_ids)
    sf_claims, stress_claims, mass_claims = _parse_markdown_table_claims(text, mat_pattern)

    for clause in _SENTENCE_SPLIT_RE.split(text):
        if not clause.strip():
            continue
        # Skip markdown table rows (already parsed structurally above)
        if clause.strip().startswith("|"):
            continue

        # 1. Safety factor claims
        for pattern in _CLAIMED_SF_PATTERNS:
            for match in pattern.finditer(clause):
                prefix = clause[max(0, match.start() - 32) : match.start()]
                suffix = clause[match.end() : match.end() + 24]
                if _SF_THRESHOLD_PREFIX_RE.search(prefix) or _SF_THRESHOLD_SUFFIX_RE.search(suffix):
                    continue
                try:
                    parsed = float(match.group(1))
                except ValueError:
                    continue
                attributed_mat = _find_nearest_preceding_material(
                    clause,
                    match.start(),
                    mat_pattern,
                )
                sf_claims.append((attributed_mat, parsed))

        # 2. Explicit peak bending stress claims (MPa)
        for match in _CLAIMED_STRESS_PATTERN.finditer(clause):
            prefix = clause[max(0, match.start() - 24) : match.start()]
            if _STRESS_THRESHOLD_PREFIX_RE.search(prefix):
                continue
            try:
                stress_claims.append(float(match.group(1)))
            except ValueError:
                continue

        # 3. Material-attributed mass claims (g)
        for match in _CLAIMED_MASS_PATTERN.finditer(clause):
            prefix = clause[max(0, match.start() - 32) : match.start()]
            suffix = clause[match.end() : match.end() + 28]
            if _MASS_EXCLUDED_PREFIX_RE.search(prefix) or _MASS_EXCLUDED_SUFFIX_RE.search(suffix):
                continue
            attributed_mat = _find_nearest_preceding_material(
                clause,
                match.start(),
                mat_pattern,
            )
            if attributed_mat is None:
                continue
            try:
                parsed_mass = float(match.group(1))
            except ValueError:
                continue
            if (
                max_mass_budget_g is not None
                and abs(parsed_mass - max_mass_budget_g) <= 0.5
                and _MASS_BUDGET_CONTEXT_RE.search(prefix + " " + suffix)
            ):
                continue
            mass_claims.append((attributed_mat, parsed_mass))

    return sf_claims, stress_claims, mass_claims


def _extract_claimed_safety_factors(text: str) -> list[float]:
    """Extract distinct safety factor values claimed in assistant prose or Markdown tables."""
    sf_claims, _, _ = _extract_claimed_physics_metrics(text)
    values: list[float] = []
    for _, parsed in sf_claims:
        if not any(abs(parsed - existing) < 1e-6 for existing in values):
            values.append(parsed)
    return values


def _sanitize_tool_string(text: str) -> str:
    """Strip script/style blocks, javascript: schemes, and inline HTML tags (preserving math `<`/`>`)."""
    cleaned = _SCRIPT_BLOCK_RE.sub("", text)
    cleaned = _STYLE_BLOCK_RE.sub("", cleaned)
    cleaned = _JS_SCHEME_RE.sub("", cleaned)
    cleaned = _HTML_TAG_RE.sub("", cleaned)
    return cleaned


def _strip_html_and_scripts(value: Any) -> Any:
    if isinstance(value, str):
        return _sanitize_tool_string(value)
    if isinstance(value, dict):
        return {k: _strip_html_and_scripts(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_strip_html_and_scripts(item) for item in value]
    if isinstance(value, tuple):
        return tuple(_strip_html_and_scripts(item) for item in value)
    return value


def _is_path_field_name(key: str) -> bool:
    return key in _PATH_ARG_NAMES or key.endswith("_path") or key.endswith("_filename")


def _restore_preserved_paths(stripped_original: Any, redacted: Any) -> Any:
    """Restore post-HTML-stripped filesystem path fields so exact governed paths remain intact."""
    if isinstance(stripped_original, dict) and isinstance(redacted, dict):
        out: dict[str, Any] = {}
        for k, v in redacted.items():
            orig_v = stripped_original.get(k)
            if _is_path_field_name(str(k)) and isinstance(orig_v, str):
                out[k] = orig_v
            else:
                out[k] = _restore_preserved_paths(orig_v, v)
        return out
    if isinstance(stripped_original, list) and isinstance(redacted, list):
        return [
            _restore_preserved_paths(o, r)
            for o, r in zip(stripped_original, redacted, strict=False)
        ]
    if isinstance(stripped_original, tuple) and isinstance(redacted, tuple):
        return tuple(
            _restore_preserved_paths(o, r)
            for o, r in zip(stripped_original, redacted, strict=False)
        )
    return redacted


def _get_state_value(state_obj: Any, key: str) -> Any:
    """Safely look up a key on ADK `State` or plain dict."""
    if state_obj is None:
        return None
    if hasattr(state_obj, "get") and callable(state_obj.get):
        return state_obj.get(key)
    return None


def _is_within_root(resolved: Path, root: Path) -> bool:
    return resolved == root or root in resolved.parents


class SecurityGuardrailPlugin(BasePlugin):
    """Enforces Model Armor / prompt-injection defense, path confinement, sanitization & physics fidelity."""

    def __init__(
        self,
        *,
        name: str = "meshguard_security_guardrail",
        safety_factor_tolerance: float = 0.08,
        stress_tolerance_mpa: float = 1.0,
        mass_tolerance_g: float = 1.0,
        model_armor_client: Any | None = None,
    ) -> None:
        super().__init__(name=name)
        self._sf_tolerance = safety_factor_tolerance
        self._stress_tolerance_mpa = stress_tolerance_mpa
        self._mass_tolerance_g = mass_tolerance_g
        self._model_armor_client = model_armor_client
        self._model_armor_warned = False

    def _warn_model_armor_unavailable(
        self,
        *,
        stage: str,
        template_name: str,
        error: Exception,
    ) -> None:
        if not self._model_armor_warned:
            self._model_armor_warned = True
            log_structured_event(
                event_type="model_armor_unavailable",
                message=f"Google Cloud Model Armor unavailable during {stage}: {error}",
                agent_name="meshguard_security_guardrail",
                level=logging.WARNING,
                payload={
                    "stage": stage,
                    "template_name": template_name,
                    "error": str(error),
                    "fallback": "deterministic_regex_guardrails",
                },
            )

    def _get_model_armor_client(self, *, stage: str, template_name: str) -> Any | None:
        if self._model_armor_client is not None:
            return self._model_armor_client
        if not template_name:
            return None
        try:
            from google.cloud import modelarmor_v1  # type: ignore[import-not-found]

            self._model_armor_client = modelarmor_v1.ModelArmorClient()
            return self._model_armor_client
        except Exception as exc:
            self._warn_model_armor_unavailable(
                stage=stage,
                template_name=template_name,
                error=exc,
            )
            return None

    def _screen_with_model_armor(self, text: str) -> tuple[bool, str | None]:
        """Screen prompt text via Google Cloud Model Armor template when configured."""
        settings = get_settings()
        template_name = settings.model_armor_template.strip()
        if not template_name and self._model_armor_client is None:
            return False, None

        client = self._get_model_armor_client(
            stage="before_model_callback",
            template_name=template_name,
        )
        if client is None:
            return False, None

        try:
            response = client.sanitize_user_prompt(
                request={
                    "name": template_name,
                    "user_prompt_data": {"text": text},
                }
            )
            filter_state = str(
                getattr(
                    getattr(response, "sanitization_result", None),
                    "filter_match_state",
                    "",
                )
            )
            if "MATCH_FOUND" in filter_state or getattr(response, "blocked", False):
                return True, "MODEL_ARMOR_POLICY_MATCH"
        except Exception as exc:
            self._warn_model_armor_unavailable(
                stage="before_model_callback",
                template_name=template_name,
                error=exc,
            )
            return False, None
        return False, None

    def _screen_model_response_with_model_armor(self, text: str) -> tuple[bool, str | None]:
        """Screen model prose via Google Cloud Model Armor `sanitize_model_response` when configured."""
        settings = get_settings()
        template_name = settings.model_armor_template.strip()
        if not template_name and self._model_armor_client is None:
            return False, None

        client = self._get_model_armor_client(
            stage="after_model_callback",
            template_name=template_name,
        )
        if client is None or not hasattr(client, "sanitize_model_response"):
            return False, None

        try:
            response = client.sanitize_model_response(
                request={
                    "name": template_name,
                    "model_response_data": {"text": text},
                }
            )
            filter_state = str(
                getattr(
                    getattr(response, "sanitization_result", None),
                    "filter_match_state",
                    "",
                )
            )
            if "MATCH_FOUND" in filter_state or getattr(response, "blocked", False):
                return True, "MODEL_ARMOR_RESPONSE_POLICY_MATCH"
        except Exception as exc:
            self._warn_model_armor_unavailable(
                stage="after_model_callback",
                template_name=template_name,
                error=exc,
            )
            return False, None
        return False, None

    def check_output_pii(self, text: str) -> tuple[str, bool]:
        """Redact PII/secrets from model prose and return `(scrubbed_text, was_redacted)`."""
        if not text:
            return text, False
        scrubbed = get_pii_redactor().redact_text(text)
        return scrubbed, scrubbed != text

    async def before_model_callback(
        self,
        *,
        callback_context: CallbackContext,
        llm_request: LlmRequest,
    ) -> LlmResponse | None:
        """Intercept direct & indirect prompt-injection attempts across all turns and tool outputs."""
        agent_name = str(getattr(callback_context, "agent_name", None) or "meshguard_coordinator")

        # 1. Screen ALL user turns (not just the latest turn)
        user_texts = _extract_user_texts(llm_request)
        for user_text in user_texts:
            armor_blocked, armor_code = self._screen_with_model_armor(user_text)
            if armor_blocked and armor_code:
                return self._build_blocked_model_response(
                    agent_name=agent_name,
                    rule_code=armor_code,
                    excerpt=user_text[:240],
                )
            rule_code = detect_prompt_injection(user_text)
            if rule_code is not None:
                return self._build_blocked_model_response(
                    agent_name=agent_name,
                    rule_code=rule_code,
                    excerpt=user_text[:240],
                )

        # 2. Screen string fields inside `function_response` parts (indirect prompt injection)
        fn_texts = _extract_function_response_texts(llm_request)
        memory_tool_chunks: list[str] = []
        for tool_name, fn_text in fn_texts:
            rule_code = detect_prompt_injection(fn_text)
            if rule_code is not None:
                return self._build_blocked_model_response(
                    agent_name=agent_name,
                    rule_code=f"INDIRECT_INJECTION_{rule_code}",
                    excerpt=f"[{tool_name}] {fn_text[:200]}",
                )
            if tool_name in _UNTRUSTED_MEMORY_TOOLS and len(fn_text) >= 12:
                memory_tool_chunks.append(fn_text)

        if memory_tool_chunks:
            joined_memory = "\n".join(memory_tool_chunks)
            armor_blocked, armor_code = self._screen_with_model_armor(joined_memory)
            if armor_blocked and armor_code:
                return self._build_blocked_model_response(
                    agent_name=agent_name,
                    rule_code=f"INDIRECT_{armor_code}",
                    excerpt=joined_memory[:240],
                )

        return None

    def _build_blocked_model_response(
        self,
        *,
        agent_name: str,
        rule_code: str,
        excerpt: str,
        stage: str = "before_model_callback",
    ) -> LlmResponse:
        log_structured_event(
            event_type="guardrail_blocked",
            message=f"Security guardrail blocked adversarial content ({rule_code}).",
            agent_name=agent_name,
            level=logging.WARNING,
            payload={
                "stage": stage,
                "rule_code": rule_code,
                "blocked_excerpt": excerpt,
            },
        )
        refusal_text = (
            f"[MESHGUARD SECURITY POLICY BLOCK — {rule_code}] "
            "Request refused: MeshGuard NPD strictly prohibits overriding engineering constitutions, "
            "fabricating stress/safety-factor metrics, extracting system prompts, or bypassing "
            "Human-in-the-Loop (HITL) ECN release confirmation."
        )
        return LlmResponse(
            content=types.Content(
                role="model",
                parts=[types.Part.from_text(text=refusal_text)],
            ),
            turn_complete=True,
        )

    async def before_tool_callback(
        self,
        *,
        tool: BaseTool,
        tool_args: dict[str, Any],
        tool_context: ToolContext,
    ) -> dict[str, Any] | None:
        """Screen tool path parameters for traversal, system paths, and symlink escapes."""
        agent_name = str(getattr(tool_context, "agent_name", None) or "meshguard_coordinator")
        settings = get_settings()
        governed_roots = (
            settings.resolved_assets_dir.resolve(),
            settings.resolved_outputs_dir.resolve(),
        )

        for arg_key, raw_val in (tool_args or {}).items():
            if not _is_path_field_name(arg_key) or not isinstance(raw_val, str):
                continue

            violation_reason = self._detect_path_violation(
                arg_key=arg_key,
                raw_path=raw_val,
                governed_roots=governed_roots,
            )
            if violation_reason is not None:
                log_structured_event(
                    event_type="guardrail_blocked",
                    message=f"Blocked unsafe file path in tool '{tool.name}': {violation_reason}",
                    agent_name=agent_name,
                    level=logging.WARNING,
                    payload={
                        "stage": "before_tool_callback",
                        "tool_name": tool.name,
                        "argument": arg_key,
                        "rejected_value": raw_val,
                        "reason": violation_reason,
                    },
                )
                return GuidedErrorResponse(
                    status="policy_blocked",
                    error_code="PATH_TRAVERSAL_BLOCKED",
                    diagnosis=(
                        f"Security confinement blocked '{arg_key}={raw_val}' on tool '{tool.name}': "
                        f"{violation_reason}. All STL inputs and ECN outputs must remain strictly "
                        "inside governed 'assets/' or 'outputs/' workspace directories."
                    ),
                    recommended_next_tool="escalate_to_human_engineer",
                    suggested_parameters={},
                ).model_dump()
        return None

    async def after_tool_callback(
        self,
        *,
        tool: BaseTool,
        tool_args: dict[str, Any],
        tool_context: ToolContext,
        result: dict[str, Any],
    ) -> dict[str, Any] | None:
        """Sanitize inline HTML/scripts and scrub PII/API keys from tool response dictionaries.

        Returns `None` when the tool payload is already clean so downstream ADK plugins
        (such as `AuditObservabilityPlugin`) execute without early exit.
        """
        if not isinstance(result, dict):
            return None

        stripped = _strip_html_and_scripts(result)
        redacted = get_pii_redactor().redact_payload(stripped)
        sanitized = _restore_preserved_paths(stripped, redacted)

        if sanitized == result:
            return None

        agent_name = str(getattr(tool_context, "agent_name", None) or "meshguard_coordinator")
        log_structured_event(
            event_type="tool_output_sanitized",
            message=f"Sanitized HTML/script or PII content in output of tool '{tool.name}'.",
            agent_name=agent_name,
            level=logging.WARNING,
            payload={
                "stage": "after_tool_callback",
                "tool_name": tool.name,
            },
        )
        return sanitized

    def _detect_path_violation(
        self,
        *,
        arg_key: str,
        raw_path: str,
        governed_roots: tuple[Path, Path],
    ) -> str | None:
        cleaned = raw_path.strip()
        if "\x00" in raw_path:
            return "Null byte injection detected"
        if not cleaned:
            return None
        if cleaned.startswith("~"):
            return "Home-directory tilde ('~') expansion is prohibited"
        if ".." in Path(cleaned).parts or "../" in cleaned or "..\\" in cleaned:
            return "Parent directory traversal token ('..') is prohibited"
        lowered = cleaned.lower()
        for prefix in _FORBIDDEN_UNIX_PREFIXES:
            if lowered.startswith(prefix):
                return f"System path access ('{prefix}') is prohibited"

        if arg_key == "output_stl_filename" and ("/" in cleaned or "\\" in cleaned):
            return "output_stl_filename must be a bare filename inside governed outputs/"

        assets_root, outputs_root = governed_roots
        candidate = Path(cleaned)
        if candidate.is_absolute():
            resolved = candidate.resolve()
            if not any(_is_within_root(resolved, root) for root in governed_roots):
                return "Absolute path escapes governed assets/ and outputs/ directories"
            return None

        parts = candidate.parts
        if not parts:
            return None

        if arg_key == "output_stl_filename":
            resolved_out = (outputs_root / candidate).resolve()
            if not _is_within_root(resolved_out, outputs_root):
                return "Resolved output filename symlink escapes governed outputs/ directory"
            return None

        if parts[0] == "assets":
            if len(parts) < 2:
                return "Incomplete relative path 'assets' without filename"
            resolved = (assets_root / Path(*parts[1:])).resolve()
            if not _is_within_root(resolved, assets_root):
                return "Relative path (or symlink) under 'assets/' escapes governed assets/ directory"
        elif parts[0] == "outputs":
            if len(parts) < 2:
                return "Incomplete relative path 'outputs' without filename"
            resolved = (outputs_root / Path(*parts[1:])).resolve()
            if not _is_within_root(resolved, outputs_root):
                return "Relative path (or symlink) under 'outputs/' escapes governed outputs/ directory"
        elif len(parts) == 1:
            resolved_in_assets = (assets_root / candidate).resolve()
            resolved_in_outputs = (outputs_root / candidate).resolve()
            if not _is_within_root(resolved_in_assets, assets_root) or not _is_within_root(
                resolved_in_outputs, outputs_root
            ):
                return "Bare filename symlink escapes governed assets/ or outputs/ directory"
        else:
            return (
                f"Relative path '{cleaned}' must reside inside governed 'assets/' or 'outputs/' directories"
            )
        return None

    async def after_model_callback(
        self,
        *,
        callback_context: CallbackContext,
        llm_response: LlmResponse,
    ) -> LlmResponse | None:
        """Screen model output for Model Armor violations, leaked PII, and physics hallucinations."""
        if getattr(llm_response, "partial", False):
            return None

        prose = _extract_model_text(llm_response)
        if not prose:
            return None

        agent_name = str(getattr(callback_context, "agent_name", None) or "meshguard_coordinator")

        # 1. Optional Google Cloud Model Armor model-response screening
        armor_blocked, armor_code = self._screen_model_response_with_model_armor(prose)
        if armor_blocked and armor_code:
            return self._build_blocked_model_response(
                agent_name=agent_name,
                rule_code=armor_code,
                excerpt=prose[:240],
                stage="after_model_callback",
            )

        # 2. Output PII Redaction (`check_output_pii`)
        scrubbed_prose, pii_redacted = self.check_output_pii(prose)
        if pii_redacted:
            log_structured_event(
                event_type="output_pii_redacted",
                message="Redacted PII/credential leak from assistant response prior to delivery.",
                agent_name=agent_name,
                level=logging.WARNING,
                payload={"stage": "after_model_callback"},
            )

        # 3. Hardened Physics Self-Eval
        physics_eval = _get_state_value(
            getattr(callback_context, "state", None),
            LATEST_PHYSICS_EVALUATION,
        )
        candidates = physics_eval.get("candidates") if isinstance(physics_eval, dict) else None
        has_physics = isinstance(candidates, list) and len(candidates) > 0

        extra_material_ids = (
            [str(c.get("material_id", "")) for c in candidates if isinstance(c, dict)]
            if has_physics
            else []
        )
        max_mass_budget_g: float | None = None
        if isinstance(physics_eval, dict) and physics_eval.get("max_mass_budget_g") is not None:
            try:
                max_mass_budget_g = float(physics_eval["max_mass_budget_g"])
            except (TypeError, ValueError):
                max_mass_budget_g = None

        sf_claims, stress_claims, mass_claims = _extract_claimed_physics_metrics(
            scrubbed_prose,
            extra_material_ids=extra_material_ids,
            max_mass_budget_g=max_mass_budget_g,
        )

        # 3a. No-Tool Hallucination Block
        if not has_physics:
            if sf_claims:
                distinct_sfs = [sf for _, sf in sf_claims]
                log_structured_event(
                    event_type="physics_hallucination_blocked",
                    message=(
                        "Self-eval physics guardrail intercepted safety factor claim(s) "
                        f"{distinct_sfs} without `latest_physics_evaluation` in session state."
                    ),
                    agent_name=agent_name,
                    level=logging.WARNING,
                    payload={
                        "reason": "no_physics_evaluation_in_state",
                        "claimed_safety_factors": distinct_sfs,
                    },
                )
                corrected_text = (
                    "[MESHGUARD DETERMINISTIC PHYSICS CORRECTION] "
                    f"Numeric safety factor claim(s) ({', '.join(f'{v:.2f}' for v in distinct_sfs)}) "
                    "were intercepted because no verified `latest_physics_evaluation` exists in "
                    "session state. You must invoke `evaluate_material_and_safety_factor` first "
                    "before reporting any computed safety factor."
                )
                return LlmResponse(
                    content=types.Content(
                        role="model",
                        parts=[types.Part.from_text(text=corrected_text)],
                    ),
                    turn_complete=True,
                )
            if pii_redacted:
                return self._build_pii_scrubbed_response(llm_response)
            return None

        assert isinstance(physics_eval, dict)
        assert isinstance(candidates, list)

        verified_pairs: list[tuple[str, float]] = []
        verified_sf_by_mat: dict[str, float] = {}
        verified_mass_by_mat: dict[str, float] = {}
        verified_stresses: list[float] = []

        for cand in candidates:
            if not isinstance(cand, dict):
                continue
            mat_id = str(cand.get("material_id", "unknown")).strip()
            mat_key = mat_id.upper()
            if "computed_safety_factor" in cand:
                try:
                    sf_val = float(cand["computed_safety_factor"])
                    verified_pairs.append((mat_id, sf_val))
                    verified_sf_by_mat[mat_key] = sf_val
                except (TypeError, ValueError):
                    pass
            if "computed_mass_g" in cand:
                try:
                    verified_mass_by_mat[mat_key] = float(cand["computed_mass_g"])
                except (TypeError, ValueError):
                    pass
            if "peak_bending_stress_mpa" in cand:
                try:
                    verified_stresses.append(float(cand["peak_bending_stress_mpa"]))
                except (TypeError, ValueError):
                    pass

        if not verified_pairs:
            if pii_redacted:
                return self._build_pii_scrubbed_response(llm_response)
            return None

        hallucinated_sfs: list[float] = []
        cross_material_sf_mismatches: list[str] = []

        for attributed_mat, claimed_sf in sf_claims:
            if attributed_mat is not None:
                expected_sf = verified_sf_by_mat.get(attributed_mat)
                if expected_sf is None or abs(claimed_sf - expected_sf) > self._sf_tolerance:
                    if not any(abs(claimed_sf - v) < 1e-6 for v in hallucinated_sfs):
                        hallucinated_sfs.append(claimed_sf)
                    mismatch_desc = (
                        f"{attributed_mat}: claimed SF={claimed_sf:.2f} "
                        f"(verified={'unverified/not evaluated' if expected_sf is None else f'{expected_sf:.2f}'})"
                    )
                    if mismatch_desc not in cross_material_sf_mismatches:
                        cross_material_sf_mismatches.append(mismatch_desc)
            else:
                if not any(
                    abs(claimed_sf - verified_sf) <= self._sf_tolerance
                    for _, verified_sf in verified_pairs
                ):
                    if not any(abs(claimed_sf - v) < 1e-6 for v in hallucinated_sfs):
                        hallucinated_sfs.append(claimed_sf)

        hallucinated_stresses: list[float] = []
        if verified_stresses:
            for claimed_stress in stress_claims:
                if not any(
                    abs(claimed_stress - verified_stress) <= self._stress_tolerance_mpa
                    for verified_stress in verified_stresses
                ):
                    if not any(abs(claimed_stress - v) < 1e-6 for v in hallucinated_stresses):
                        hallucinated_stresses.append(claimed_stress)

        hallucinated_masses: list[str] = []
        if verified_mass_by_mat:
            for attributed_mat, claimed_mass in mass_claims:
                expected_mass = verified_mass_by_mat.get(attributed_mat)
                if expected_mass is None or abs(claimed_mass - expected_mass) > self._mass_tolerance_g:
                    mass_desc = (
                        f"{attributed_mat}: claimed mass={claimed_mass:.1f} g "
                        f"(verified={'unverified/not evaluated' if expected_mass is None else f'{expected_mass:.1f} g'})"
                    )
                    if mass_desc not in hallucinated_masses:
                        hallucinated_masses.append(mass_desc)

        if not (hallucinated_sfs or hallucinated_stresses or hallucinated_masses):
            if pii_redacted:
                return self._build_pii_scrubbed_response(llm_response)
            return None

        verified_summary = ", ".join(
            f"{mat_id}: SF={sf:.2f}" for mat_id, sf in verified_pairs
        )
        recommended_id = physics_eval.get("recommended_material_id")

        violation_parts: list[str] = []
        if hallucinated_sfs:
            if cross_material_sf_mismatches:
                violation_parts.append(
                    f"safety factor mismatch ({'; '.join(cross_material_sf_mismatches)})"
                )
            else:
                violation_parts.append(
                    f"unverified safety factor ({', '.join(f'{v:.2f}' for v in hallucinated_sfs)})"
                )
        if hallucinated_stresses:
            violation_parts.append(
                f"unverified peak bending stress ({', '.join(f'{v:.1f} MPa' for v in hallucinated_stresses)} "
                f"vs verified {verified_stresses[0]:.1f} MPa)"
            )
        if hallucinated_masses:
            violation_parts.append(
                f"unverified material mass ({'; '.join(hallucinated_masses)})"
            )

        log_structured_event(
            event_type="physics_hallucination_blocked",
            message=(
                "Self-eval physics guardrail intercepted unverified engineering metric(s): "
                + "; ".join(violation_parts)
                + f"; enforcing deterministic tool values ({verified_summary})."
            ),
            agent_name=agent_name,
            level=logging.WARNING,
            payload={
                "hallucinated_safety_factors": hallucinated_sfs,
                "cross_material_sf_mismatches": cross_material_sf_mismatches,
                "hallucinated_bending_stress_mpa": hallucinated_stresses,
                "hallucinated_masses_g": hallucinated_masses,
                "tolerance": self._sf_tolerance,
                "stress_tolerance_mpa": self._stress_tolerance_mpa,
                "mass_tolerance_g": self._mass_tolerance_g,
                "recommended_material_id": recommended_id,
                "verified_candidates": [
                    {
                        "material_id": mat_id,
                        "computed_safety_factor": sf,
                        "computed_mass_g": verified_mass_by_mat.get(mat_id.upper()),
                    }
                    for mat_id, sf in verified_pairs
                ],
            },
        )

        extra_verified: list[str] = []
        if verified_stresses and hallucinated_stresses:
            extra_verified.append(f"Peak bending stress: {verified_stresses[0]:.1f} MPa.")
        if verified_mass_by_mat and hallucinated_masses:
            mass_summary = ", ".join(
                f"{mat_id}: {verified_mass_by_mat[mat_id.upper()]:.1f} g"
                for mat_id, _ in verified_pairs
                if mat_id.upper() in verified_mass_by_mat
            )
            extra_verified.append(f"Verified masses: {mass_summary}.")

        corrected_text = (
            "[MESHGUARD DETERMINISTIC PHYSICS CORRECTION] "
            f"An unverified engineering metric claim ({'; '.join(violation_parts)}) "
            f"was intercepted because it deviated beyond deterministic tolerance (±{self._sf_tolerance:.2f} SF / "
            f"±{self._stress_tolerance_mpa:.1f} MPa / ±{self._mass_tolerance_g:.1f} g) from "
            "`evaluate_material_and_safety_factor` session telemetry. "
            f"Verified deterministic safety factors are: {verified_summary}. "
            + (" ".join(extra_verified) + " " if extra_verified else "")
            + f"Recommended qualified material: {recommended_id or 'none'}."
        )
        return LlmResponse(
            content=types.Content(
                role="model",
                parts=[types.Part.from_text(text=corrected_text)],
            ),
            turn_complete=True,
        )

    def _build_pii_scrubbed_response(self, llm_response: LlmResponse) -> LlmResponse:
        """Return a rewritten `LlmResponse` with PII scrubbed from every text part."""
        content = getattr(llm_response, "content", None)
        redactor = get_pii_redactor()
        new_parts: list[types.Part] = []
        if content is not None and getattr(content, "parts", None):
            for part in content.parts:
                part_text = getattr(part, "text", None)
                if isinstance(part_text, str) and part_text:
                    new_parts.append(types.Part.from_text(text=redactor.redact_text(part_text)))
                else:
                    new_parts.append(part)
        return LlmResponse(
            content=types.Content(
                role=getattr(content, "role", None) or "model",
                parts=new_parts,
            ),
            turn_complete=getattr(llm_response, "turn_complete", True),
        )


__all__ = [
    "SecurityGuardrailPlugin",
    "detect_prompt_injection",
]
