"""Tests for Phase 2 Research Session API endpoints."""

from uuid import uuid4

from httpx import AsyncClient


async def test_create_research_session_returns_202(db_client: AsyncClient) -> None:
    """POST /api/v1/research persists a pending session and returns 202."""
    payload = {
        "question": "Are small language models suitable for local AI applications?",
        "depth": "standard",
        "date_from": "2022-01-01",
    }
    response = await db_client.post("/api/v1/research", json=payload)
    assert response.status_code == 202

    data = response.json()
    assert data["status"] == "pending"
    assert data["depth"] == "standard"
    assert data["question"] == payload["question"]
    assert "session_id" in data


async def test_create_research_session_validates_question_and_dates(
    db_client: AsyncClient,
) -> None:
    """Invalid question length or inverted date range returns 422 RFC 7807."""
    r_short = await db_client.post("/api/v1/research", json={"question": "short"})
    assert r_short.status_code == 422
    assert r_short.headers["content-type"].startswith("application/problem+json")

    r_dates = await db_client.post(
        "/api/v1/research",
        json={
            "question": "Valid research question with invalid date range",
            "date_from": "2025-01-01",
            "date_to": "2024-01-01",
        },
    )
    assert r_dates.status_code == 422
    assert "date_to" in r_dates.json()["detail"]


async def test_list_and_get_research_sessions(db_client: AsyncClient) -> None:
    """GET /api/v1/research and GET /api/v1/research/{id} return persisted data."""
    create_resp = await db_client.post(
        "/api/v1/research",
        json={"question": "How does LoRA compare to full fine-tuning?"},
    )
    session_id = create_resp.json()["session_id"]

    list_resp = await db_client.get("/api/v1/research?page=1&page_size=10")
    assert list_resp.status_code == 200
    list_data = list_resp.json()
    assert list_data["total"] == 1
    assert list_data["items"][0]["session_id"] == session_id

    detail_resp = await db_client.get(f"/api/v1/research/{session_id}")
    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    assert detail["session_id"] == session_id
    assert detail["status"] == "pending"
    assert detail["cancellation_requested"] is False


async def test_get_missing_research_session_returns_404(db_client: AsyncClient) -> None:
    """GET /api/v1/research/{id} returns RFC 7807 404 for unknown UUID."""
    missing_id = uuid4()
    response = await db_client.get(f"/api/v1/research/{missing_id}")
    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json()["title"] == "Not Found"
