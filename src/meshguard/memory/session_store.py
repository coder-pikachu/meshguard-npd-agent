"""Persistent Session Store Factory backed by ADK `DatabaseSessionService` & `SqliteSessionService`.

Persistent Session State & Pre-Write PII Scrubbing:
- Uses ADK `DatabaseSessionService` when `sqlalchemy[asyncio]` + `greenlet` are installed
  (Cloud SQL PostgreSQL `postgresql+asyncpg://...` in production or SQLite).
- Transparently falls back to ADK's native `SqliteSessionService` (`aiosqlite` without C-extension
  `greenlet`) for local SQLite URLs (`sqlite+aiosqlite:///...` or `sqlite:///...`) in locked-down
  workstations.
- Injects `MESHGUARD_DB_PASSWORD` cleanly into passwordless Cloud SQL PostgreSQL URLs while
  always masking credentials before emitting structured observability logs.
- Wraps the underlying `BaseSessionService` in `RedactingSessionService` so every persisted
  session `state`, `event.content.parts`, tool arguments/responses, and `event.actions.state_delta`
  is PII-scrubbed prior to hitting SQLite or PostgreSQL.
"""

from __future__ import annotations

import asyncio
import time
from pathlib import Path
from typing import Any
from urllib.parse import quote_plus, unquote, urlsplit, urlunsplit

from google.adk.events import Event
from google.adk.sessions import BaseSessionService, DatabaseSessionService
from google.adk.sessions.base_session_service import GetSessionConfig, ListSessionsResponse
from google.adk.sessions.session import Session
from google.adk.sessions.sqlite_session_service import SqliteSessionService

from meshguard.config.settings import get_settings
from meshguard.observability.logging import log_structured_event
from meshguard.security.pii_redactor import PIIRedactor, get_pii_redactor


def normalize_async_db_url(raw_url: str) -> str:
    """Normalize SQLite or PostgreSQL SQLAlchemy URLs to async drivers required by ADK."""
    cleaned = raw_url.strip()
    if cleaned.startswith("sqlite:///") and not cleaned.startswith("sqlite+aiosqlite:///"):
        return cleaned.replace("sqlite:///", "sqlite+aiosqlite:///", 1)
    if cleaned.startswith("postgresql://"):
        return cleaned.replace("postgresql://", "postgresql+asyncpg://", 1)
    if cleaned.startswith("postgres://"):
        return cleaned.replace("postgres://", "postgresql+asyncpg://", 1)
    return cleaned


def inject_db_password(db_url: str, password: str) -> str:
    """Safely URL-quote and inject a password into passwordless PostgreSQL URLs.

    Supports standard TCP URLs (`postgresql+asyncpg://user:@host:5432/db`,
    `postgresql+asyncpg://user@host/db`) as well as Cloud SQL Unix-socket URLs
    (`postgresql+asyncpg://user:/db?host=/cloudsql/...` and
    `postgresql+asyncpg://user:@/db?host=/cloudsql/...`). Existing non-empty
    passwords are never overwritten.
    """
    if not password or not db_url:
        return db_url
    parsed = urlsplit(db_url)
    if "postgres" not in parsed.scheme.lower():
        return db_url

    encoded_password = quote_plus(password)
    netloc = parsed.netloc

    if "@" in netloc:
        userinfo, hostport = netloc.rsplit("@", 1)
        if ":" in userinfo:
            user, existing_password = userinfo.split(":", 1)
            if existing_password:
                return db_url
            new_netloc = f"{user}:{encoded_password}@{hostport}"
        else:
            if not userinfo:
                return db_url
            new_netloc = f"{userinfo}:{encoded_password}@{hostport}"
        return urlunsplit((parsed.scheme, new_netloc, parsed.path, parsed.query, parsed.fragment))

    # Cloud SQL Unix-socket shorthand without '@' (e.g., postgresql+asyncpg://user:/db?host=/cloudsql/...)
    if netloc.endswith(":"):
        user = netloc[:-1]
        if user:
            new_netloc = f"{user}:{encoded_password}@"
            return urlunsplit(
                (parsed.scheme, new_netloc, parsed.path, parsed.query, parsed.fragment)
            )

    return db_url


