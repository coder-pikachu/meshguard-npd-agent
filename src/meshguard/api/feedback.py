"""Quality Flywheel Feedback Review Queue & User Right-to-Erasure FastAPI Router.

Provides:
- `FeedbackSubmissionRequest`: Strict Pydantic v2 (`extra="forbid"`) payload contract
  with allowlisted session IDs, thumbs up/down ratings, and structured failure-mode tags.
- `FeedbackReviewStore`: SQLite WAL persistence (`outputs/meshguard_feedback_queue.db`)
  with deterministic HMAC-SHA256 `user_id` pseudonymization and active PII scrubbing
  (`get_pii_redactor().redact_text(...)`) BEFORE writing any text to SQLite.
- `POST /api/studio/feedback`: Records scrubbed Copilot response feedback for eval curation.
- `GET /api/studio/feedback`: Lists recent feedback entries with optional `rating`,
  `issue_tag`, and `limit` filters, tenant-scoped when IAP/OIDC authenticated.
- `DELETE /api/studio/memory/me`: Right-to-erasure endpoint purging caller-owned
  Knowledge Fabric lessons, part revisions, and feedback entries.
"""

from __future__ import annotations

from datetime import UTC, datetime
import json
import logging
from pathlib import Path
import sqlite3
from typing import Any, Literal
import uuid

from fastapi import APIRouter, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator

from meshguard.api.executions import _resolve_caller_scope, _resolve_caller_user_id
from meshguard.config.settings import get_settings
from meshguard.memory.knowledge_fabric import PartRevisionKnowledgeFabric
from meshguard.observability.logging import log_structured_event
from meshguard.security.pii_redactor import PIIRedactor, get_pii_redactor

FeedbackRating = Literal["up", "down"]
FeedbackIssueTag = Literal[
    "bad_plan",
    "tool_misuse",
    "hallucination",
    "dfm_error",
    "unit_anomaly",
]

FEEDBACK_QUEUE_DB_FILENAME: str = "meshguard_feedback_queue.db"


class FeedbackSubmissionRequest(BaseModel):
    """Strict Pydantic v2 contract for `POST /api/studio/feedback`."""

    model_config = ConfigDict(extra="forbid")

    session_id: str = Field(
        ...,
        min_length=1,
        max_length=128,
        pattern=r"^[A-Za-z0-9._-]{1,128}$",
        description="Allowlisted ADK session identifier.",
    )
    invocation_id: str | None = Field(
        default=None,
        max_length=128,
        description="Optional ADK invocation identifier associated with the response.",
    )
    trace_id: str | None = Field(
        default=None,
        max_length=128,
        description="Optional OpenTelemetry W3C trace identifier.",
    )
    rating: FeedbackRating = Field(
        ...,
        description="Reviewer feedback polarity ('up' for helpful, 'down' for issue flag).",
    )
    issue_tags: list[FeedbackIssueTag] = Field(
        default_factory=list,
        description="Optional structured failure-mode tags for eval review triage.",
    )
    comment: str = Field(
        default="",
        max_length=1000,
        description="Optional free-text engineer note (scrubbed for PII before storage).",
    )
    prompt_excerpt: str = Field(
        default="",
        max_length=500,
        description="Optional excerpt of the triggering engineering prompt (PII-scrubbed).",
    )
    response_excerpt: str = Field(
        default="",
        max_length=1000,
        description="Optional excerpt of the Copilot response being rated (PII-scrubbed).",
    )

    @field_validator("session_id")
    @classmethod
    def _reject_traversal_session_id(cls, value: str) -> str:
        if ".." in value:
            raise ValueError("session_id must not contain '..' traversal sequences.")
        return value

    @field_validator("invocation_id", "trace_id", mode="before")
    @classmethod
    def _normalize_optional_id(cls, value: Any) -> Any:
        if value is None:
            return None
        if isinstance(value, str):
            cleaned = value.strip()
            return cleaned or None
        return value

    @field_validator("issue_tags")
    @classmethod
    def _deduplicate_issue_tags(cls, tags: list[FeedbackIssueTag]) -> list[FeedbackIssueTag]:
        seen: set[str] = set()
        deduped: list[FeedbackIssueTag] = []
        for tag in tags:
            if tag not in seen:
                seen.add(tag)
                deduped.append(tag)
        return deduped


