"""Shared pytest fixtures isolating workspace directories, SQLite DBs, and OTel spans."""

from __future__ import annotations

from pathlib import Path

import pytest

from meshguard.config.settings import get_settings
from meshguard.observability.tracing import init_tracing


@pytest.fixture()
def isolated_workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    """Provide isolated `assets/` and `outputs/` directories and reset cached settings."""
    assets_dir = tmp_path / "assets"
    outputs_dir = tmp_path / "outputs"
    assets_dir.mkdir(parents=True, exist_ok=True)
    outputs_dir.mkdir(parents=True, exist_ok=True)

    session_db = outputs_dir / "test_sessions.db"
    knowledge_db = outputs_dir / "test_knowledge_fabric.db"
    trace_jsonl = outputs_dir / "test_traces.jsonl"

    monkeypatch.setenv("MESHGUARD_ASSETS_DIR", str(assets_dir))
    monkeypatch.setenv("MESHGUARD_OUTPUTS_DIR", str(outputs_dir))
    monkeypatch.setenv("MESHGUARD_SESSION_DB_URL", f"sqlite+aiosqlite:///{session_db}")
    monkeypatch.setenv("MESHGUARD_KNOWLEDGE_DB_PATH", str(knowledge_db))
    monkeypatch.setenv("MESHGUARD_TRACE_JSON_PATH", str(trace_jsonl))
    monkeypatch.setenv("MESHGUARD_ENABLE_CLOUD_DLP", "false")
    monkeypatch.setenv("GOOGLE_GENAI_USE_VERTEXAI", "false")
    monkeypatch.setenv("GOOGLE_CLOUD_LOCATION", "global")
    monkeypatch.setenv("MESHGUARD_MODEL_FAST", "gemini-4-hydrogen")
    monkeypatch.setenv("MESHGUARD_THINKING_LEVEL_FAST", "MEDIUM")
    monkeypatch.setenv("MESHGUARD_MODEL_VISION", "gemini-4-hydrogen")
    monkeypatch.setenv("MESHGUARD_THINKING_LEVEL_VISION", "LOW")
    monkeypatch.setenv("MESHGUARD_MODEL_REASONING", "gemini-4-neon")
    monkeypatch.setenv("MESHGUARD_THINKING_LEVEL_REASONING", "MEDIUM")
    monkeypatch.delenv("MEMORY_BANK_ID", raising=False)
    monkeypatch.delenv("MODEL_ARMOR_TEMPLATE", raising=False)

    get_settings.cache_clear()
    exporter = init_tracing(force_reinit_path=trace_jsonl)
    exporter.clear_memory_buffer()

    yield {
        "root": tmp_path,
        "assets": assets_dir,
        "outputs": outputs_dir,
        "session_db": session_db,
        "knowledge_db": knowledge_db,
        "trace_jsonl": trace_jsonl,
    }

    get_settings.cache_clear()
