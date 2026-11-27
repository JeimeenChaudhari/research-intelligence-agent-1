"""Tests for Phase 14 evaluation dataset and deterministic metric computation."""

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))

from evals.runner.metrics import aggregate_eval_metrics, compute_session_metrics  # noqa: E402


def test_eval_dataset_has_at_least_30_questions() -> None:
    """Evaluation dataset v1_questions.json contains >= 30 valid test entries."""
    dataset_path = REPO_ROOT / "evals" / "datasets" / "v1_questions.json"
    data = json.loads(dataset_path.read_text(encoding="utf-8"))
    questions = data["questions"]

    assert len(questions) >= 30
    ids = [q["id"] for q in questions]
    assert len(ids) == len(set(ids))
    assert all(q["question"].strip() and q["category"].strip() for q in questions)


def test_compute_and_aggregate_eval_metrics() -> None:
    """Deterministic evaluation metrics compute expected rates without fabricated numbers."""
    m1 = compute_session_metrics(
        question_id="Q01",
        category="standard",
        completed=True,
        sources=[{"has_abstract": True}, {"has_abstract": False}],
        coverage_score=0.80,
        citation_checks=[
            {"status": "verified", "exists_in_dataset": True},
            {"status": "unverified", "exists_in_dataset": True},
        ],
        duration_seconds=12.5,
    )
    assert m1.abstract_coverage_rate == 0.5
    assert m1.citation_verified_rate == 0.5
    assert m1.dataset_existence_rate == 1.0
    assert m1.fabricated_source_count == 0

    agg = aggregate_eval_metrics([m1])
    assert agg["total_questions"] == 1
    assert agg["completion_rate"] == 1.0
    assert agg["total_fabricated_sources"] == 0
