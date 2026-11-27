"""Evaluation dataset runner for Research Intelligence Agent.

Usage:
    # Validate dataset and compute deterministic baseline report (no API calls):
    uv run python ../evals/runner/run_evals.py --mode validate

    # Run live evaluation against real Gemini + academic APIs (consumes quota):
    uv run python ../evals/runner/run_evals.py --mode live --limit 5
"""

import argparse
from datetime import UTC, datetime
import json
from pathlib import Path
import sys
import time
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "backend"))

from evals.runner.metrics import SessionEvalMetrics, aggregate_eval_metrics  # noqa: E402


def load_dataset(path: Path) -> list[dict[str, Any]]:
    """Load evaluation questions from JSON dataset."""
    data = json.loads(path.read_text(encoding="utf-8"))
    return list(data.get("questions", []))


def main() -> int:
    parser = argparse.ArgumentParser(description="Research Intelligence Agent Eval Runner")
    parser.add_argument("--mode", choices=["validate", "live"], default="validate")
    parser.add_argument(
        "--dataset",
        type=Path,
        default=REPO_ROOT / "evals" / "datasets" / "v1_questions.json",
    )
    parser.add_argument("--limit", type=int, default=5)
    args = parser.parse_args()

    questions = load_dataset(args.dataset)
    print(f"Loaded {len(questions)} evaluation entries from {args.dataset}")

    if args.mode == "validate":
        categories: dict[str, int] = {}
        for q in questions:
            cat = q["category"]
            categories[cat] = categories.get(cat, 0) + 1
        print("Dataset category breakdown:", json.dumps(categories, indent=2))
        return 0

    # Live mode requires configured GEMINI_API_KEY and executes real research runs
    import asyncio

    from app.config import get_settings
    from app.research.graph import build_research_graph
    from app.research.workflow import build_default_graph_deps

    settings = get_settings()
    if not settings.gemini_api_key.get_secret_value().strip():
        print("ERROR: GEMINI_API_KEY is required for --mode live.", file=sys.stderr)
        return 1

    async def _run_live() -> list[SessionEvalMetrics]:
        deps = build_default_graph_deps(settings)
        graph = build_research_graph(deps)
        subset = [q for q in questions if q["category"] != "reliability"][: args.limit]
        results: list[SessionEvalMetrics] = []
        for q in subset:
            started = time.monotonic()
            try:
                state = await graph.ainvoke(
                    {
                        "session_id": f"eval-{q['id']}",
                        "question": q["question"],
                        "depth": "standard",
                        "iteration_count": 0,
                        "max_iterations": settings.max_research_iterations,
                        "max_sources": settings.max_sources_per_session,
                        "coverage_threshold": settings.coverage_threshold_standard,
                        "consecutive_empty_iterations": 0,
                        "started_at_monotonic": started,
                        "timeout_seconds": settings.research_timeout_seconds,
                        "is_cancelled": False,
                    }
                )
                duration = time.monotonic() - started
                sources = [s.model_dump() for s in state.get("deduplicated_sources", [])]
                checks = [c.model_dump() for c in state.get("citation_checks", [])]
                results.append(
                    SessionEvalMetrics(
                        question_id=q["id"],
                        category=q["category"],
                        completed=state.get("report") is not None,
                        sources_retrieved=len(sources),
                        abstract_coverage_rate=(
                            round(sum(1 for s in sources if s.get("has_abstract")) / len(sources), 4)
                            if sources
                            else 0.0
                        ),
                        coverage_score=round(float(state.get("coverage_score", 0.0)), 4),
                        citation_total=len(checks),
                        citation_verified_rate=(
                            round(
                                sum(1 for c in checks if c.get("status") == "verified") / len(checks),
                                4,
                            )
                            if checks
                            else 0.0
                        ),
                        dataset_existence_rate=(
                            round(
                                sum(1 for c in checks if c.get("exists_in_dataset")) / len(checks),
                                4,
                            )
                            if checks
                            else 1.0
                        ),
                        fabricated_source_count=sum(
                            1 for c in checks if not c.get("exists_in_dataset")
                        ),
                        duration_seconds=round(duration, 2),
                    )
                )
            except Exception as exc:
                results.append(
                    SessionEvalMetrics(
                        question_id=q["id"],
                        category=q["category"],
                        completed=False,
                        sources_retrieved=0,
                        abstract_coverage_rate=0.0,
                        coverage_score=0.0,
                        citation_total=0,
                        citation_verified_rate=0.0,
                        dataset_existence_rate=1.0,
                        fabricated_source_count=0,
                        duration_seconds=round(time.monotonic() - started, 2),
                        error=str(exc),
                    )
                )
        return results

    eval_results = asyncio.run(_run_live())
    summary = aggregate_eval_metrics(eval_results)
    timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    report_path = REPO_ROOT / "evals" / "runner" / "reports" / f"eval_{timestamp}.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        json.dumps(
            {
                "timestamp": timestamp,
                "summary": summary,
                "results": [r.to_dict() for r in eval_results],
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print("Evaluation complete:", json.dumps(summary, indent=2))
    print(f"Report written to {report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