def extract_sqlite_file_path(db_url: str) -> str:
    """Extract filesystem path from `sqlite+aiosqlite:///...` or `sqlite:///...` URLs."""
    for prefix in ("sqlite+aiosqlite:///", "sqlite:///"):
        if db_url.startswith(prefix):
            raw_path = unquote(db_url[len(prefix) :])
            if raw_path == ":memory:":
                return ":memory:"
            # Preserve leading `/` on POSIX absolute paths (`sqlite+aiosqlite:////abs/path.db`)
            path_obj = Path(raw_path)
            path_obj.parent.mkdir(parents=True, exist_ok=True)
            return str(path_obj)
    return db_url


def mask_db_url_credentials(db_url: str) -> str:
    """Mask embedded database credentials prior to emitting structured observability logs."""
    try:
        parsed = urlsplit(db_url)
        if "@" in parsed.netloc:
            userinfo, hostport = parsed.netloc.rsplit("@", 1)
            if ":" in userinfo:
                user, existing_password = userinfo.split(":", 1)
                if existing_password:
                    masked_netloc = f"{user or 'user'}:[REDACTED_PASSWORD]@{hostport}"
                    return urlunsplit(
                        (parsed.scheme, masked_netloc, parsed.path, parsed.query, parsed.fragment)
                    )
    except Exception:
        return "[MASKED_DB_URL]"
    return db_url


class RedactingSessionService(BaseSessionService):
    """Delegating ADK `BaseSessionService` that scrubs PII prior to database persistence."""

    def __init__(
        self,
        inner_service: BaseSessionService,
        redactor: PIIRedactor | None = None,
    ) -> None:
        self._inner = inner_service
        self._redactor = redactor or get_pii_redactor()

    @property
    def inner_service(self) -> BaseSessionService:
        """Expose wrapped session service backend for diagnostics and tests."""
        return self._inner

    def _scrub_event(self, event: Event) -> Event:
        """Return a deep copy of `event` with PII scrubbed from text, tool payloads, and state delta."""
        copied = event.model_copy(deep=True)

        content = getattr(copied, "content", None)
        parts = getattr(content, "parts", None) if content is not None else None
        if parts:
            for part in parts:
                part_text = getattr(part, "text", None)
                if isinstance(part_text, str) and part_text:
                    part.text = self._redactor.redact_text(part_text)

                fn_call = getattr(part, "function_call", None)
                if fn_call is not None and isinstance(getattr(fn_call, "args", None), dict):
                    fn_call.args = self._redactor.redact_payload(fn_call.args)

                fn_resp = getattr(part, "function_response", None)
                if fn_resp is not None:
                    if isinstance(getattr(fn_resp, "response", None), dict):
                        fn_resp.response = self._redactor.redact_payload(fn_resp.response)
                    sub_parts = getattr(fn_resp, "parts", None)
                    if sub_parts:
                        for sub_part in sub_parts:
                            sub_text = getattr(sub_part, "text", None)
                            if isinstance(sub_text, str) and sub_text:
                                sub_part.text = self._redactor.redact_text(sub_text)

        actions = getattr(copied, "actions", None)
        if actions is not None and isinstance(getattr(actions, "state_delta", None), dict):
            if actions.state_delta:
                actions.state_delta = self._redactor.redact_payload(actions.state_delta)

        err_msg = getattr(copied, "error_message", None)
        if isinstance(err_msg, str) and err_msg:
            copied.error_message = self._redactor.redact_text(err_msg)

        custom_meta = getattr(copied, "custom_metadata", None)
        if isinstance(custom_meta, dict) and custom_meta:
            copied.custom_metadata = self._redactor.redact_payload(custom_meta)

        return copied

    async def create_session(
        self,
        *,
        app_name: str,
        user_id: str,
        state: dict[str, Any] | None = None,
        session_id: str | None = None,
    ) -> Session:
        scrubbed_state = self._redactor.redact_payload(state) if state is not None else None
        return await self._inner.create_session(
            app_name=app_name,
            user_id=user_id,
            state=scrubbed_state,
            session_id=session_id,
        )

    async def get_session(
        self,
        *,
        app_name: str,
        user_id: str,
        session_id: str,
        config: GetSessionConfig | None = None,
    ) -> Session | None:
        return await self._inner.get_session(
            app_name=app_name,
            user_id=user_id,
            session_id=session_id,
            config=config,
        )

    async def list_sessions(
        self,
        *,
        app_name: str,
        user_id: str | None = None,
    ) -> ListSessionsResponse:
        return await self._inner.list_sessions(app_name=app_name, user_id=user_id)

    async def delete_session(
        self,
        *,
        app_name: str,
        user_id: str,
        session_id: str,
    ) -> None:
        await self._inner.delete_session(
            app_name=app_name,
            user_id=user_id,
            session_id=session_id,
        )

    async def append_event(self, session: Session, event: Event) -> Event:
        if getattr(event, "partial", False):
            return await self._inner.append_event(session, event)
        scrubbed_event = self._scrub_event(event)
        return await self._inner.append_event(session, scrubbed_event)

    async def append_events(self, session: Session, events: list[Event]) -> list[Event]:
        scrubbed = [
            ev if getattr(ev, "partial", False) else self._scrub_event(ev) for ev in events
        ]
        return await self._inner.append_events(session, scrubbed)

    async def get_user_state(
        self,
        *,
        app_name: str,
        user_id: str,
    ) -> dict[str, Any]:
        return await self._inner.get_user_state(app_name=app_name, user_id=user_id)

    async def flush(self) -> None:
        await self._inner.flush()

    async def flush_session(
        self,
        *,
        app_name: str,
        user_id: str,
        session_id: str,
    ) -> None:
        await self._inner.flush_session(
            app_name=app_name,
            user_id=user_id,
            session_id=session_id,
        )

    async def close(self) -> None:
        close_fn = getattr(self._inner, "close", None)
        if callable(close_fn):
            maybe_coro = close_fn()
            if asyncio.iscoroutine(maybe_coro):
                await maybe_coro


