"""Tests for database models, constraints, repository, and Alembic migrations."""

from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.models.research import (
    Contradiction,
    Evidence,
    ResearchSession,
    SearchQuery,
    Source,
)
from app.repositories.research_session import ResearchSessionRepository


def test_async_database_url_normalization() -> None:
    """postgres:// and sslmode=require are normalized for asyncpg."""
    settings = Settings(
        _env_file=None,
        database_url="postgres://user:pass@host.aivencloud.com:12345/defaultdb?sslmode=require",
    )
    normalized = settings.get_async_database_url()
    assert normalized.startswith("postgresql+asyncpg://")
    assert "ssl=require" in normalized
    assert "sslmode=" not in normalized


def test_alembic_upgrade_head_creates_all_13_tables(tmp_path: Path) -> None:
    """Running Alembic upgrade head creates all 13 schema tables."""
    db_file = tmp_path / "alembic_test.db"
    alembic_cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    alembic_cfg.set_main_option("sqlalchemy.url", f"sqlite+aiosqlite:///{db_file}")

    command.upgrade(alembic_cfg, "head")

    from sqlalchemy import create_engine

    sync_engine = create_engine(f"sqlite:///{db_file}")
    try:
        tables = set(inspect(sync_engine).get_table_names())
    finally:
        sync_engine.dispose()

    expected = {
        "research_sessions",
        "research_plans",
        "research_subquestions",
        "search_queries",
        "sources",
        "source_provider_records",
        "evidence",
        "claims",
        "claim_evidence",
        "contradictions",
        "citation_checks",
        "reports",
        "agent_execution_logs",
    }
    assert expected.issubset(tables)


async def test_repository_create_get_list_and_update(db_session: AsyncSession) -> None:
    """ResearchSessionRepository performs full CRUD and status transitions."""
    repo = ResearchSessionRepository(db_session)

    created = await repo.create(
        question="How do SLMs compare to LLMs for local inference?",
        depth="standard",
        agent_version="0.1.0",
    )
    assert created.status == "pending"
    assert created.cancellation_requested is False

    fetched = await repo.get_by_id(created.id)
    assert fetched is not None
    assert fetched.id == created.id

    running = await repo.update_status(
        created.id,
        "running",
        current_node="research_planner",
        iteration_count=1,
        total_sources=12,
        coverage_score=Decimal("0.5000"),
    )
    assert running is not None
    assert running.status == "running"
    assert running.started_at is not None

    cancelled = await repo.request_cancellation(created.id)
    assert cancelled is not None
    assert cancelled.cancellation_requested is True

    items, total = await repo.list_sessions(page=1, page_size=10, status="running")
    assert total == 1
    assert items[0].id == created.id


async def test_mark_interrupted_sessions(db_session: AsyncSession) -> None:
    """Startup recovery marks only 'running' sessions as 'interrupted'."""
    repo = ResearchSessionRepository(db_session)

    s_running = await repo.create(question="Running session question 123")
    await repo.update_status(s_running.id, "running")
    running_id = s_running.id

    s_pending = await repo.create(question="Pending session question 123")
    pending_id = s_pending.id

    s_done = await repo.create(question="Completed session question 123")
    await repo.update_status(s_done.id, "completed")
    done_id = s_done.id

    count = await repo.mark_interrupted_sessions()
    assert count == 1

    db_session.expire_all()
    assert (await repo.get_by_id(running_id)).status == "interrupted"  # type: ignore[union-attr]
    assert (await repo.get_by_id(pending_id)).status == "pending"  # type: ignore[union-attr]
    assert (await repo.get_by_id(done_id)).status == "completed"  # type: ignore[union-attr]


async def test_search_query_unique_constraint(db_session: AsyncSession) -> None:
    """Duplicate (session_id, query_text, provider) raises IntegrityError."""
    session = ResearchSession(question="Unique query constraint test question")
    db_session.add(session)
    await db_session.flush()

    q1 = SearchQuery(session_id=session.id, query_text="small language models", provider="arxiv")
    q2 = SearchQuery(session_id=session.id, query_text="small language models", provider="arxiv")
    db_session.add_all([q1, q2])

    with pytest.raises(IntegrityError):
        await db_session.commit()
    await db_session.rollback()


async def test_contradiction_order_check_constraint(db_session: AsyncSession) -> None:
    """Contradictions enforce evidence_a_id < evidence_b_id at the DB level."""
    session = ResearchSession(question="Contradiction check constraint test")
    db_session.add(session)
    await db_session.flush()

    src = Source(session_id=session.id, title="Paper A")
    db_session.add(src)
    await db_session.flush()

    id_low = uuid4()
    id_high = uuid4()
    if id_low > id_high:
        id_low, id_high = id_high, id_low

    ev_low = Evidence(id=id_low, session_id=session.id, source_id=src.id, key_findings="A")
    ev_high = Evidence(id=id_high, session_id=session.id, source_id=src.id, key_findings="B")
    db_session.add_all([ev_low, ev_high])
    await db_session.flush()

    bad = Contradiction(
        session_id=session.id,
        evidence_a_id=id_high,
        evidence_b_id=id_low,
        source_a_id=src.id,
        source_b_id=src.id,
        contradiction_type="direct",
        description="Inverted order",
    )
    db_session.add(bad)
    with pytest.raises(IntegrityError):
        await db_session.commit()
    await db_session.rollback()
