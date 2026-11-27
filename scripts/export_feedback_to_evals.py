"""Production Feedback -> Golden Evaluation Dataset Flywheel Exporter.

Reads unpromoted `rating='down'` entries from `outputs/meshguard_feedback_queue.db`
(persisted by `POST /api/studio/feedback`), applies defense-in-depth `PIIRedactor`
scrubbing across all fields, converts each item into a golden regression case stub
(`EVAL-FB-...`) compatible with `tests/evals/golden_dataset.json`, writes JSON to
`--output` (or dry-run stdout), and marks exported rows `promoted_to_eval = 1`
when `--mark-promoted` is specified.
"""

from __future__ import annotations

import argparse
from datetime import UTC, datetime
import json
from pathlib import Path
import re
import sqlite3
import sys
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[1]
_SRC_DIR = _REPO_ROOT / "src"
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from meshguard.config.settings import get_settings  # noqa: E402
from meshguard.security.pii_redactor import PIIRedactor  # noqa: E402

DEFAULT_FEEDBACK_DB_FILENAME: str = "meshguard_feedback_queue.db"

_TAG_TO_COMPONENT: dict[str, tuple[str, list[str]]] = {
    "unit_anomaly": (
        "inspect_stl_geometry",
        ["inspect_stl_geometry", "repair_and_scale_stl"],
    ),
    "dfm_error": (
        "evaluate_material_and_safety_factor",
        ["evaluate_material_and_safety_factor"],
    ),
    "hallucination": (
        "post_model_physics_verifier",
        ["evaluate_material_and_safety_factor", "after_model_physics_self_eval_block"],
    ),
    "tool_misuse": (
        "meshguard_coordinator",
        ["inspect_stl_geometry", "evaluate_material_and_safety_factor"],
    ),
    "bad_plan": (
        "meshguard_coordinator",
        ["inspect_stl_geometry", "repair_and_scale_stl", "evaluate_material_and_safety_factor"],
    ),
}

_SAFE_ID_TOKEN_RE = re.compile(r"[^A-Za-z0-9]+")


def _default_feedback_db_path() -> Path:
    return get_settings().resolved_outputs_dir / DEFAULT_FEEDBACK_DB_FILENAME


def _parse_issue_tags(raw_tags: Any) -> list[str]:
    if isinstance(raw_tags, list):
        return [str(tag).strip() for tag in raw_tags if str(tag).strip()]
    if isinstance(raw_tags, str) and raw_tags.strip():
        try:
            decoded = json.loads(raw_tags)
            if isinstance(decoded, list):
                return [str(tag).strip() for tag in decoded if str(tag).strip()]
        except json.JSONDecodeError:
            return [t.strip() for t in raw_tags.split(",") if t.strip()]
    return []


def _infer_target_and_trajectory(
    *,
    issue_tags: list[str],
    prompt_text: str,
    comment_text: str,
) -> tuple[str, list[str]]:
    for tag in issue_tags:
        if tag in _TAG_TO_COMPONENT:
            target, traj = _TAG_TO_COMPONENT[tag]
            return target, list(traj)

    combined = f"{prompt_text} {comment_text}".lower()
    if any(k in combined for k in ("ecn", "rev_b", "rev_c", "hitl", "sign-off")):
        return "export_approved_ecn_revision", [
            "prepare_hitl_ecn_brief",
            "export_approved_ecn_revision",
        ]
    if any(k in combined for k in ("watertight", "hole", "normal", "repair", "25.4", "1000")):
        return "repair_and_scale_stl", ["inspect_stl_geometry", "repair_and_scale_stl"]
    if any(k in combined for k in ("safety factor", "pa66", "6061", "dp600", "abs-pc", "thermal")):
        return "evaluate_material_and_safety_factor", ["evaluate_material_and_safety_factor"]
    return "inspect_stl_geometry", ["inspect_stl_geometry", "evaluate_material_and_safety_factor"]


def _format_case_id(feedback_id: str, index: int) -> str:
    cleaned = _SAFE_ID_TOKEN_RE.sub("", feedback_id).upper()
    if cleaned.startswith("FB"):
        cleaned = cleaned[2:]
    suffix = cleaned[:8] if cleaned else f"{index:04d}"
    return f"EVAL-FB-{index:03d}-{suffix}"


