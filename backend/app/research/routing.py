"""Deterministic conditional routing logic for the LangGraph research loop."""

import time

from app.research.state import ResearchState


def route_after_planner(state: ResearchState) -> str:
    """Route to completion_handler if planning failed or session was cancelled."""
    if state.get("is_cancelled", False):
        return "completion_handler"
    if state.get("research_plan") is None:
        return "completion_handler"
    return "query_generator"


def evaluate_stop_reason(state: ResearchState) -> str | None:
    """Return a deterministic stop reason if any budget/limit condition is met."""
    if state.get("is_cancelled", False):
        return "user_cancelled"

    started = state.get("started_at_monotonic")
    timeout = state.get("timeout_seconds", 600)
    if started is not None and (time.monotonic() - started) >= timeout:
        return "timeout_reached"

    if state.get("iteration_count", 0) >= state.get("max_iterations", 3):
        return "max_iterations_reached"

    if len(state.get("deduplicated_sources", [])) >= state.get("max_sources", 50):
        return "max_sources_reached"

    if state.get("consecutive_empty_iterations", 0) >= 2:
        return "search_saturation"

    return None


def route_research_decision(state: ResearchState) -> str:
    """Decide whether to iterate on gaps, proceed to synthesis, or stop on cancel."""
    if state.get("is_cancelled", False):
        return "completion_handler"

    stop_reason = evaluate_stop_reason(state)
    if stop_reason is not None:
        return "synthesize"

    threshold = state.get("coverage_threshold", 0.70)
    if state.get("coverage_score", 0.0) >= threshold:
        return "synthesize"

    return "gap_analyzer"
