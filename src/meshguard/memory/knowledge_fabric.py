"""Part-Revision-Material Relational Knowledge Fabric & Gemini Enterprise Memory Bank Bridge.

Long-Term Memory, Multi-Tenant Isolation & PII-Scrubbed Knowledge Graph:
- Persists relational `Part -> Revision -> Material -> DFM Findings` lineage in SQLite WAL mode
  with deterministic HMAC-SHA256 `user_id` pseudonymization (`usr_<16hex>`) for multi-tenant
  isolation without storing raw engineer emails or collapsing all users into `"[REDACTED_EMAIL]"`.
- Bridges consolidated engineering lessons to regional `google.adk.memory.VertexAiMemoryBankService`
  with server-side consolidation (`custom_metadata={"enable_consolidation": True}`), bounded
  exponential-backoff retry, and bidirectional `search_memory` recall.
- Scrubs every record via `PIIRedactor.redact_payload(...)` BEFORE writing to SQLite or Vertex AI.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import inspect
import json
import logging
import math
import re
import sqlite3
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated, Any

from google.adk.memory import VertexAiMemoryBankService
from google.adk.memory.memory_entry import MemoryEntry
from google.adk.tools import ToolContext
from google.genai import types
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from meshguard.config.settings import get_settings
from meshguard.observability.logging import log_structured_event
from meshguard.schemas.errors import GuidedErrorResponse
from meshguard.security.pii_redactor import PIIRedactor, get_pii_redactor

_MEMORY_BANK_RETRY_DELAYS_S: tuple[float, ...] = (0.25, 0.5, 1.0)
_DEFAULT_PSEUDONYM_SALT: str = "meshguard-npd-default-salt"
_HEX_CHARS: frozenset[str] = frozenset("0123456789abcdef")

VALID_SOURCE_TYPES: frozenset[str] = frozenset(
    {"explicit_user", "implicit_dialogue", "tool_output", "bootstrapped"}
)
DEFAULT_LESSON_TTL_DAYS: int = 180
_SUPERSEDABLE_DEFECT_CODES: frozenset[str] = frozenset(
    {
        "INSUFFICIENT_SAFETY_FACTOR",
        "NON_WATERTIGHT_MESH",
        "UNIT_SCALE_INCH_ANOMALY",
    }
)
_SOURCE_IMPORTANCE_WEIGHTS: dict[str, float] = {
    "tool_output": 1.0,
    "explicit_user": 1.0,
    "bootstrapped": 0.90,
    "implicit_dialogue": 0.85,
}
_SEARCH_STOP_WORDS: frozenset[str] = frozenset(
    {
        "the",
        "and",
        "for",
        "with",
        "from",
        "that",
        "this",
        "are",
        "was",
        "were",
        "of",
        "on",
        "at",
        "by",
        "or",
        "is",
        "as",
        "an",
        "to",
    }
)
_TOKEN_PATTERN = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)+|[a-z0-9_]+")
_LESSON_MIGRATION_COLUMNS: tuple[tuple[str, str], ...] = (
    ("source_type", "TEXT NOT NULL DEFAULT 'tool_output'"),
    ("confidence_score", "REAL NOT NULL DEFAULT 0.85"),
    ("corroboration_count", "INTEGER NOT NULL DEFAULT 1"),
    ("state_hash", "TEXT"),
    ("superseded_by", "TEXT"),
    ("expires_at", "TEXT"),
)

_FABRIC_CACHE: dict[tuple[Path, str, str], PartRevisionKnowledgeFabric] = {}
_FABRIC_CACHE_LOCK = threading.Lock()


def _tokenize_for_search(text: str | None) -> set[str]:
    """Tokenize automotive part IDs, material codes, defect codes, and free text for overlap scoring."""
    if not text:
        return set()
    lowered = text.lower()
    tokens: set[str] = set()
    for match in _TOKEN_PATTERN.findall(lowered):
        if len(match) >= 2 and match not in _SEARCH_STOP_WORDS:
            tokens.add(match)
        for sub in re.split(r"[-_]+", match):
            if len(sub) >= 2 and sub not in _SEARCH_STOP_WORDS:
                tokens.add(sub)
    return tokens


def _parse_iso_utc(raw_ts: str | None) -> datetime | None:
    """Parse an ISO-8601 timestamp string into a UTC-aware `datetime`."""
    if not raw_ts:
        return None
    try:
        parsed = datetime.fromisoformat(str(raw_ts).replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            return parsed.replace(tzinfo=UTC)
        return parsed.astimezone(UTC)
    except Exception:
        return None


def _is_qualified_resolution(
    material_id: str | None,
    defect_codes: list[str],
    payload: dict[str, Any],
) -> bool:
    """Return True if a lesson represents a qualified material / ECN release capable of superseding prior failures."""
    if not material_id or not str(material_id).strip():
        return False
    norm_material = str(material_id).strip().upper()
    if len(defect_codes) == 0:
        return True

    if isinstance(payload, dict):
        if payload.get("status") == "ecn_released" or payload.get("ecn_id"):
            return True
        if payload.get("overall_qualified") is True:
            return True
        ecn_block = payload.get("latest_ecn_release")
        if isinstance(ecn_block, dict) and (
            ecn_block.get("ecn_id") or ecn_block.get("status") == "ecn_released"
        ):
            return True

        physics_block = payload.get("latest_physics_evaluation")
        if not isinstance(physics_block, dict):
            physics_block = payload
        qualified_ids = physics_block.get("qualified_material_ids") or []
        if any(str(mid).strip().upper() == norm_material for mid in qualified_ids):
            return True
        for cand in physics_block.get("candidates") or []:
            if (
                isinstance(cand, dict)
                and str(cand.get("material_id") or "").strip().upper() == norm_material
                and cand.get("overall_qualified") is True
            ):
                return True
    return False


def _row_to_lesson_dict(row: sqlite3.Row) -> dict[str, Any]:
    """Convert a SQLite `dfm_lessons` row into a normalized dictionary with provenance metadata."""
    keys = set(row.keys())
    return {
        "lesson_id": row["lesson_id"],
        "part_id": row["part_id"],
        "revision_tag": row["revision_tag"],
        "material_id": row["material_id"],
        "defect_codes": json.loads(row["defect_codes_json"]),
        "lesson_summary": row["lesson_summary"],
        "payload": json.loads(row["payload_json"]),
        "synced_to_vertex": bool(row["synced_to_vertex"]),
        "user_id": row["user_id"],
        "source_type": str(row["source_type"]) if "source_type" in keys and row["source_type"] else "tool_output",
        "confidence_score": float(row["confidence_score"])
        if "confidence_score" in keys and row["confidence_score"] is not None
        else 0.85,
        "corroboration_count": int(row["corroboration_count"])
        if "corroboration_count" in keys and row["corroboration_count"] is not None
        else 1,
        "state_hash": row["state_hash"] if "state_hash" in keys else None,
        "superseded_by": row["superseded_by"] if "superseded_by" in keys else None,
        "expires_at": row["expires_at"] if "expires_at" in keys else None,
        "created_at": row["created_at"],
    }


class RecallPartHistoryInput(BaseModel):
    """Strict Pydantic v2 input contract for `recall_part_dfm_history`."""

    model_config = ConfigDict(extra="forbid")

    part_id: str = Field(
        default="EV-BRKT-402",
        min_length=2,
        max_length=64,
        pattern=r"^[A-Za-z0-9_\-]+$",
        description="Canonical automotive NPD part identifier (e.g., 'EV-BRKT-402').",
    )
    material_id: str | None = Field(
        default=None,
        min_length=2,
        max_length=32,
        pattern=r"^[A-Za-z0-9_\-\.]+$",
        description="Optional material filter (e.g., '6061-T6' or 'PA66-GF30').",
    )
    limit: int = Field(
        default=10,
        ge=1,
        le=50,
        description="Maximum number of consolidated DFM lesson entries to return (1..50).",
    )
    query: str | None = Field(
        default=None,
        max_length=256,
        description=(
            "Optional keyword/semantic DFM query for ranked relevance, recency, and "
            "confidence recall across part lessons."
        ),
    )

    @field_validator("part_id", mode="before")
    @classmethod
    def _clean_part_id(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip()
        return value

    @field_validator("material_id", mode="before")
    @classmethod
    def _clean_material_id(cls, value: Any) -> Any:
        if value is None:
            return None
        if isinstance(value, str):
            cleaned = value.strip().upper()
            return cleaned or None
        return value

    @field_validator("query", mode="before")
    @classmethod
    def _clean_query(cls, value: Any) -> Any:
        if value is None:
            return None
        if isinstance(value, str):
            cleaned = value.strip()
            return cleaned or None
        return value


def _run_coro_sync(coro: Any, *, timeout_s: float = 5.0) -> Any:
    """Safely execute a coroutine from synchronous code whether or not an event loop is running."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(asyncio.run, coro)
        return future.result(timeout=timeout_s)