async def purge_expired_sessions(
    session_service: BaseSessionService,
    *,
    app_name: str = "meshguard",
    user_id: str | None = None,
    ttl_hours: int | None = None,
    now_ts: float | None = None,
) -> int:
    """Delete persisted sessions older than `session_ttl_hours` to enforce retention policy."""
    settings = get_settings()
    effective_ttl_hours = settings.session_ttl_hours if ttl_hours is None else int(ttl_hours)
    reference_ts = time.time() if now_ts is None else float(now_ts)
    cutoff_ts = reference_ts - (float(effective_ttl_hours) * 3600.0)

    listed = await session_service.list_sessions(app_name=app_name, user_id=user_id)
    purged_count = 0
    for session in listed.sessions:
        last_update = float(getattr(session, "last_update_time", 0.0) or 0.0)
        if last_update <= cutoff_ts:
            await session_service.delete_session(
                app_name=app_name,
                user_id=session.user_id,
                session_id=session.id,
            )
            purged_count += 1

    log_structured_event(
        event_type="expired_sessions_purged",
        message=f"Purged {purged_count} expired session(s) older than {effective_ttl_hours}h.",
        agent_name="memory_subsystem",
        payload={
            "app_name": app_name,
            "ttl_hours": effective_ttl_hours,
            "purged_count": purged_count,
        },
    )
    return purged_count


def create_session_service(db_url: str | None = None) -> BaseSessionService:
    """Create a PII-redacting persistent ADK session service (Cloud SQL Postgres or SQLite)."""
    settings = get_settings()
    resolved_url = normalize_async_db_url(db_url or settings.resolved_session_db_url)
    resolved_url = inject_db_password(resolved_url, settings.db_password)
    is_postgres = "postgres" in resolved_url.lower()

    inner_service: BaseSessionService
    backend_kind = "cloud_sql_postgres" if is_postgres else "sqlite_local"

    try:
        inner_service = DatabaseSessionService(db_url=resolved_url)
    except ImportError:
        if is_postgres:
            raise
        sqlite_path = extract_sqlite_file_path(resolved_url)
        inner_service = SqliteSessionService(db_path=sqlite_path)
        backend_kind = "sqlite_aiosqlite_native"

    service = RedactingSessionService(inner_service)

    log_structured_event(
        event_type="session_service_initialized",
        message=f"Initialized PII-redacting persistent ADK session service ({backend_kind}).",
        agent_name="memory_subsystem",
        payload={
            "backend_kind": backend_kind,
            "service_class": type(service).__name__,
            "inner_service_class": type(inner_service).__name__,
            "pii_redaction_enabled": True,
            "db_url": mask_db_url_credentials(resolved_url),
        },
    )
    return service