def _row_to_feedback_entry(row: sqlite3.Row) -> dict[str, Any]:
    """Normalize a SQLite `feedback_entries` row into a JSON-serializable dictionary."""
    try:
        raw_tags = json.loads(row["issue_tags_json"])
        tags = [str(item) for item in raw_tags] if isinstance(raw_tags, list) else []
    except Exception:
        tags = []
    return {
        "feedback_id": str(row["feedback_id"]),
        "user_id": str(row["user_id"]),
        "session_id": str(row["session_id"]),
        "invocation_id": row["invocation_id"],
        "trace_id": row["trace_id"],
        "rating": str(row["rating"]),
        "issue_tags": tags,
        "comment": str(row["comment"] or ""),
        "prompt_excerpt": str(row["prompt_excerpt"] or ""),
        "response_excerpt": str(row["response_excerpt"] or ""),
        "promoted_to_eval": bool(row["promoted_to_eval"]),
        "created_at": str(row["created_at"]),
    }


class FeedbackReviewStore:
    """SQLite WAL store for PII-scrubbed Studio feedback and evaluation review triage."""

    def __init__(
        self,
        db_path: Path | str | None = None,
        redactor: PIIRedactor | None = None,
    ) -> None:
        settings = get_settings()
        resolved = (
            Path(db_path).resolve()
            if db_path is not None
            else (settings.resolved_outputs_dir / FEEDBACK_QUEUE_DB_FILENAME).resolve()
        )
        resolved.parent.mkdir(parents=True, exist_ok=True)
        self._db_path = resolved
        self._redactor = redactor or get_pii_redactor()
        self._ensure_schema()

    @property
    def db_path(self) -> Path:
        return self._db_path

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self._db_path), timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        return conn

    def _ensure_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS feedback_entries (
                    feedback_id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    session_id TEXT NOT NULL,
                    invocation_id TEXT,
                    trace_id TEXT,
                    rating TEXT NOT NULL,
                    issue_tags_json TEXT NOT NULL,
                    comment TEXT NOT NULL,
                    prompt_excerpt TEXT NOT NULL,
                    response_excerpt TEXT NOT NULL,
                    promoted_to_eval INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_feedback_user_id
                    ON feedback_entries(user_id);
                CREATE INDEX IF NOT EXISTS idx_feedback_rating
                    ON feedback_entries(rating);
                CREATE INDEX IF NOT EXISTS idx_feedback_session_id
                    ON feedback_entries(session_id);
                CREATE INDEX IF NOT EXISTS idx_feedback_created_at
                    ON feedback_entries(created_at DESC);
                """
            )

    def _pseudonymize_user_id(self, user_id: str | None) -> str:
        raw = (user_id or "").strip()
        if not raw or raw.lower() == "global":
            return "global"
        return self._redactor.pseudonymize_user_id(raw)

    def record_feedback(
        self,
        *,
        user_id: str,
        payload: FeedbackSubmissionRequest,
    ) -> dict[str, Any]:
        """Scrub PII and persist a Studio feedback entry into SQLite WAL."""
        feedback_id = f"fb-{uuid.uuid4().hex[:12]}"
        created_at = datetime.now(UTC).isoformat()
        pseudonymized_uid = self._pseudonymize_user_id(user_id)

        # Active PII redaction BEFORE any bytes are written to SQLite
        scrubbed_comment = self._redactor.redact_text(payload.comment)
        scrubbed_prompt = self._redactor.redact_text(payload.prompt_excerpt)
        scrubbed_response = self._redactor.redact_text(payload.response_excerpt)
        scrubbed_invocation_id = (
            self._redactor.redact_text(payload.invocation_id)
            if payload.invocation_id is not None
            else None
        )
        scrubbed_trace_id = (
            self._redactor.redact_text(payload.trace_id)
            if payload.trace_id is not None
            else None
        )
        issue_tags = list(payload.issue_tags)
        issue_tags_json = json.dumps(issue_tags, separators=(",", ":"))

        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO feedback_entries (
                    feedback_id,
                    user_id,
                    session_id,
                    invocation_id,
                    trace_id,
                    rating,
                    issue_tags_json,
                    comment,
                    prompt_excerpt,
                    response_excerpt,
                    promoted_to_eval,
                    created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    feedback_id,
                    pseudonymized_uid,
                    payload.session_id,
                    scrubbed_invocation_id,
                    scrubbed_trace_id,
                    payload.rating,
                    issue_tags_json,
                    scrubbed_comment,
                    scrubbed_prompt,
                    scrubbed_response,
                    0,
                    created_at,
                ),
            )
            conn.commit()
            # Flush scrubbed WAL frames into the primary DB file while remaining in WAL mode
            conn.execute("PRAGMA wal_checkpoint(PASSIVE);")

        return {
            "feedback_id": feedback_id,
            "user_id": pseudonymized_uid,
            "session_id": payload.session_id,
            "invocation_id": scrubbed_invocation_id,
            "trace_id": scrubbed_trace_id,
            "rating": payload.rating,
            "issue_tags": issue_tags,
            "comment": scrubbed_comment,
            "prompt_excerpt": scrubbed_prompt,
            "response_excerpt": scrubbed_response,
            "promoted_to_eval": False,
            "created_at": created_at,
        }

    def list_feedback(
        self,
        *,
        user_id: str | None = None,
        rating: FeedbackRating | None = None,
        issue_tag: FeedbackIssueTag | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        """List recent feedback entries filtered by optional user scope, rating, and issue tag."""
        bounded_limit = max(1, min(int(limit), 200))
        clauses: list[str] = []
        params: list[Any] = []

        if user_id is not None:
            clauses.append("user_id = ?")
            params.append(self._pseudonymize_user_id(user_id))
        if rating is not None:
            clauses.append("rating = ?")
            params.append(rating)
        if issue_tag is not None:
            clauses.append("issue_tags_json LIKE ?")
            params.append(f'%"{issue_tag}"%')

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = (
            f"SELECT * FROM feedback_entries {where_sql} "
            "ORDER BY created_at DESC, rowid DESC LIMIT ?"
        )
        # Fetch extra rows if filtering exact JSON membership on issue_tag
        sql_limit = bounded_limit if issue_tag is None else min(bounded_limit * 4, 500)
        params.append(sql_limit)

        with self._connect() as conn:
            rows = conn.execute(sql, tuple(params)).fetchall()

        entries = [_row_to_feedback_entry(row) for row in rows]
        if issue_tag is not None:
            entries = [entry for entry in entries if issue_tag in entry["issue_tags"]]
        return entries[:bounded_limit]

    def delete_user_feedback(self, user_id: str) -> int:
        """Delete all feedback entries owned by the pseudonymized caller user ID."""
        pseudonymized_uid = self._pseudonymize_user_id(user_id)
        if pseudonymized_uid == "global":
            return 0
        with self._connect() as conn:
            cursor = conn.execute(
                "DELETE FROM feedback_entries WHERE user_id = ?",
                (pseudonymized_uid,),
            )
            deleted = int(cursor.rowcount or 0)
            conn.commit()
            conn.execute("PRAGMA wal_checkpoint(PASSIVE);")
        return deleted


feedback_router = APIRouter(tags=["MeshGuard Quality Flywheel"])
router = feedback_router


@feedback_router.post("/api/studio/feedback")
async def submit_studio_feedback(
    payload: FeedbackSubmissionRequest,
    request: Request,
    response: Response,
) -> dict[str, Any]:
    """Record a PII-scrubbed thumbs-up/down evaluation feedback item in the review queue."""
    response.headers["Cache-Control"] = "no-store, max-age=0"
    caller_uid = _resolve_caller_user_id(request)
    store = FeedbackReviewStore()
    entry = store.record_feedback(user_id=caller_uid, payload=payload)

    log_structured_event(
        event_type="studio_feedback_recorded",
        message=(
            f"Recorded Studio feedback '{entry['feedback_id']}' "
            f"(rating={entry['rating']}, tags={entry['issue_tags']})."
        ),
        agent_name="studio_server",
        payload={
            "feedback_id": entry["feedback_id"],
            "user_id": entry["user_id"],
            "session_id": entry["session_id"],
            "invocation_id": entry["invocation_id"],
            "trace_id": entry["trace_id"],
            "rating": entry["rating"],
            "issue_tags": entry["issue_tags"],
        },
    )
    return {
        "status": "recorded",
        "feedback_id": entry["feedback_id"],
        "entry": entry,
    }


@feedback_router.get("/api/studio/feedback")
async def list_studio_feedback(
    request: Request,
    response: Response,
    rating: FeedbackRating | None = Query(default=None),
    issue_tag: FeedbackIssueTag | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any]:
    """List recent feedback review queue entries, tenant-scoped when IAP/OIDC authenticated."""
    response.headers["Cache-Control"] = "no-store, max-age=0"
    caller_uid, is_authenticated = _resolve_caller_scope(request)
    store = FeedbackReviewStore()
    entries = store.list_feedback(
        user_id=caller_uid if is_authenticated else None,
        rating=rating,
        issue_tag=issue_tag,
        limit=limit,
    )
    return {
        "count": len(entries),
        "entries": entries,
        "scoped_to_caller": is_authenticated,
        "rating_filter": rating,
        "issue_tag_filter": issue_tag,
        "limit": limit,
    }


@feedback_router.delete("/api/studio/memory/me")
async def erase_my_studio_memory(
    request: Request,
    response: Response,
) -> dict[str, Any]:
    """Right-to-erasure purge of caller-owned Knowledge Fabric memories and feedback entries."""
    response.headers["Cache-Control"] = "no-store, max-age=0"
    caller_uid = _resolve_caller_user_id(request)
    pseudonymized_uid = get_pii_redactor().pseudonymize_user_id(caller_uid)

    fabric = PartRevisionKnowledgeFabric()
    memory_summary = fabric.delete_user_memories(caller_uid)

    store = FeedbackReviewStore()
    deleted_feedback = store.delete_user_feedback(caller_uid)

    deleted_lessons = int(memory_summary.get("deleted_lessons", 0))
    deleted_revisions = int(memory_summary.get("deleted_revisions", 0))

    log_structured_event(
        event_type="studio_user_memory_erased",
        message=(
            f"Completed right-to-erasure purge for caller '{pseudonymized_uid}': "
            f"{deleted_lessons} lesson(s), {deleted_revisions} revision(s), "
            f"{deleted_feedback} feedback entry(ies)."
        ),
        agent_name="studio_server",
        level=logging.INFO,
        payload={
            "user_id": pseudonymized_uid,
            "deleted_lessons": deleted_lessons,
            "deleted_revisions": deleted_revisions,
            "deleted_feedback": deleted_feedback,
        },
    )
    return {
        "status": "erased",
        "deleted_lessons": deleted_lessons,
        "deleted_revisions": deleted_revisions,
        "deleted_feedback": deleted_feedback,
    }


__all__ = [
    "FEEDBACK_QUEUE_DB_FILENAME",
    "FeedbackIssueTag",
    "FeedbackRating",
    "FeedbackReviewStore",
    "FeedbackSubmissionRequest",
    "feedback_router",
    "router",
]