def _format_memory_search_response(
    response: Any,
    *,
    redactor: PIIRedactor,
    limit: int = 10,
) -> list[dict[str, Any]]:
    """Normalize ADK `SearchMemoryResponse` or raw memory entries into concise PII-scrubbed snippets."""
    raw_items: Any = getattr(response, "memories", None)
    if raw_items is None and isinstance(response, (list, tuple)):
        raw_items = response
    if not raw_items:
        return []

    snippets: list[dict[str, Any]] = []
    for item in list(raw_items)[: max(1, int(limit))]:
        if isinstance(item, dict):
            text_val = str(item.get("text") or item.get("lesson_summary") or "").strip()
            if not text_val:
                continue
            raw_meta = item.get("metadata") or item.get("custom_metadata") or {}
            snippets.append(
                {
                    "text": redactor.redact_text(text_val),
                    "author": item.get("author"),
                    "timestamp": item.get("timestamp"),
                    "metadata": redactor.redact_payload(raw_meta)
                    if isinstance(raw_meta, dict)
                    else {},
                }
            )
            continue

        content = getattr(item, "content", None)
        parts = getattr(content, "parts", None) if content is not None else None
        text_chunks = [
            str(getattr(part, "text", "")).strip()
            for part in (parts or [])
            if isinstance(getattr(part, "text", None), str)
            and str(getattr(part, "text", "")).strip()
        ]
        text_val = " ".join(text_chunks).strip()
        if not text_val:
            continue

        raw_meta = getattr(item, "custom_metadata", None) or {}
        snippets.append(
            {
                "text": redactor.redact_text(text_val),
                "author": getattr(item, "author", None),
                "timestamp": getattr(item, "timestamp", None),
                "metadata": redactor.redact_payload(dict(raw_meta))
                if isinstance(raw_meta, dict)
                else {},
            }
        )
    return snippets


def _resolve_regional_memory_bank_location() -> str:
    """Resolve regional endpoint for Vertex AI Memory Bank (never 'global')."""
    settings = get_settings()
    region = (settings.memory_bank_location or "").strip()
    if not region or region.lower() == "global":
        return "us-central1"
    return region