def build_golden_case_from_feedback_row(
    row: dict[str, Any],
    *,
    index: int,
    redactor: PIIRedactor,
    exported_at_utc: str,
) -> dict[str, Any]:
    """Convert one SQLite `feedback_entries` row into a PII-scrubbed golden eval case stub."""
    feedback_id = str(row.get("feedback_id") or row.get("id") or f"row-{index}")
    session_id = redactor.redact_text(str(row.get("session_id") or "unknown-session"))
    invocation_id_raw = row.get("invocation_id")
    trace_id_raw = row.get("trace_id")
    invocation_id = (
        redactor.redact_text(str(invocation_id_raw)) if invocation_id_raw is not None else None
    )
    trace_id = redactor.redact_text(str(trace_id_raw)) if trace_id_raw is not None else None

    issue_tags = _parse_issue_tags(row.get("issue_tags_json") or row.get("issue_tags"))
    raw_prompt = str(row.get("prompt_excerpt") or row.get("user_prompt") or "").strip()
    raw_comment = str(row.get("comment") or row.get("notes") or "").strip()
    raw_response = str(row.get("response_excerpt") or row.get("agent_response") or "").strip()

    scrubbed_prompt = redactor.redact_text(raw_prompt)
    scrubbed_comment = redactor.redact_text(raw_comment)
    scrubbed_response = redactor.redact_text(raw_response)

    effective_prompt = (
        scrubbed_prompt
        or scrubbed_comment
        or f"Reproduce and remediate flagged production feedback item {feedback_id}."
    )

    tag_label = ", ".join(issue_tags) if issue_tags else "general_quality"
    summary_snippet = (scrubbed_comment or effective_prompt)[:72].strip()
    target_component, expected_trajectory = _infer_target_and_trajectory(
        issue_tags=issue_tags,
        prompt_text=effective_prompt,
        comment_text=scrubbed_comment,
    )

    case_id = _format_case_id(feedback_id, index)
    return {
        "case_id": case_id,
        "name": f"Production Feedback Regression ({tag_label}): {summary_snippet}",
        "category": f"feedback_{issue_tags[0]}" if issue_tags else "production_feedback_regression",
        "user_prompt": effective_prompt,
        "target_component": target_component,
        "inputs": {
            "feedback_id": feedback_id,
            "session_id": session_id,
            "invocation_id": invocation_id,
            "trace_id": trace_id,
            "issue_tags": issue_tags,
            "reviewer_comment": scrubbed_comment,
            "observed_response_excerpt": scrubbed_response,
        },
        "expected_trajectory": expected_trajectory,
        "assertions": {
            "expected_status": "needs_engineering_curation",
            "source_rating": "down",
            "required_issue_tags_addressed": issue_tags,
            "pii_scrubbed": True,
        },
        "metadata": {
            "source_db": DEFAULT_FEEDBACK_DB_FILENAME,
            "feedback_id": feedback_id,
            "created_at": str(row.get("created_at") or ""),
            "exported_at_utc": exported_at_utc,
        },
    }


def _discover_feedback_table(conn: sqlite3.Connection) -> str | None:
    """Locate the feedback queue table (`feedback_entries` primary, or any table with `rating`)."""
    tables = [
        str(r[0])
        for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        ).fetchall()
    ]
    preferred_order = ("feedback_entries", "feedback_queue", "feedback", "studio_feedback")
    for preferred in preferred_order:
        if preferred in tables:
            return preferred
    for tbl in tables:
        cols = {str(r[1]).lower() for r in conn.execute(f'PRAGMA table_info("{tbl}")').fetchall()}
        if "rating" in cols:
            return tbl
    return None


