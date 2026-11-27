"""Unit tests for EventsCompactionConfig, DatabaseSessionService, KnowledgeFabric, and Async Memory Consolidation."""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from google.adk.apps.llm_event_summarizer import LlmEventSummarizer

from meshguard.agent import create_meshguard_app
from meshguard.config import TieredGemini
from meshguard.memory import (
    PartRevisionKnowledgeFabric,
    after_agent_consolidation_callback,
    create_session_service,
    flush_pending_memory_tasks,
    get_pending_memory_task_count,
    mask_db_url_credentials,
    normalize_async_db_url,
)
from meshguard.memory import async_consolidation as async_mod
from meshguard.observability.tracing import get_local_span_exporter, get_tracer


def test_events_compaction_config_uses_fast_tier_summarizer(
    isolated_workspace: dict[str, Path],
) -> None:
    from meshguard.memory.compaction import EngineeringEventSummarizer

    mesh_app = create_meshguard_app()
    compaction = mesh_app.events_compaction_config
    assert compaction is not None
    assert compaction.compaction_interval == 3
    assert compaction.overlap_size == 1
    assert compaction.token_threshold == 12000
    assert compaction.event_retention_size == 2
    assert isinstance(compaction.summarizer, LlmEventSummarizer)
    assert isinstance(compaction.summarizer, EngineeringEventSummarizer)
    assert isinstance(compaction.summarizer._llm, TieredGemini)
    assert compaction.summarizer._llm.model == "gemini-4-hydrogen"
    assert compaction.summarizer._llm.thinking_level == "LOW"
    assert mesh_app.context_cache_config is not None
    assert mesh_app.resumability_config is not None
    assert mesh_app.resumability_config.is_resumable is True


def test_db_url_normalization_and_credential_masking() -> None:
    assert normalize_async_db_url("sqlite:///tmp/mesh.db") == "sqlite+aiosqlite:///tmp/mesh.db"
    assert (
        normalize_async_db_url("postgresql://npd:s3cr3t@10.0.0.5:5432/meshguard")
        == "postgresql+asyncpg://npd:s3cr3t@10.0.0.5:5432/meshguard"
    )
    masked = mask_db_url_credentials("postgresql+asyncpg://npd:s3cr3t@10.0.0.5:5432/meshguard")
    assert "s3cr3t" not in masked
    assert "[REDACTED_PASSWORD]" in masked


@pytest.mark.asyncio
async def test_database_session_service_persists_session_state(
    isolated_workspace: dict[str, Path],
) -> None:
    service = create_session_service()
    try:
        created = await service.create_session(
            app_name="meshguard",
            user_id="lead_engineer_01",
            state={
                "part_id": "EV-BRKT-402",
                "target_revision": "Rev_B",
                "selected_material": "6061-T6",
            },
        )
        fetched = await service.get_session(
            app_name="meshguard",
            user_id="lead_engineer_01",
            session_id=created.id,
        )
        assert fetched is not None
        assert fetched.id == created.id
        assert fetched.state["part_id"] == "EV-BRKT-402"
        assert fetched.state["selected_material"] == "6061-T6"
        assert isolated_workspace["session_db"].exists()
    finally:
        close_fn = getattr(service, "close", None)
        if callable(close_fn):
            maybe_coro = close_fn()
            if asyncio.iscoroutine(maybe_coro):
                await maybe_coro


