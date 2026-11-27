"""Centralized typed runtime settings for MeshGuard NPD."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


def _repo_root() -> Path:
    """Resolve repository root deterministically in editable checkouts and Docker `/app`."""
    env_root = os.environ.get("MESHGUARD_REPO_ROOT", "").strip()
    if env_root:
        return Path(env_root).resolve()
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "pyproject.toml").exists() and (parent / "data").exists():
            return parent
    cwd = Path.cwd().resolve()
    if (cwd / "pyproject.toml").exists() or (cwd / "data").exists():
        return cwd
    return here.parents[3]


class MeshGuardSettings(BaseSettings):
    """Typed runtime configuration loaded from environment variables or `.env`."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Google Cloud & Vertex AI (Gemini 4 Neon/Hydrogen publisher models require location='global')
    google_genai_use_vertexai: bool = Field(default=False, alias="GOOGLE_GENAI_USE_VERTEXAI")
    google_cloud_project: str = Field(default="", alias="GOOGLE_CLOUD_PROJECT")
    google_cloud_location: str = Field(default="global", alias="GOOGLE_CLOUD_LOCATION")
    # Vertex AI Agent Engine Memory Bank requires a regional endpoint (e.g., us-central1, NOT 'global')
    memory_bank_location: str = Field(
        default="us-central1",
        alias="MESHGUARD_MEMORY_BANK_LOCATION",
    )
    secret_id_gemini_key: str = Field(
        default="meshguard-gemini-api-key",
        alias="MESHGUARD_SECRET_ID_GEMINI_KEY",
    )

    # Strategic 3-tier Gemini 4 model routing & ThinkingLevel configuration
    model_fast: str = Field(default="gemini-4-hydrogen", alias="MESHGUARD_MODEL_FAST")
    thinking_level_fast: str = Field(
        default="MEDIUM",
        alias="MESHGUARD_THINKING_LEVEL_FAST",
    )
    model_vision: str = Field(default="gemini-4-hydrogen", alias="MESHGUARD_MODEL_VISION")
    thinking_level_vision: str = Field(
        default="LOW",
        alias="MESHGUARD_THINKING_LEVEL_VISION",
    )
    model_reasoning: str = Field(default="gemini-4-neon", alias="MESHGUARD_MODEL_REASONING")
    thinking_level_reasoning: str = Field(
        default="MEDIUM",
        alias="MESHGUARD_THINKING_LEVEL_REASONING",
    )

    # Session, Memory & Artifact stores
    session_db_url: str = Field(
        default="",
        alias="MESHGUARD_SESSION_DB_URL",
    )
    db_password: str = Field(
        default="",
        alias="MESHGUARD_DB_PASSWORD",
    )
    session_ttl_hours: int = Field(
        default=168,
        ge=0,
        alias="MESHGUARD_SESSION_TTL_HOURS",
    )
    artifacts_bucket: str = Field(
        default="",
        alias="MESHGUARD_ARTIFACTS_BUCKET",
    )
    knowledge_db_path: str = Field(
        default="",
        alias="MESHGUARD_KNOWLEDGE_DB_PATH",
    )
    memory_bank_id: str = Field(default="", alias="MEMORY_BANK_ID")

    # Security & DLP
    model_armor_template: str = Field(default="", alias="MODEL_ARMOR_TEMPLATE")
    enable_cloud_dlp: bool = Field(default=False, alias="MESHGUARD_ENABLE_CLOUD_DLP")
    user_pseudonym_salt: str = Field(
        default="",
        alias="MESHGUARD_USER_PSEUDONYM_SALT",
    )

    # Observability & Tracing
    log_level: str = Field(default="INFO", alias="MESHGUARD_LOG_LEVEL")
    otel_service_name: str = Field(
        default="meshguard-npd-agent",
        alias="MESHGUARD_OTEL_SERVICE_NAME",
    )
    otel_export_cloud_trace: bool = Field(
        default=False,
        alias="MESHGUARD_OTEL_EXPORT_CLOUD_TRACE",
    )
    trace_json_path: str = Field(default="", alias="MESHGUARD_TRACE_JSON_PATH")

    # Confinement paths
    assets_dir: str = Field(default="", alias="MESHGUARD_ASSETS_DIR")
    uploads_dir: str = Field(default="", alias="MESHGUARD_UPLOADS_DIR")
    outputs_dir: str = Field(default="", alias="MESHGUARD_OUTPUTS_DIR")
    materials_db_path: str = Field(default="", alias="MESHGUARD_MATERIALS_DB_PATH")

    @property
    def repo_root(self) -> Path:
        return _repo_root()

    @property
    def resolved_assets_dir(self) -> Path:
        raw = self.assets_dir or os.environ.get("MESHGUARD_ASSETS_DIR", "")
        path = Path(raw) if raw else self.repo_root / "assets"
        return path.resolve() if path.is_absolute() else (self.repo_root / path).resolve()

    @property
    def resolved_uploads_dir(self) -> Path:
        raw = self.uploads_dir or os.environ.get("MESHGUARD_UPLOADS_DIR", "")
        if not raw:
            return self.resolved_assets_dir
        path = Path(raw)
        return path.resolve() if path.is_absolute() else (self.repo_root / path).resolve()

    @property
    def resolved_outputs_dir(self) -> Path:
        raw = self.outputs_dir or os.environ.get("MESHGUARD_OUTPUTS_DIR", "")
        path = Path(raw) if raw else self.repo_root / "outputs"
        return path.resolve() if path.is_absolute() else (self.repo_root / path).resolve()

    @property
    def resolved_materials_db_path(self) -> Path:
        raw = self.materials_db_path or os.environ.get("MESHGUARD_MATERIALS_DB_PATH", "")
        path = Path(raw) if raw else self.repo_root / "data" / "materials_knowledge_fabric.json"
        return path.resolve() if path.is_absolute() else (self.repo_root / path).resolve()

    @property
    def resolved_session_db_url(self) -> str:
        raw = self.session_db_url or os.environ.get("MESHGUARD_SESSION_DB_URL", "")
        if raw:
            return raw
        db_file = self.resolved_outputs_dir / "meshguard_sessions.db"
        db_file.parent.mkdir(parents=True, exist_ok=True)
        return f"sqlite+aiosqlite:///{db_file}"

    @property
    def resolved_knowledge_db_path(self) -> Path:
        raw = self.knowledge_db_path or os.environ.get("MESHGUARD_KNOWLEDGE_DB_PATH", "")
        path = Path(raw) if raw else self.resolved_outputs_dir / "meshguard_knowledge_fabric.db"
        resolved = path.resolve() if path.is_absolute() else (self.repo_root / path).resolve()
        resolved.parent.mkdir(parents=True, exist_ok=True)
        return resolved

    @property
    def resolved_trace_json_path(self) -> Path:
        raw = self.trace_json_path or os.environ.get("MESHGUARD_TRACE_JSON_PATH", "")
        path = Path(raw) if raw else self.resolved_outputs_dir / "otel_traces.jsonl"
        resolved = path.resolve() if path.is_absolute() else (self.repo_root / path).resolve()
        resolved.parent.mkdir(parents=True, exist_ok=True)
        return resolved


@lru_cache(maxsize=1)
def get_settings() -> MeshGuardSettings:
    """Return cached MeshGuardSettings singleton (call `get_settings.cache_clear()` in tests)."""
    return MeshGuardSettings()