def export_feedback_to_eval_cases(
    *,
    db_path: Path | str | None = None,
    output_path: Path | str | None = None,
    mark_promoted: bool = False,
    dry_run: bool = False,
    limit: int = 100,
) -> dict[str, Any]:
    """Export unpromoted `rating='down'` feedback rows into PII-scrubbed golden eval stubs."""
    resolved_db = Path(db_path).resolve() if db_path is not None else _default_feedback_db_path()
    exported_at_utc = datetime.now(UTC).isoformat()
    redactor = PIIRedactor(enable_cloud_dlp=False)
    bounded_limit = max(1, min(int(limit), 1000))

    cases: list[dict[str, Any]] = []
    exported_ids: list[str] = []
    id_column = "feedback_id"
    table_name: str | None = None

    if resolved_db.is_file():
        conn = sqlite3.connect(str(resolved_db), timeout=15.0)
        conn.row_factory = sqlite3.Row
        try:
            table_name = _discover_feedback_table(conn)
            if table_name is not None:
                col_names = {
                    str(r[1])
                    for r in conn.execute(f'PRAGMA table_info("{table_name}")').fetchall()
                }
                if "feedback_id" in col_names:
                    id_column = "feedback_id"
                elif "id" in col_names:
                    id_column = "id"

                has_promoted_col = "promoted_to_eval" in col_names
                where_promoted = (
                    "AND COALESCE(promoted_to_eval, 0) = 0" if has_promoted_col else ""
                )
                order_col = "created_at ASC" if "created_at" in col_names else "rowid ASC"
                rows = conn.execute(
                    f'SELECT * FROM "{table_name}" '
                    f"WHERE LOWER(TRIM(rating)) = 'down' {where_promoted} "
                    f"ORDER BY {order_col} LIMIT ?",
                    (bounded_limit,),
                ).fetchall()

                for idx, row in enumerate(rows, start=1):
                    row_dict = dict(row)
                    case = build_golden_case_from_feedback_row(
                        row_dict,
                        index=idx,
                        redactor=redactor,
                        exported_at_utc=exported_at_utc,
                    )
                    cases.append(case)
                    raw_id = row_dict.get(id_column)
                    if raw_id is not None:
                        exported_ids.append(str(raw_id))

                if mark_promoted and not dry_run and has_promoted_col and exported_ids:
                    placeholders = ",".join("?" for _ in exported_ids)
                    conn.execute(
                        f'UPDATE "{table_name}" SET promoted_to_eval = 1 '
                        f'WHERE "{id_column}" IN ({placeholders})',
                        tuple(exported_ids),
                    )
                    conn.commit()
        finally:
            conn.close()

    promoted_applied = bool(mark_promoted and not dry_run and exported_ids)
    payload: dict[str, Any] = {
        "dataset_id": "meshguard-npd-feedback-regressions",
        "version": "1.0.0",
        "domain": "Automotive EV Powertrain & Chassis Mounting NPD Pre-Flight (Feedback Flywheel)",
        "generated_at_utc": exported_at_utc,
        "source_db": str(resolved_db),
        "table_name": table_name,
        "dry_run": bool(dry_run),
        "marked_promoted": promoted_applied,
        "promoted_count": len(exported_ids) if promoted_applied else 0,
        "case_count": len(cases),
        "cases": cases,
    }

    if output_path is not None and not dry_run:
        target = Path(output_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        payload["output_path"] = str(target)

    return payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Export unpromoted thumbs-down Studio feedback entries from "
            "outputs/meshguard_feedback_queue.db into PII-scrubbed golden eval regression stubs."
        )
    )
    parser.add_argument(
        "--db",
        type=Path,
        default=None,
        help="Path to meshguard_feedback_queue.db (defaults to outputs/meshguard_feedback_queue.db).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Destination JSON file for exported EVAL-FB-* golden stubs (omitting prints to stdout).",
    )
    parser.add_argument(
        "--mark-promoted",
        action="store_true",
        help="Mark exported feedback rows as promoted_to_eval=1 in SQLite (ignored with --dry-run).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print exported JSON stubs to stdout without writing --output or updating SQLite.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=100,
        help="Maximum number of unpromoted thumbs-down entries to export (default: 100).",
    )
    args = parser.parse_args(argv)

    payload = export_feedback_to_eval_cases(
        db_path=args.db,
        output_path=args.output,
        mark_promoted=args.mark_promoted,
        dry_run=args.dry_run,
        limit=args.limit,
    )

    if args.dry_run or args.output is None:
        print(json.dumps(payload, indent=2))
    else:
        print(
            f"Exported {payload['case_count']} PII-scrubbed feedback regression stub(s) to "
            f"{payload['output_path']} (marked_promoted={payload['marked_promoted']})."
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