@pytest.mark.asyncio
async def test_knowledge_fabric_scrubs_pii_and_syncs_vertex_memory_bank(
    isolated_workspace: dict[str, Path],
) -> None:
    recorded_vertex_entries: list[dict[str, Any]] = []

    class FakeVertexMemoryBank:
        async def add_memory(
            self,
            *,
            app_name: str,
            user_id: str,
            memories: list[Any],
            custom_metadata: dict[str, object] | None = None,
        ) -> None:
            recorded_vertex_entries.append(
                {
                    "app_name": app_name,
                    "user_id": user_id,
                    "memories": list(memories),
                    "custom_metadata": custom_metadata,
                }
            )

    fabric = PartRevisionKnowledgeFabric(
        db_path=isolated_workspace["knowledge_db"],
        memory_bank_service=FakeVertexMemoryBank(),
    )
    assert fabric.has_vertex_memory_bank is True

    fabric.record_part_revision(
        part_id="EV-BRKT-402",
        revision_tag="Rev_B",
        stl_path="outputs/bracket_repaired_mm.stl",
        is_watertight=True,
        unit_system="millimeters",
        volume_mm3=43850.0,
        flange_thickness_mm=4.0,
        selected_material_id="6061-T6",
        computed_safety_factor=2.47,
        computed_mass_g=118.4,
        ecn_id="ECN-EV-BRKT-402-Rev_B",
        metadata={
            "reviewer_contact": "jane.doe@automaker-ev.com",
            "test_mule_vin": "1HGCM82633A004352",
            "supplier_contract": "SUP-CNTR-88412-AL",
        },
    )

    lesson = await fabric.async_record_dfm_lesson(
        part_id="EV-BRKT-402",
        revision_tag="Rev_B",
        material_id="6061-T6",
        defect_codes=["UNIT_SCALE_INCH_ANOMALY", "NON_WATERTIGHT_MESH"],
        lesson_summary=(
            "Normalized 25.4x inch mesh for VIN 1HGCM82633A004352 under contract "
            "SUP-CNTR-88412-AL approved by jane.doe@automaker-ev.com (+1-313-555-0199)."
        ),
        payload={"reviewer_phone": "+1-313-555-0199"},
        user_id="jane.doe@automaker-ev.com",
    )

    assert lesson["synced_to_vertex"] is True
    assert len(recorded_vertex_entries) == 1
    vertex_text = recorded_vertex_entries[0]["memories"][0].content.parts[0].text
    assert "jane.doe@automaker-ev.com" not in vertex_text
    assert "1HGCM82633A004352" not in vertex_text
    assert "SUP-CNTR-88412-AL" not in vertex_text
    assert "[REDACTED_EMAIL]" in vertex_text
    assert "[REDACTED_VIN]" in vertex_text
    assert "[REDACTED_CONTRACT_ID]" in vertex_text

    lineage = fabric.get_part_lineage("EV-BRKT-402")
    assert lineage["exists"] is True
    assert len(lineage["revisions"]) == 1
    assert lineage["revisions"][0]["selected_material_id"] == "6061-T6"
    assert lineage["revisions"][0]["metadata"]["reviewer_contact"] == "[REDACTED_EMAIL]"
    assert lineage["revisions"][0]["metadata"]["test_mule_vin"] == "[REDACTED_VIN]"

    lessons = fabric.query_lessons(part_id="EV-BRKT-402", material_id="6061-T6")
    assert len(lessons) == 1
    assert "NON_WATERTIGHT_MESH" in lessons[0]["defect_codes"]

    raw_sqlite_bytes = isolated_workspace["knowledge_db"].read_bytes()
    assert b"jane.doe@automaker-ev.com" not in raw_sqlite_bytes
    assert b"1HGCM82633A004352" not in raw_sqlite_bytes
    assert b"313-555-0199" not in raw_sqlite_bytes


