"""Parametrized Pytest Suite for the 28-Case Golden Evaluation Dataset."""

from __future__ import annotations

import json
from pathlib import Path
import sys
from types import SimpleNamespace
from typing import Any

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SCRIPTS_DIR = _REPO_ROOT / "scripts"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from run_evals import (  # noqa: E402
    DEFAULT_DATASET_PATH,
    evaluate_single_case,
    load_golden_dataset,
    run_golden_suite,
)

_GOLDEN_CASES: list[dict[str, Any]] = load_golden_dataset(DEFAULT_DATASET_PATH)["cases"]


def test_golden_dataset_has_twenty_eight_unique_cases() -> None:
    """Verify dataset integrity, schema fields, and unique EVAL-001..EVAL-028 identifiers."""
    dataset = load_golden_dataset(DEFAULT_DATASET_PATH)
    assert dataset["case_count"] == 28
    ids = [c["case_id"] for c in dataset["cases"]]
    assert ids == [f"EVAL-{i:03d}" for i in range(1, 29)]
    for case in dataset["cases"]:
        assert case.get("user_prompt")
        assert case.get("expected_trajectory")
        assert case.get("assertions")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "golden_case",
    _GOLDEN_CASES,
    ids=[str(c["case_id"]) for c in _GOLDEN_CASES],
)
async def test_golden_evaluation_scenario(
    golden_case: dict[str, Any],
    isolated_workspace: dict[str, Path],
) -> None:
    """Execute each of the 28 automotive NPD golden cases inside an isolated workspace."""
    verdict = await evaluate_single_case(golden_case, tool_context=SimpleNamespace(state={}))
    assert verdict["passed"] is True, f"{golden_case['case_id']} failed: {verdict['summary']}"


@pytest.mark.asyncio
async def test_golden_suite_report_generation(
    isolated_workspace: dict[str, Path],
) -> None:
    """Verify full 28/28 batch execution writes a valid machine-readable `eval_report.json`."""
    report_file = isolated_workspace["outputs"] / "eval_report.json"
    report = await run_golden_suite(
        dataset_path=DEFAULT_DATASET_PATH,
        report_path=report_file,
        mode="deterministic",
    )
    assert report["all_passed"] is True
    assert report["passed_cases"] == 28
    assert report["failed_cases"] == 0
    assert report_file.is_file()

    persisted = json.loads(report_file.read_text(encoding="utf-8"))
    assert persisted["pass_rate"] == 1.0
    assert len(persisted["results"]) == 28
