"""Initial schema for all 13 Research Intelligence Agent tables.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-11-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_initial_schema"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSON_TYPE = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade() -> None:
    op.create_table(
        "research_sessions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("depth", sa.String(length=20), nullable=False),
        sa.Column("date_from", sa.Date(), nullable=True),
        sa.Column("date_to", sa.Date(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("cancellation_requested", sa.Boolean(), nullable=False),
        sa.Column("current_node", sa.String(length=100), nullable=True),
        sa.Column("iteration_count", sa.Integer(), nullable=False),
        sa.Column("total_sources", sa.Integer(), nullable=False),
        sa.Column("coverage_score", sa.Numeric(precision=5, scale=4), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("error_node", sa.String(length=100), nullable=True),
        sa.Column("agent_version", sa.String(length=50), nullable=True),
        sa.Column("model_used", sa.String(length=100), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("idx_research_sessions_status", "research_sessions", ["status"])
    op.create_index("idx_research_sessions_created_at", "research_sessions", ["created_at"])

    op.create_table(
        "research_plans",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("main_question", sa.Text(), nullable=False),
        sa.Column("research_objectives", JSON_TYPE, nullable=False),
        sa.Column("scope", sa.Text(), nullable=True),
        sa.Column("comparison_dimensions", JSON_TYPE, nullable=True),
        sa.Column("required_evidence", JSON_TYPE, nullable=True),
        sa.Column("suggested_sources", JSON_TYPE, nullable=True),
        sa.Column("date_relevance", sa.Text(), nullable=True),
        sa.Column("research_strategy", sa.Text(), nullable=True),
        sa.Column("potential_gaps", JSON_TYPE, nullable=True),
        sa.Column("raw_plan_json", JSON_TYPE, nullable=True),
        sa.ForeignKeyConstraint(["session_id"], ["research_sessions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("session_id"),
    )

    op.create_table(
        "research_subquestions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("plan_id", sa.Uuid(), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("question_text", sa.Text(), nullable=False),
        sa.Column("order_index", sa.Integer(), nullable=False),
        sa.Column("evidence_count", sa.Integer(), nullable=False),
        sa.Column("is_covered", sa.Boolean(), nullable=False),
        sa.Column("coverage_notes", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["plan_id"], ["research_plans.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["session_id"], ["research_sessions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("idx_subquestions_plan", "research_subquestions", ["plan_id"])
    op.create_index("idx_subquestions_session", "research_subquestions", ["session_id"])

    op.create_table(
        "search_queries",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("query_text", sa.Text(), nullable=False),
        sa.Column("provider", sa.String(length=50), nullable=False),
        sa.Column("iteration", sa.Integer(), nullable=False),
        sa.Column("subquestion_id", sa.Uuid(), nullable=True),
        sa.Column("results_count", sa.Integer(), nullable=True),
        sa.Column("new_sources", sa.Integer(), nullable=True),
        sa.Column("executed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["session_id"], ["research_sessions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["subquestion_id"], ["research_subquestions.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "session_id",
            "query_text",
            "provider",
            name="uq_search_queries_session_query_provider",
        ),
    )
    op.create_index("idx_search_queries_session", "search_queries", ["session_id"])
    op.create_index("idx_search_queries_provider", "search_queries", ["provider"])

    op.create_table(
        "sources",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("abstract", sa.Text(), nullable=True),
        sa.Column("authors", JSON_TYPE, nullable=True),
        sa.Column("publication_year", sa.Integer(), nullable=True),
        sa.Column("publication_date", sa.Date(), nullable=True),
        sa.Column("doi", sa.String(length=500), nullable=True),
        sa.Column("venue", sa.Text(), nullable=True),
        sa.Column("url", sa.Text(), nullable=True),
        sa.Column("citation_count", sa.Integer(), nullable=True),
        sa.Column("publication_type", sa.String(length=50), nullable=True),
        sa.Column("primary_provider", sa.String(length=50), nullable=True),
        sa.Column("provider_ids", JSON_TYPE, nullable=True),
        sa.Column("has_abstract", sa.Boolean(), nullable=False),
        sa.Column("has_doi", sa.Boolean(), nullable=False),
        sa.Column("metadata_completeness", sa.Numeric(precision=3, scale=2), nullable=True),
        sa.Column("relevance_score", sa.Numeric(precision=5, scale=4), nullable=True),
        sa.Column("relevance_factors", JSON_TYPE, nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.ForeignKeyConstraint(["session_id"], ["research_sessions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("idx_sources_session", "sources", ["session_id"])
    op.create_index("idx_sources_doi", "sources", ["doi"])
    op.create_index("idx_sources_relevance", "sources", ["session_id", "relevance_score"])

    op.create_table(
        "source_provider_records",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("provider", sa.String(length=50), nullable=False),
        sa.Column("provider_id", sa.String(length=500), nullable=False),
        sa.Column("source_url", sa.Text(), nullable=True),
        sa.Column("raw_metadata", JSON_TYPE, nullable=False),
        sa.Column("retrieved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("query_id", sa.Uuid(), nullable=True),
        sa.ForeignKeyConstraint(["query_id"], ["search_queries.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["session_id"], ["research_sessions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["source_id"], ["sources.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "session_id",
            "provider",
            "provider_id",
            name="uq_provider_records_session_provider_id",
        ),
    )
    op.create_index("idx_provider_records_source", "source_provider_records", ["source_id"])

    op.create_table(
        "evidence",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("subquestion_id", sa.Uuid(), nullable=True),
        sa.Column("research_objective", sa.Text(), nullable=True),
        sa.Column("methodology", sa.Text(), nullable=True),
        sa.Column("dataset_or_setting", sa.Text(), nullable=True),
        sa.Column("key_findings", sa.Text(), nullable=False),
        sa.Column("limitations", sa.Text(), nullable=True),
        sa.Column("supporting_passage", sa.Text(), nullable=True),
        sa.Column("evidence_type", sa.String(length=50), nullable=True),
        sa.Column("relevance_score", sa.Numeric(precision=5, scale=4), nullable=True),
        sa.Column("relevance_explanation", sa.Text(), nullable=True),
        sa.Column("extraction_confidence", sa.String(length=20), nullable=True),
        sa.Column("has_missing_fields", sa.Boolean(), nullable=False),
        sa.Column("missing_fields", JSON_TYPE, nullable=True),
        sa.Column("extractor_model", sa.String(length=100), nullable=True),
        sa.Column("extraction_prompt_version", sa.String(length=20), nullable=True),
        sa.ForeignKeyConstraint(["session_id"], ["research_sessions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["source_id"], ["sources.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["subquestion_id"], ["research_subquestions.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("idx_evidence_session", "evidence", ["session_id"])
    op.create_index("idx_evidence_source", "evidence", ["source_id"])
    op.create_index("idx_evidence_subquestion", "evidence", ["subquestion_id"])

    op.create_table(
        "claims",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("subquestion_id", sa.Uuid(), nullable=True),
        sa.Column("claim_text", sa.Text(), nullable=False),
        sa.Column("claim_type", sa.String(length=30), nullable=False),
        sa.Column("confidence", sa.String(length=20), nullable=True),
        sa.Column("uncertainty_note", sa.Text(), nullable=True),
        sa.Column("synthesis_model", sa.String(length=100), nullable=True),
        sa.ForeignKeyConstraint(["session_id"], ["research_sessions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["subquestion_id"], ["research_subquestions.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("idx_claims_session", "claims", ["session_id"])
    op.create_index("idx_claims_subquestion", "claims", ["subquestion_id"])

    op.create_table(
        "claim_evidence",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("claim_id", sa.Uuid(), nullable=False),
        sa.Column("evidence_id", sa.Uuid(), nullable=False),
        sa.Column("role", sa.String(length=30), nullable=False),
        sa.ForeignKeyConstraint(["claim_id"], ["claims.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["evidence_id"], ["evidence.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("claim_id", "evidence_id", name="uq_claim_evidence_pair"),
    )
    op.create_index("idx_claim_evidence_claim", "claim_evidence", ["claim_id"])
    op.create_index("idx_claim_evidence_evidence", "claim_evidence", ["evidence_id"])

    op.create_table(
        "contradictions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("evidence_a_id", sa.Uuid(), nullable=False),
        sa.Column("evidence_b_id", sa.Uuid(), nullable=False),
        sa.Column("source_a_id", sa.Uuid(), nullable=False),
        sa.Column("source_b_id", sa.Uuid(), nullable=False),
        sa.Column("contradiction_type", sa.String(length=30), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=True),
        sa.Column("aspect", sa.Text(), nullable=True),
        sa.CheckConstraint("evidence_a_id < evidence_b_id", name="ck_contradiction_order"),
        sa.ForeignKeyConstraint(["evidence_a_id"], ["evidence.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["evidence_b_id"], ["evidence.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["session_id"], ["research_sessions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["source_a_id"], ["sources.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["source_b_id"], ["sources.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "session_id",
            "evidence_a_id",
            "evidence_b_id",
            name="uq_contradictions_pair",
        ),
    )
    op.create_index("idx_contradictions_session", "contradictions", ["session_id"])

    op.create_table(
        "citation_checks",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=True),
        sa.Column("citation_text", sa.Text(), nullable=False),
        sa.Column("doi_checked", sa.String(length=500), nullable=True),
        sa.Column("exists_in_dataset", sa.Boolean(), nullable=False),
        sa.Column("doi_format_valid", sa.Boolean(), nullable=True),
        sa.Column("doi_resolved", sa.Boolean(), nullable=True),
        sa.Column("metadata_matches", sa.Boolean(), nullable=True),
        sa.Column("title_match", sa.Boolean(), nullable=True),
        sa.Column("year_match", sa.Boolean(), nullable=True),
        sa.Column("author_match", sa.Boolean(), nullable=True),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["session_id"], ["research_sessions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["source_id"], ["sources.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("idx_citation_checks_session", "citation_checks", ["session_id"])
    op.create_index("idx_citation_checks_source", "citation_checks", ["source_id"])

    op.create_table(
        "reports",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("executive_summary", sa.Text(), nullable=False),
        sa.Column("research_question", sa.Text(), nullable=False),
        sa.Column("scope", sa.Text(), nullable=True),
        sa.Column("methodology_summary", sa.Text(), nullable=True),
        sa.Column("process_summary", sa.Text(), nullable=True),
        sa.Column("key_findings", JSON_TYPE, nullable=False),
        sa.Column("evidence_comparison", JSON_TYPE, nullable=True),
        sa.Column("consensus_findings", JSON_TYPE, nullable=True),
        sa.Column("contradictory_findings", JSON_TYPE, nullable=True),
        sa.Column("disagreement_explanations", JSON_TYPE, nullable=True),
        sa.Column("research_gaps", JSON_TYPE, nullable=True),
        sa.Column("limitations", sa.Text(), nullable=False),
        sa.Column("conclusion", sa.Text(), nullable=False),
        sa.Column("recommendations", JSON_TYPE, nullable=True),
        sa.Column("references", JSON_TYPE, nullable=False),
        sa.Column("citation_summary", JSON_TYPE, nullable=True),
        sa.Column("coverage_summary", JSON_TYPE, nullable=True),
        sa.Column("total_sources_found", sa.Integer(), nullable=True),
        sa.Column("total_sources_used", sa.Integer(), nullable=True),
        sa.Column("total_evidence_items", sa.Integer(), nullable=True),
        sa.Column("total_claims", sa.Integer(), nullable=True),
        sa.Column("contradictions_found", sa.Integer(), nullable=True),
        sa.Column("iterations_completed", sa.Integer(), nullable=True),
        sa.Column("research_stopped_reason", sa.Text(), nullable=True),
        sa.Column("generator_model", sa.String(length=100), nullable=True),
        sa.Column("generation_prompt_version", sa.String(length=20), nullable=True),
        sa.ForeignKeyConstraint(["session_id"], ["research_sessions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("session_id"),
    )

    op.create_table(
        "agent_execution_logs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("node_name", sa.String(length=100), nullable=False),
        sa.Column("iteration", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("input_summary", sa.Text(), nullable=True),
        sa.Column("output_summary", sa.Text(), nullable=True),
        sa.Column("model_used", sa.String(length=100), nullable=True),
        sa.Column("prompt_tokens", sa.Integer(), nullable=True),
        sa.Column("completion_tokens", sa.Integer(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["session_id"], ["research_sessions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("idx_exec_logs_session", "agent_execution_logs", ["session_id"])
    op.create_index("idx_exec_logs_node", "agent_execution_logs", ["session_id", "node_name"])


def downgrade() -> None:
    op.drop_table("agent_execution_logs")
    op.drop_table("reports")
    op.drop_table("citation_checks")
    op.drop_table("contradictions")
    op.drop_table("claim_evidence")
    op.drop_table("claims")
    op.drop_table("evidence")
    op.drop_table("source_provider_records")
    op.drop_table("sources")
    op.drop_table("search_queries")
    op.drop_table("research_subquestions")
    op.drop_table("research_plans")
    op.drop_table("research_sessions")