@pytest.mark.asyncio
async def test_after_agent_consolidation_runs_non_blocking_background_task_with_linked_span(
    isolated_workspace: dict[str, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    exporter = get_local_span_exporter()
    exporter.clear_memory_buffer()

    original_consolidate = async_mod._consolidate_in_background
    gate = asyncio.Event()

    async def delayed_consolidate(**kwargs: Any) -> dict[str, Any]:
        await gate.wait()
        return await original_consolidate(**kwargs)

    monkeypatch.setattr(async_mod, "_consolidate_in_background", delayed_consolidate)

    tracer = get_tracer("test.coordinator")
    with tracer.start_as_current_span("agent.meshguard_coordinator") as parent_span:
        parent_span_id = f"{parent_span.get_span_context().span_id:016x}"
        parent_trace_id = f"{parent_span.get_span_context().trace_id:032x}"

        callback_ctx = SimpleNamespace(
            agent_name="meshguard_coordinator",
            user_id="npd_engineer",
            state={
                "latest_geometry_report": {
                    "part_id": "EV-BRKT-402",
                    "error_code": "UNIT_SCALE_INCH_ANOMALY",
                    "secondary_error_codes": ["NON_WATERTIGHT_MESH"],
                },
                "latest_repair_report": {
                    "repaired_stl_path": "outputs/bracket_repaired_mm.stl",
                    "applied_scale_factor": 25.4,
                    "before_watertight": False,
                    "after_watertight": True,
                    "repaired_volume_mm3": 43850.0,
                    "effective_flange_thickness_mm": 4.0,
                },
                "latest_physics_evaluation": {
                    "applied_load_n": 450.0,
                    "operating_temp_c": 110.0,
                    "recommended_material_id": "6061-T6",
                    "qualified_material_ids": ["6061-T6"],
                    "candidates": [
                        {
                            "material_id": "6061-T6",
                            "computed_safety_factor": 2.47,
                            "computed_mass_g": 118.4,
                            "overall_qualified": True,
                        }
                    ],
                },
            },
        )

        # Callback must return immediately without awaiting background completion
        cb_result = await after_agent_consolidation_callback(callback_ctx)  # type: ignore[arg-type]
        assert cb_result is None
        assert get_pending_memory_task_count() == 1

        # Release the background task and flush cleanly
        gate.set()
        completed = await flush_pending_memory_tasks()

    assert get_pending_memory_task_count() == 0
    assert len(completed) == 1
    assert completed[0]["revision"]["part_id"] == "EV-BRKT-402"

    spans = exporter.recorded_spans
    consolidation_spans = [s for s in spans if s["name"] == "memory.async_consolidation"]
    assert len(consolidation_spans) == 1
    assert consolidation_spans[0]["trace_id"] == parent_trace_id
    assert consolidation_spans[0]["parent_span_id"] == parent_span_id


@pytest.mark.asyncio
async def test_active_knowledge_fabric_retrieval_tool_and_runner_session_wiring(
    isolated_workspace: dict[str, Path],
) -> None:
    """Verify active retrieval tool (`recall_part_dfm_history`) & `create_meshguard_runner`."""
    import meshguard
    from meshguard.agent import create_meshguard_runner
    from meshguard.agents.materials_physics_strategist import build_materials_physics_strategist
    from meshguard.memory import recall_part_dfm_history

    assert hasattr(meshguard, "agent")
    strategist = build_materials_physics_strategist()
    tool_names = [getattr(t, "__name__", getattr(t, "name", "")) for t in strategist.tools]
    assert "recall_part_dfm_history" in tool_names

    # Consolidate a turn using `latest_repaired_geometry` key directly from Tool 2
    cb_ctx = SimpleNamespace(
        agent_name="meshguard_coordinator",
        user_id="dre_reviewer",
        state={
            "latest_repaired_geometry": {
                "repaired_stl_path": "outputs/bracket_repaired_mm.stl",
                "applied_scale_factor": 25.4,
                "before_watertight": False,
                "after_watertight": True,
                "repaired_volume_mm3": 37856.48,
                "effective_flange_thickness_mm": 4.064,
            },
            "latest_ecn_release": {
                "ecn_id": "ECN-EV-BRKT-402-Rev_B",
                "part_id": "EV-BRKT-402",
                "target_revision": "Rev_B",
                "selected_material_id": "6061-T6",
                "verified_safety_factor": 2.269,
                "verified_mass_g": 102.21,
                "engineer_signoff_note": "Contact lead@auto.example.com",
            },
        },
    )
    await after_agent_consolidation_callback(cb_ctx)  # type: ignore[arg-type]
    await flush_pending_memory_tasks()

    recalled = recall_part_dfm_history(part_id="EV-BRKT-402", material_id="6061-T6")
    assert recalled["status"] == "history_retrieved"
    assert recalled["exists"] is True
    assert recalled["revision_count"] == 1
    assert len(recalled["matching_dfm_lessons"]) == 1
    assert "25.4" in recalled["matching_dfm_lessons"][0]["lesson_summary"]

    runner = create_meshguard_runner()
    session = await runner.session_service.create_session(
        app_name="meshguard",
        user_id="dre_reviewer",
        state={"active_part": "EV-BRKT-402"},
    )
    fetched = await runner.session_service.get_session(
        app_name="meshguard",
        user_id="dre_reviewer",
        session_id=session.id,
    )
    assert fetched is not None
    assert fetched.state["active_part"] == "EV-BRKT-402"