class PartRevisionKnowledgeFabric:
    """Relational engineering memory store linking CAD Parts, Revisions, Materials, and DFM Lessons."""

    def __init__(
        self,
        db_path: Path | str | None = None,
        memory_bank_service: Any | None = None,
        redactor: PIIRedactor | None = None,
    ) -> None:
        settings = get_settings()
        resolved_path = Path(db_path) if db_path is not None else settings.resolved_knowledge_db_path
        resolved_path.parent.mkdir(parents=True, exist_ok=True)
        self._db_path = resolved_path
        self._redactor = redactor or get_pii_redactor()
        self._memory_bank_service = (
            memory_bank_service
            if memory_bank_service is not None
            else self._init_vertex_memory_bank_if_configured()
        )
        self._ensure_schema()

    @property
    def db_path(self) -> Path:
        return self._db_path

    @property
    def has_vertex_memory_bank(self) -> bool:
        return self._memory_bank_service is not None

    def _pseudonymize_user_id(self, user_id: str | None) -> str:
        """Deterministically pseudonymize a tenant user identifier without PII collision."""
        raw = (user_id or "").strip()
        if not raw or raw.lower() == "global":
            return "global"
        if raw.startswith("usr_") and len(raw) == 20 and all(ch in _HEX_CHARS for ch in raw[4:]):
            return raw

        redactor_fn = getattr(self._redactor, "pseudonymize_user_id", None)
        if callable(redactor_fn):
            pseudonym = str(redactor_fn(raw)).strip()
            if pseudonym and "[REDACTED" not in pseudonym:
                return pseudonym

        settings = get_settings()
        salt = (settings.user_pseudonym_salt or _DEFAULT_PSEUDONYM_SALT).encode("utf-8")
        digest = hmac.new(salt, raw.lower().encode("utf-8"), hashlib.sha256).hexdigest()
        return f"usr_{digest[:16]}"

    def _init_vertex_memory_bank_if_configured(self) -> VertexAiMemoryBankService | None:
        settings = get_settings()
        if not settings.memory_bank_id:
            return None
        region = _resolve_regional_memory_bank_location()
        try:
            return VertexAiMemoryBankService(
                project=settings.google_cloud_project or None,
                location=region,
                agent_engine_id=settings.memory_bank_id,
            )
        except Exception as exc:
            log_structured_event(
                event_type="vertex_memory_bank_init_fallback",
                message=f"Falling back to local SQLite Knowledge Fabric: {exc}",
                agent_name="memory_subsystem",
                level=logging.WARNING,
                payload={
                    "memory_bank_id": settings.memory_bank_id,
                    "memory_bank_location": region,
                },
            )
            return None

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self._db_path), timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        return conn

    def _ensure_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS parts (
                    part_id TEXT PRIMARY KEY,
                    domain_category TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS part_revisions (
                    revision_uid TEXT PRIMARY KEY,
                    part_id TEXT NOT NULL,
                    revision_tag TEXT NOT NULL,
                    stl_path TEXT NOT NULL,
                    is_watertight INTEGER NOT NULL,
                    unit_system TEXT NOT NULL,
                    volume_mm3 REAL NOT NULL,
                    flange_thickness_mm REAL NOT NULL,
                    selected_material_id TEXT,
                    computed_safety_factor REAL,
                    computed_mass_g REAL,
                    ecn_id TEXT,
                    metadata_json TEXT NOT NULL,
                    user_id TEXT NOT NULL DEFAULT 'global',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(part_id) REFERENCES parts(part_id)
                );

                CREATE TABLE IF NOT EXISTS dfm_lessons (
                    lesson_id TEXT PRIMARY KEY,
                    part_id TEXT NOT NULL,
                    revision_tag TEXT NOT NULL,
                    material_id TEXT,
                    defect_codes_json TEXT NOT NULL,
                    lesson_summary TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    synced_to_vertex INTEGER NOT NULL DEFAULT 0,
                    user_id TEXT NOT NULL DEFAULT 'global',
                    source_type TEXT NOT NULL DEFAULT 'tool_output',
                    confidence_score REAL NOT NULL DEFAULT 0.85,
                    corroboration_count INTEGER NOT NULL DEFAULT 1,
                    state_hash TEXT,
                    superseded_by TEXT,
                    expires_at TEXT,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(part_id) REFERENCES parts(part_id)
                );
                """
            )

            # Safe online migration for pre-existing SQLite DBs lacking multi-tenant or provenance columns
            for table_name in ("part_revisions", "dfm_lessons"):
                col_rows = conn.execute(f"PRAGMA table_info({table_name});").fetchall()
                existing_cols = {str(row["name"]) for row in col_rows}
                if "user_id" not in existing_cols:
                    conn.execute(
                        f"ALTER TABLE {table_name} ADD COLUMN user_id TEXT NOT NULL DEFAULT 'global';"
                    )
                if table_name == "dfm_lessons":
                    for col_name, col_ddl in _LESSON_MIGRATION_COLUMNS:
                        if col_name not in existing_cols:
                            conn.execute(
                                f"ALTER TABLE dfm_lessons ADD COLUMN {col_name} {col_ddl};"
                            )

            conn.executescript(
                """
                CREATE INDEX IF NOT EXISTS idx_revisions_part_id ON part_revisions(part_id);
                CREATE INDEX IF NOT EXISTS idx_revisions_user_id ON part_revisions(user_id);
                CREATE INDEX IF NOT EXISTS idx_lessons_part_id ON dfm_lessons(part_id);
                CREATE INDEX IF NOT EXISTS idx_lessons_material_id ON dfm_lessons(material_id);
                CREATE INDEX IF NOT EXISTS idx_lessons_user_id ON dfm_lessons(user_id);
                CREATE INDEX IF NOT EXISTS idx_lessons_state_hash ON dfm_lessons(part_id, user_id, state_hash);
                CREATE INDEX IF NOT EXISTS idx_lessons_superseded_by ON dfm_lessons(superseded_by);
                CREATE INDEX IF NOT EXISTS idx_lessons_expires_at ON dfm_lessons(expires_at);
                """
            )

    def record_part_revision(
        self,
        *,
        part_id: str,
        revision_tag: str,
        stl_path: str,
        is_watertight: bool,
        unit_system: str = "millimeters",
        volume_mm3: float = 0.0,
        flange_thickness_mm: float = 0.0,
        selected_material_id: str | None = None,
        computed_safety_factor: float | None = None,
        computed_mass_g: float | None = None,
        ecn_id: str | None = None,
        domain_category: str = "automotive_ev_bracket",
        metadata: dict[str, Any] | None = None,
        user_id: str = "global",
    ) -> dict[str, Any]:
        """Persist a PII-scrubbed, tenant-scoped `Part -> Revision -> Material` lineage node."""
        now_iso = datetime.now(UTC).isoformat()
        pseudonymized_uid = self._pseudonymize_user_id(user_id)
        scrubbed_record = self._redactor.redact_payload(
            {
                "part_id": part_id,
                "revision_tag": revision_tag,
                "stl_path": stl_path,
                "unit_system": unit_system,
                "selected_material_id": selected_material_id,
                "ecn_id": ecn_id,
                "domain_category": domain_category,
                "metadata": metadata or {},
            }
        )
        revision_uid = (
            f"{scrubbed_record['part_id']}::{scrubbed_record['revision_tag']}::{uuid.uuid4().hex[:8]}"
        )

        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO parts (part_id, domain_category, created_at, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(part_id) DO UPDATE SET
                    domain_category = excluded.domain_category,
                    updated_at = excluded.updated_at
                """,
                (
                    scrubbed_record["part_id"],
                    scrubbed_record["domain_category"],
                    now_iso,
                    now_iso,
                ),
            )
            conn.execute(
                """
                INSERT INTO part_revisions (
                    revision_uid, part_id, revision_tag, stl_path, is_watertight,
                    unit_system, volume_mm3, flange_thickness_mm, selected_material_id,
                    computed_safety_factor, computed_mass_g, ecn_id, metadata_json,
                    user_id, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    revision_uid,
                    scrubbed_record["part_id"],
                    scrubbed_record["revision_tag"],
                    scrubbed_record["stl_path"],
                    1 if is_watertight else 0,
                    scrubbed_record["unit_system"],
                    float(volume_mm3),
                    float(flange_thickness_mm),
                    scrubbed_record["selected_material_id"],
                    float(computed_safety_factor) if computed_safety_factor is not None else None,
                    float(computed_mass_g) if computed_mass_g is not None else None,
                    scrubbed_record["ecn_id"],
                    json.dumps(scrubbed_record["metadata"], separators=(",", ":"), default=str),
                    pseudonymized_uid,
                    now_iso,
                ),
            )

        result = {
            "revision_uid": revision_uid,
            "part_id": scrubbed_record["part_id"],
            "revision_tag": scrubbed_record["revision_tag"],
            "selected_material_id": scrubbed_record["selected_material_id"],
            "computed_safety_factor": computed_safety_factor,
            "computed_mass_g": computed_mass_g,
            "ecn_id": scrubbed_record["ecn_id"],
            "user_id": pseudonymized_uid,
            "created_at": now_iso,
        }
        log_structured_event(
            event_type="knowledge_fabric_revision_stored",
            message=f"Stored revision '{scrubbed_record['revision_tag']}' for part '{scrubbed_record['part_id']}'.",
            agent_name="memory_subsystem",
            payload=result,
        )
        return result

    async def async_record_dfm_lesson(
        self,
        *,
        part_id: str,
        revision_tag: str,
        lesson_summary: str,
        material_id: str | None = None,
        defect_codes: list[str] | None = None,
        payload: dict[str, Any] | None = None,
        user_id: str = "npd_engineer",
        app_name: str = "meshguard",
        source_type: str = "tool_output",
        confidence_score: float = 0.85,
        state_hash: str | None = None,
        ttl_days: int | float | None = DEFAULT_LESSON_TTL_DAYS,
        expires_at: str | None = None,
    ) -> dict[str, Any]:
        """Consolidate (`UPDATE` corroboration or `ADD` + `INVALIDATE`) a PII-scrubbed DFM lesson."""
        now_dt = datetime.now(UTC)
        now_iso = now_dt.isoformat()
        resolved_expires_at: str | None = (
            expires_at
            if expires_at is not None
            else (
                (now_dt + timedelta(days=float(ttl_days))).isoformat()
                if ttl_days is not None
                else None
            )
        )
        clean_source_type = (
            source_type if source_type in VALID_SOURCE_TYPES else "tool_output"
        )
        clamped_confidence = round(max(0.05, min(0.99, float(confidence_score))), 4)
        clean_state_hash = (
            str(state_hash).strip()
            if state_hash is not None and str(state_hash).strip()
            else None
        )

        pseudonymized_uid = self._pseudonymize_user_id(user_id)
        scrubbed = self._redactor.redact_payload(
            {
                "part_id": part_id,
                "revision_tag": revision_tag,
                "material_id": material_id,
                "defect_codes": defect_codes or [],
                "lesson_summary": lesson_summary,
                "payload": payload or {},
            }
        )

        # True Memory Consolidation — UPDATE (Corroboration) on matching active (part_id, user_id, state_hash)
        def _try_corroborate_sqlite() -> dict[str, Any] | None:
            if clean_state_hash is None:
                return None
            with self._connect() as conn:
                existing = conn.execute(
                    """
                    SELECT * FROM dfm_lessons
                    WHERE part_id = ? AND user_id = ? AND state_hash = ? AND superseded_by IS NULL
                    ORDER BY created_at DESC LIMIT 1
                    """,
                    (scrubbed["part_id"], pseudonymized_uid, clean_state_hash),
                ).fetchone()
                if existing is None:
                    return None

                prev_corrob = int(existing["corroboration_count"] or 1)
                prev_conf = (
                    float(existing["confidence_score"])
                    if existing["confidence_score"] is not None
                    else 0.85
                )
                new_corrob = prev_corrob + 1
                new_conf = round(min(0.99, prev_conf + 0.03), 4)
                refreshed_expiry = resolved_expires_at or existing["expires_at"]
                conn.execute(
                    """
                    UPDATE dfm_lessons
                    SET corroboration_count = ?, confidence_score = ?, expires_at = ?
                    WHERE lesson_id = ?
                    """,
                    (new_corrob, new_conf, refreshed_expiry, existing["lesson_id"]),
                )
                return {
                    "lesson_id": existing["lesson_id"],
                    "part_id": existing["part_id"],
                    "revision_tag": existing["revision_tag"],
                    "material_id": existing["material_id"],
                    "defect_codes": json.loads(existing["defect_codes_json"]),
                    "lesson_summary": existing["lesson_summary"],
                    "synced_to_vertex": bool(existing["synced_to_vertex"]),
                    "user_id": existing["user_id"],
                    "source_type": str(existing["source_type"] or clean_source_type),
                    "confidence_score": new_conf,
                    "corroboration_count": new_corrob,
                    "state_hash": clean_state_hash,
                    "superseded_by": None,
                    "superseded_lesson_ids": [],
                    "expires_at": refreshed_expiry,
                    "created_at": existing["created_at"],
                    "consolidation_action": "updated",
                }

        corroborated = await asyncio.to_thread(_try_corroborate_sqlite)
        if corroborated is not None:
            log_structured_event(
                event_type="knowledge_fabric_lesson_consolidated",
                message=(
                    f"Corroborated existing DFM lesson '{corroborated['lesson_id']}' for part "
                    f"'{corroborated['part_id']}' (count={corroborated['corroboration_count']}, "
                    f"confidence={corroborated['confidence_score']})."
                ),
                agent_name="memory_subsystem",
                payload=corroborated,
            )
            return corroborated

        lesson_id = f"lesson-{uuid.uuid4().hex[:12]}"
        synced_to_vertex = False

        if self._memory_bank_service is not None:
            entry = MemoryEntry(
                content=types.Content(
                    role="user",
                    parts=[types.Part.from_text(text=str(scrubbed["lesson_summary"]))],
                ),
                author="meshguard_coordinator",
                timestamp=now_iso,
                custom_metadata={
                    "part_id": str(scrubbed["part_id"]),
                    "revision_tag": str(scrubbed["revision_tag"]),
                    "material_id": str(scrubbed["material_id"] or ""),
                    "source_type": clean_source_type,
                    "confidence_score": str(clamped_confidence),
                },
            )
            max_attempts = len(_MEMORY_BANK_RETRY_DELAYS_S)
            last_exc: Exception | None = None
            for attempt in range(max_attempts):
                try:
                    await self._memory_bank_service.add_memory(
                        app_name=app_name,
                        user_id=pseudonymized_uid,
                        memories=[entry],
                        custom_metadata={"enable_consolidation": True},
                    )
                    synced_to_vertex = True
                    last_exc = None
                    break
                except Exception as exc:
                    last_exc = exc
                    if attempt < max_attempts - 1:
                        await asyncio.sleep(_MEMORY_BANK_RETRY_DELAYS_S[attempt])

            if not synced_to_vertex and last_exc is not None:
                log_structured_event(
                    event_type="vertex_memory_bank_sync_warning",
                    message=(
                        f"Vertex AI Memory Bank sync degraded after {max_attempts} attempts: "
                        f"{last_exc}"
                    ),
                    agent_name="memory_subsystem",
                    level=logging.WARNING,
                    payload={
                        "lesson_id": lesson_id,
                        "part_id": scrubbed["part_id"],
                        "user_id": pseudonymized_uid,
                        "attempts": max_attempts,
                    },
                )

        qualifies_for_invalidation = _is_qualified_resolution(
            material_id=scrubbed["material_id"],
            defect_codes=scrubbed["defect_codes"],
            payload=scrubbed["payload"],
        )

        def _write_and_invalidate_sqlite() -> list[str]:
            superseded_ids: list[str] = []
            with self._connect() as conn:
                conn.execute(
                    """
                    INSERT INTO parts (part_id, domain_category, created_at, updated_at)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(part_id) DO UPDATE SET updated_at = excluded.updated_at
                    """,
                    (scrubbed["part_id"], "automotive_ev_bracket", now_iso, now_iso),
                )
                conn.execute(
                    """
                    INSERT INTO dfm_lessons (
                        lesson_id, part_id, revision_tag, material_id,
                        defect_codes_json, lesson_summary, payload_json,
                        synced_to_vertex, user_id, source_type, confidence_score,
                        corroboration_count, state_hash, superseded_by, expires_at,
                        created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        lesson_id,
                        scrubbed["part_id"],
                        scrubbed["revision_tag"],
                        scrubbed["material_id"],
                        json.dumps(scrubbed["defect_codes"], separators=(",", ":")),
                        scrubbed["lesson_summary"],
                        json.dumps(scrubbed["payload"], separators=(",", ":"), default=str),
                        1 if synced_to_vertex else 0,
                        pseudonymized_uid,
                        clean_source_type,
                        clamped_confidence,
                        1,
                        clean_state_hash,
                        None,
                        resolved_expires_at,
                        now_iso,
                    ),
                )

                # True Memory Consolidation — INVALIDATE prior conflicting defect lessons on (part_id, material_id)
                if qualifies_for_invalidation and scrubbed["material_id"]:
                    prior_rows = conn.execute(
                        """
                        SELECT lesson_id, defect_codes_json FROM dfm_lessons
                        WHERE part_id = ?
                          AND UPPER(COALESCE(material_id, '')) = UPPER(?)
                          AND user_id = ?
                          AND superseded_by IS NULL
                          AND lesson_id != ?
                        """,
                        (
                            scrubbed["part_id"],
                            str(scrubbed["material_id"]),
                            pseudonymized_uid,
                            lesson_id,
                        ),
                    ).fetchall()
                    for prior in prior_rows:
                        try:
                            prior_codes = {
                                str(code).strip().upper()
                                for code in json.loads(prior["defect_codes_json"])
                            }
                        except Exception:
                            prior_codes = set()
                        if prior_codes & _SUPERSEDABLE_DEFECT_CODES:
                            conn.execute(
                                "UPDATE dfm_lessons SET superseded_by = ? WHERE lesson_id = ?",
                                (lesson_id, prior["lesson_id"]),
                            )
                            superseded_ids.append(str(prior["lesson_id"]))
            return superseded_ids

        superseded_lesson_ids = await asyncio.to_thread(_write_and_invalidate_sqlite)

        if superseded_lesson_ids:
            log_structured_event(
                event_type="knowledge_fabric_lessons_invalidated",
                message=(
                    f"Superseded {len(superseded_lesson_ids)} prior conflicting DFM lesson(s) "
                    f"for ({scrubbed['part_id']}, {scrubbed['material_id']}) via '{lesson_id}'."
                ),
                agent_name="memory_subsystem",
                payload={
                    "new_lesson_id": lesson_id,
                    "part_id": scrubbed["part_id"],
                    "material_id": scrubbed["material_id"],
                    "superseded_lesson_ids": superseded_lesson_ids,
                    "user_id": pseudonymized_uid,
                },
            )

        stored = {
            "lesson_id": lesson_id,
            "part_id": scrubbed["part_id"],
            "revision_tag": scrubbed["revision_tag"],
            "material_id": scrubbed["material_id"],
            "defect_codes": scrubbed["defect_codes"],
            "lesson_summary": scrubbed["lesson_summary"],
            "synced_to_vertex": synced_to_vertex,
            "user_id": pseudonymized_uid,
            "source_type": clean_source_type,
            "confidence_score": clamped_confidence,
            "corroboration_count": 1,
            "state_hash": clean_state_hash,
            "superseded_by": None,
            "superseded_lesson_ids": superseded_lesson_ids,
            "expires_at": resolved_expires_at,
            "created_at": now_iso,
            "consolidation_action": "added",
        }
        log_structured_event(
            event_type="knowledge_fabric_lesson_consolidated",
            message=f"Consolidated DFM lesson '{lesson_id}' for part '{scrubbed['part_id']}'.",
            agent_name="memory_subsystem",
            payload=stored,
        )
        return stored

    async def async_search_memory_bank(
        self,
        *,
        query: str,
        user_id: str,
        app_name: str = "meshguard",
        limit: int = 10,
    ) -> list[dict[str, Any]]:
        """Query Vertex AI Memory Bank (`search_memory`) for consolidated semantic engineering lessons."""
        if self._memory_bank_service is None or not query or not query.strip():
            return []
        search_fn = getattr(self._memory_bank_service, "search_memory", None)
        if not callable(search_fn):
            return []

        pseudonymized_uid = self._pseudonymize_user_id(user_id)
        try:
            response = await search_fn(
                app_name=app_name,
                user_id=pseudonymized_uid,
                query=query.strip(),
            )
            return _format_memory_search_response(
                response,
                redactor=self._redactor,
                limit=limit,
            )
        except Exception as exc:
            log_structured_event(
                event_type="vertex_memory_bank_search_warning",
                message=f"Vertex AI Memory Bank search degraded cleanly: {exc}",
                agent_name="memory_subsystem",
                level=logging.WARNING,
                payload={
                    "app_name": app_name,
                    "user_id": pseudonymized_uid,
                    "query": query[:120],
                },
            )
            return []

    def get_part_lineage(
        self,
        part_id: str,
        *,
        user_id: str | None = None,
        revision_limit: int = 10,
        lesson_limit: int = 20,
        include_superseded: bool = False,
        include_expired: bool = False,
    ) -> dict[str, Any]:
        """Retrieve bounded, tenant-filtered `Part -> Revisions -> DFM Lessons` relational graph."""
        bounded_rev_limit = max(1, min(int(revision_limit), 50))
        bounded_lesson_limit = max(1, min(int(lesson_limit), 50))
        pseudo_uid = self._pseudonymize_user_id(user_id) if user_id else None
        now_iso = datetime.now(UTC).isoformat()

        lesson_clauses: list[str] = ["part_id = ?"]
        lesson_params: list[Any] = [part_id]
        if pseudo_uid is not None:
            lesson_clauses.append("(user_id = ? OR user_id = 'global')")
            lesson_params.append(pseudo_uid)
        if not include_superseded:
            lesson_clauses.append("superseded_by IS NULL")
        if not include_expired:
            lesson_clauses.append("(expires_at IS NULL OR expires_at > ?)")
            lesson_params.append(now_iso)
        lesson_params.append(bounded_lesson_limit)

        with self._connect() as conn:
            part_row = conn.execute(
                "SELECT * FROM parts WHERE part_id = ?",
                (part_id,),
            ).fetchone()

            if pseudo_uid is not None:
                rev_rows = conn.execute(
                    """
                    SELECT * FROM part_revisions
                    WHERE part_id = ? AND (user_id = ? OR user_id = 'global')
                    ORDER BY created_at DESC LIMIT ?
                    """,
                    (part_id, pseudo_uid, bounded_rev_limit),
                ).fetchall()
            else:
                rev_rows = conn.execute(
                    """
                    SELECT * FROM part_revisions
                    WHERE part_id = ?
                    ORDER BY created_at DESC LIMIT ?
                    """,
                    (part_id, bounded_rev_limit),
                ).fetchall()

            lesson_sql = (
                f"SELECT * FROM dfm_lessons WHERE {' AND '.join(lesson_clauses)} "
                "ORDER BY created_at DESC LIMIT ?"
            )
            lesson_rows = conn.execute(lesson_sql, tuple(lesson_params)).fetchall()

        revisions = [
            {
                "revision_uid": row["revision_uid"],
                "part_id": row["part_id"],
                "revision_tag": row["revision_tag"],
                "stl_path": row["stl_path"],
                "is_watertight": bool(row["is_watertight"]),
                "unit_system": row["unit_system"],
                "volume_mm3": row["volume_mm3"],
                "flange_thickness_mm": row["flange_thickness_mm"],
                "selected_material_id": row["selected_material_id"],
                "computed_safety_factor": row["computed_safety_factor"],
                "computed_mass_g": row["computed_mass_g"],
                "ecn_id": row["ecn_id"],
                "metadata": json.loads(row["metadata_json"]),
                "user_id": row["user_id"],
                "created_at": row["created_at"],
            }
            for row in rev_rows
        ]
        lessons = [_row_to_lesson_dict(row) for row in lesson_rows]
        return {
            "part_id": part_id,
            "exists": part_row is not None,
            "domain_category": part_row["domain_category"] if part_row else None,
            "revisions": revisions,
            "dfm_lessons": lessons,
        }

    def query_lessons(
        self,
        *,
        part_id: str | None = None,
        material_id: str | None = None,
        user_id: str | None = None,
        include_superseded: bool = False,
        include_expired: bool = False,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        """Query consolidated DFM lessons filtered by part ID, material ID, lifecycle, and tenant user ID."""
        clauses: list[str] = []
        params: list[Any] = []
        if part_id:
            clauses.append("part_id = ?")
            params.append(part_id)
        if material_id:
            clauses.append("UPPER(COALESCE(material_id, '')) = UPPER(?)")
            params.append(material_id)
        if user_id:
            pseudo_uid = self._pseudonymize_user_id(user_id)
            clauses.append("(user_id = ? OR user_id = 'global')")
            params.append(pseudo_uid)
        if not include_superseded:
            clauses.append("superseded_by IS NULL")
        if not include_expired:
            clauses.append("(expires_at IS NULL OR expires_at > ?)")
            params.append(datetime.now(UTC).isoformat())

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"SELECT * FROM dfm_lessons {where_sql} ORDER BY created_at DESC LIMIT ?"
        params.append(max(1, min(int(limit), 100)))

        with self._connect() as conn:
            rows = conn.execute(sql, tuple(params)).fetchall()

        return [_row_to_lesson_dict(row) for row in rows]

    def search_lessons_ranked(
        self,
        *,
        query: str,
        part_id: str | None = None,
        material_id: str | None = None,
        user_id: str | None = None,
        include_superseded: bool = False,
        limit: int = 10,
    ) -> list[dict[str, Any]]:
        """Rank active non-expired DFM lessons by blended relevance (0.50), recency (0.25), and importance (0.25).

        Automatically widens to cross-part similarity recall when `part_id` has no exact active
        hits (or no exact hits overlapping the query), while strictly preserving tenant isolation.
        """
        now_dt = datetime.now(UTC)
        now_iso = now_dt.isoformat()
        bounded_limit = max(1, min(int(limit), 100))

        base_clauses: list[str] = ["(expires_at IS NULL OR expires_at > ?)"]
        base_params: list[Any] = [now_iso]
        if not include_superseded:
            base_clauses.append("superseded_by IS NULL")
        if material_id:
            base_clauses.append("UPPER(COALESCE(material_id, '')) = UPPER(?)")
            base_params.append(material_id)
        if user_id:
            pseudo_uid = self._pseudonymize_user_id(user_id)
            base_clauses.append("(user_id = ? OR user_id = 'global')")
            base_params.append(pseudo_uid)

        q_tokens = _tokenize_for_search(query)
        if not q_tokens:
            q_tokens = _tokenize_for_search(
                f"{part_id or ''} {material_id or ''}".strip()
            )

        def _fetch_rows(exact_part_id: str | None) -> list[sqlite3.Row]:
            clauses = list(base_clauses)
            params = list(base_params)
            if exact_part_id:
                clauses.append("part_id = ?")
                params.append(exact_part_id)
            sql = f"SELECT * FROM dfm_lessons WHERE {' AND '.join(clauses)} ORDER BY created_at DESC LIMIT 250"
            with self._connect() as conn:
                return conn.execute(sql, tuple(params)).fetchall()

        def _score_row(row: sqlite3.Row) -> dict[str, Any]:
            lesson = _row_to_lesson_dict(row)
            doc_text = " ".join(
                [
                    str(lesson["part_id"] or ""),
                    str(lesson["revision_tag"] or ""),
                    str(lesson["material_id"] or ""),
                    " ".join(str(c) for c in (lesson["defect_codes"] or [])),
                    str(lesson["lesson_summary"] or ""),
                ]
            )
            doc_tokens = _tokenize_for_search(doc_text)
            if q_tokens:
                raw_overlap = len(q_tokens & doc_tokens) / len(q_tokens)
            else:
                raw_overlap = 1.0 if (part_id and lesson["part_id"] == part_id) else 0.0

            exact_part_match = bool(part_id and lesson["part_id"] == part_id)
            if exact_part_match and raw_overlap > 0.0:
                token_overlap_relevance = min(1.0, raw_overlap + 0.10)
            elif exact_part_match and not q_tokens:
                token_overlap_relevance = 1.0
            else:
                token_overlap_relevance = max(0.0, min(1.0, raw_overlap))

            created_dt = _parse_iso_utc(lesson["created_at"])
            if created_dt is not None:
                age_days = max(0.0, (now_dt - created_dt).total_seconds() / 86400.0)
                recency_decay = math.exp(-math.log(2.0) * age_days / 30.0)
            else:
                recency_decay = 0.5

            base_conf = max(0.0, min(1.0, float(lesson["confidence_score"])))
            corrob_count = max(1, int(lesson["corroboration_count"]))
            corrob_bonus = min(0.10, math.log1p(corrob_count - 1) * 0.05)
            source_weight = _SOURCE_IMPORTANCE_WEIGHTS.get(lesson["source_type"], 0.90)
            confidence_importance = max(0.0, min(1.0, base_conf * source_weight + corrob_bonus))

            blended_score = round(
                0.50 * token_overlap_relevance
                + 0.25 * recency_decay
                + 0.25 * confidence_importance,
                6,
            )
            lesson["retrieval_score"] = blended_score
            lesson["score_breakdown"] = {
                "relevance": round(token_overlap_relevance, 4),
                "recency": round(recency_decay, 4),
                "importance": round(confidence_importance, 4),
            }
            lesson["cross_part_match"] = bool(part_id is not None and lesson["part_id"] != part_id)
            return lesson

        rows = _fetch_rows(part_id)
        scored = [_score_row(r) for r in rows]

        # Cross-part similarity fallback when `part_id` has 0 exact hits or 0 query-overlapping exact hits
        needs_cross_part = part_id is not None and (
            not scored
            or (
                bool(q_tokens)
                and all(item["score_breakdown"]["relevance"] <= 0.0 for item in scored)
            )
        )
        if needs_cross_part:
            all_rows = _fetch_rows(None)
            scored = [_score_row(r) for r in all_rows]

        scored.sort(
            key=lambda item: (item["retrieval_score"], str(item["created_at"])),
            reverse=True,
        )
        return scored[:bounded_limit]

    def purge_expired_lessons(self, *, as_of: datetime | None = None) -> int:
        """Delete DFM lessons whose `expires_at` TTL timestamp has elapsed."""
        cutoff_dt = as_of.astimezone(UTC) if as_of is not None else datetime.now(UTC)
        cutoff_iso = cutoff_dt.isoformat()
        with self._connect() as conn:
            cursor = conn.execute(
                "DELETE FROM dfm_lessons WHERE expires_at IS NOT NULL AND expires_at <= ?",
                (cutoff_iso,),
            )
            deleted_count = int(cursor.rowcount or 0)

        log_structured_event(
            event_type="expired_lessons_purged",
            message=f"Purged {deleted_count} expired DFM lesson(s) with expires_at <= '{cutoff_iso}'.",
            agent_name="memory_subsystem",
            payload={
                "deleted_lessons": deleted_count,
                "cutoff_utc": cutoff_iso,
            },
        )
        return deleted_count

    def delete_user_memories(self, user_id: str) -> dict[str, int]:
        """Right-to-erasure deletion of tenant-owned `dfm_lessons` and `part_revisions` rows."""
        pseudonymized_uid = self._pseudonymize_user_id(user_id)
        if pseudonymized_uid == "global":
            summary = {
                "deleted_lessons": 0,
                "deleted_revisions": 0,
                "total_deleted": 0,
            }
            log_structured_event(
                event_type="user_memories_erased",
                message="Skipped right-to-erasure deletion for shared 'global' scope.",
                agent_name="memory_subsystem",
                level=logging.WARNING,
                payload={"user_id": "global", **summary},
            )
            return summary

        with self._connect() as conn:
            lessons_cur = conn.execute(
                "DELETE FROM dfm_lessons WHERE user_id = ?",
                (pseudonymized_uid,),
            )
            revisions_cur = conn.execute(
                "DELETE FROM part_revisions WHERE user_id = ?",
                (pseudonymized_uid,),
            )
            deleted_lessons = int(lessons_cur.rowcount or 0)
            deleted_revisions = int(revisions_cur.rowcount or 0)

        summary = {
            "deleted_lessons": deleted_lessons,
            "deleted_revisions": deleted_revisions,
            "total_deleted": deleted_lessons + deleted_revisions,
        }
        log_structured_event(
            event_type="user_memories_erased",
            message=(
                f"Erased {deleted_lessons} DFM lesson(s) and {deleted_revisions} part revision(s) "
                f"for pseudonymized user '{pseudonymized_uid}'."
            ),
            agent_name="memory_subsystem",
            payload={"user_id": pseudonymized_uid, **summary},
        )
        return summary


def get_knowledge_fabric(
    db_path: Path | str | None = None,
) -> PartRevisionKnowledgeFabric:
    """Return a cached `PartRevisionKnowledgeFabric` per resolved SQLite path and Memory Bank config."""
    settings = get_settings()
    resolved = (
        Path(db_path).resolve()
        if db_path is not None
        else settings.resolved_knowledge_db_path.resolve()
    )
    cache_key = (
        resolved,
        settings.memory_bank_id.strip(),
        _resolve_regional_memory_bank_location(),
    )
    with _FABRIC_CACHE_LOCK:
        cached = _FABRIC_CACHE.get(cache_key)
        if cached is None or not resolved.exists():
            cached = PartRevisionKnowledgeFabric(db_path=resolved)
            _FABRIC_CACHE[cache_key] = cached
        return cached


def clear_knowledge_fabric_cache() -> None:
    """Clear cached `PartRevisionKnowledgeFabric` instances (useful in tests)."""
    with _FABRIC_CACHE_LOCK:
        _FABRIC_CACHE.clear()


def _extract_tool_context_user_id(tool_context: ToolContext | None) -> str | None:
    """Extract authenticated caller `user_id` from an ADK `ToolContext` if available."""
    if tool_context is None:
        return None
    raw_uid = getattr(tool_context, "user_id", None)
    if not raw_uid:
        session = getattr(tool_context, "session", None)
        raw_uid = getattr(session, "user_id", None) if session is not None else None
    if isinstance(raw_uid, str) and raw_uid.strip():
        return raw_uid.strip()
    return None


def recall_part_dfm_history(
    part_id: Annotated[
        str,
        Field(
            min_length=2,
            max_length=64,
            description="Canonical automotive NPD part identifier (e.g., 'EV-BRKT-402').",
        ),
    ] = "EV-BRKT-402",
    material_id: Annotated[
        str | None,
        Field(
            max_length=32,
            description="Optional material filter (e.g., '6061-T6' or 'PA66-GF30').",
        ),
    ] = None,
    limit: Annotated[
        int,
        Field(
            ge=1,
            le=50,
            description="Maximum number of consolidated DFM lesson entries to return (1..50).",
        ),
    ] = 10,
    query: Annotated[
        str | None,
        Field(
            max_length=256,
            description=(
                "Optional keyword/semantic DFM query for ranked relevance, recency, and "
                "confidence recall across active lessons."
            ),
        ),
    ] = None,
    tool_context: ToolContext | None = None,
) -> dict[str, Any]:
    """Retrieve persistent CAD revision lineage and consolidated DFM lessons from the Knowledge Fabric.

    Connects to the cached SQLite Knowledge Fabric and Vertex AI Memory Bank (`search_memory`)
    to recall prior scale anomalies, topology repairs, qualified safety factors, and DFM
    disqualifications across conversational sessions before recommending a material or ECN release.
    Automatically falls back to blended relevance/recency/confidence ranked search when `part_id`
    has no exact lessons or when `query` is provided.

    Args:
        part_id: Canonical automotive NPD part identifier (e.g., 'EV-BRKT-402').
        material_id: Optional material filter (e.g., '6061-T6' or 'PA66-GF30').
        limit: Maximum number of consolidated DFM lesson entries to return (`1 <= limit <= 50`).
        query: Optional keyword/semantic DFM search query for ranked cross-part retrieval.
        tool_context: Optional ADK `ToolContext` supplying tenant `user_id` and `search_memory`.

    Returns:
        Dictionary with `status="history_retrieved"`, `part_id`, `exists`, `revision_count`,
        bounded `revisions` (max 10), concise `matching_dfm_lessons` (raw session payloads
        stripped), `retrieval_mode`, and `vertex_memory_matches` — or a `GuidedErrorResponse`
        on invalid inputs or storage errors.
    """
    from meshguard.observability.tracing import get_tracer

    try:
        validated = RecallPartHistoryInput(
            part_id=part_id,
            material_id=material_id,
            limit=limit,
            query=query,
        )
    except ValidationError as exc:
        log_structured_event(
            event_type="knowledge_fabric_recall_validation_error",
            message=f"Invalid parameters supplied to recall_part_dfm_history: {exc}",
            agent_name="materials_physics_strategist",
            level=logging.WARNING,
            payload={
                "part_id": str(part_id),
                "material_id": str(material_id),
                "limit": limit,
                "query": str(query) if query is not None else None,
            },
        )
        return GuidedErrorResponse(
            status="recoverable_error",
            error_code="INVALID_HISTORY_QUERY_INPUT",
            diagnosis=(
                f"Invalid query parameters for recall_part_dfm_history: {exc.errors()[0]['msg']}. "
                "Provide an alphanumeric part_id (2-64 chars), optional material_id, limit in 1..50, "
                "and optional query up to 256 chars."
            ),
            recommended_next_tool="recall_part_dfm_history",
            suggested_parameters={
                "part_id": "EV-BRKT-402",
                "material_id": None,
                "limit": 10,
                "query": None,
            },
        ).model_dump()

    clean_part_id = validated.part_id
    clean_material_id = validated.material_id
    bounded_limit = validated.limit
    clean_query = validated.query
    caller_user_id = _extract_tool_context_user_id(tool_context)

    try:
        with get_tracer("meshguard.memory").start_as_current_span(
            "tool.recall_part_dfm_history"
        ) as span:
            span.set_attribute("memory.part_id", clean_part_id)
            fabric = get_knowledge_fabric()
            lineage = fabric.get_part_lineage(
                clean_part_id,
                user_id=caller_user_id,
                revision_limit=10,
            )

            retrieval_mode = "exact_part_match"
            if clean_query:
                raw_lessons = fabric.search_lessons_ranked(
                    query=clean_query,
                    part_id=clean_part_id,
                    material_id=clean_material_id,
                    user_id=caller_user_id,
                    limit=bounded_limit,
                )
                retrieval_mode = "ranked_query_search"
            else:
                raw_lessons = fabric.query_lessons(
                    part_id=clean_part_id,
                    material_id=clean_material_id,
                    user_id=caller_user_id,
                    limit=bounded_limit,
                )
                if not raw_lessons:
                    fallback_query = (
                        f"{clean_part_id} {clean_material_id or ''}".strip()
                    )
                    ranked_fallback = fabric.search_lessons_ranked(
                        query=fallback_query,
                        part_id=None,
                        material_id=clean_material_id,
                        user_id=caller_user_id,
                        limit=bounded_limit,
                    )
                    relevant_fallback = [
                        item
                        for item in ranked_fallback
                        if item.get("score_breakdown", {}).get("relevance", 0.0) > 0.0
                        or (
                            clean_material_id is not None
                            and str(item.get("material_id") or "").upper() == clean_material_id
                        )
                    ]
                    if relevant_fallback:
                        for item in relevant_fallback:
                            item["cross_part_match"] = item["part_id"] != clean_part_id
                        raw_lessons = relevant_fallback
                        retrieval_mode = "ranked_cross_part_fallback"

            # Strip bulky raw session `payload` dicts to prevent LLM context window bloat
            concise_lessons: list[dict[str, Any]] = []
            for item in raw_lessons:
                entry: dict[str, Any] = {
                    "lesson_id": item["lesson_id"],
                    "part_id": item["part_id"],
                    "revision_tag": item["revision_tag"],
                    "material_id": item["material_id"],
                    "defect_codes": item["defect_codes"],
                    "lesson_summary": item["lesson_summary"],
                    "source_type": item["source_type"],
                    "confidence_score": item["confidence_score"],
                    "corroboration_count": item["corroboration_count"],
                    "synced_to_vertex": item["synced_to_vertex"],
                    "created_at": item["created_at"],
                }
                if "retrieval_score" in item:
                    entry["retrieval_score"] = item["retrieval_score"]
                    entry["cross_part_match"] = bool(item.get("cross_part_match", False))
                concise_lessons.append(entry)

            # Bidirectional Memory Bank read path (`tool_context.search_memory` or fabric bridge)
            vertex_memory_matches: list[dict[str, Any]] = []
            if clean_query:
                search_query = clean_query
            elif clean_material_id:
                search_query = f"part {clean_part_id} material {clean_material_id} DFM safety factor"
            else:
                search_query = f"part {clean_part_id} DFM revision history"
            redactor = get_pii_redactor()

            if tool_context is not None:
                ctx_search = getattr(tool_context, "search_memory", None)
                if callable(ctx_search):
                    try:
                        maybe_resp = ctx_search(search_query)
                        if inspect.isawaitable(maybe_resp):
                            maybe_resp = _run_coro_sync(maybe_resp)
                        vertex_memory_matches = _format_memory_search_response(
                            maybe_resp,
                            redactor=redactor,
                            limit=bounded_limit,
                        )
                    except Exception as search_exc:
                        log_structured_event(
                            event_type="tool_context_memory_search_fallback",
                            message=f"ToolContext memory search unavailable or failed: {search_exc}",
                            agent_name="materials_physics_strategist",
                            level=logging.WARNING,
                            payload={"part_id": clean_part_id},
                        )

            if not vertex_memory_matches and fabric.has_vertex_memory_bank:
                try:
                    vertex_memory_matches = _run_coro_sync(
                        fabric.async_search_memory_bank(
                            query=search_query,
                            user_id=caller_user_id or "global",
                            limit=bounded_limit,
                        )
                    )
                except Exception as bridge_exc:
                    log_structured_event(
                        event_type="vertex_memory_bank_search_warning",
                        message=f"Sync bridge to Vertex AI Memory Bank search degraded: {bridge_exc}",
                        agent_name="materials_physics_strategist",
                        level=logging.WARNING,
                        payload={"part_id": clean_part_id},
                    )

            result: dict[str, Any] = {
                "status": "history_retrieved",
                "part_id": clean_part_id,
                "material_filter": clean_material_id,
                "query": clean_query,
                "retrieval_mode": retrieval_mode,
                "exists": bool(lineage["exists"]),
                "revision_count": len(lineage["revisions"]),
                "revisions": lineage["revisions"],
                "matching_dfm_lessons": concise_lessons,
                "vertex_memory_matches": vertex_memory_matches,
            }
            span.set_attribute("memory.revision_count", len(lineage["revisions"]))
            span.set_attribute("memory.lesson_count", len(concise_lessons))
            span.set_attribute("memory.retrieval_mode", retrieval_mode)
            span.set_attribute("memory.vertex_match_count", len(vertex_memory_matches))
            log_structured_event(
                event_type="knowledge_fabric_recalled",
                message=f"Retrieved persistent DFM lineage for part '{clean_part_id}'.",
                agent_name="materials_physics_strategist",
                payload={
                    "part_id": clean_part_id,
                    "material_filter": clean_material_id,
                    "query": clean_query,
                    "retrieval_mode": retrieval_mode,
                    "revision_count": len(lineage["revisions"]),
                    "lesson_count": len(concise_lessons),
                    "vertex_match_count": len(vertex_memory_matches),
                },
            )
            return result
    except Exception as exc:
        log_structured_event(
            event_type="knowledge_fabric_recall_error",
            message=f"Failed to retrieve Knowledge Fabric history for '{clean_part_id}': {exc}",
            agent_name="materials_physics_strategist",
            level=logging.ERROR,
            payload={"part_id": clean_part_id, "error_type": type(exc).__name__},
        )
        return GuidedErrorResponse(
            status="recoverable_error",
            error_code="KNOWLEDGE_FABRIC_READ_ERROR",
            diagnosis=(
                f"Unable to read Knowledge Fabric history for part '{clean_part_id}': {exc}. "
                "Proceed with deterministic CAD pre-flight and physics tools or escalate."
            ),
            recommended_next_tool="escalate_to_human_engineer",
            suggested_parameters={},
        ).model_dump()

