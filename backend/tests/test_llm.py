"""Mocked unit tests for the Gemini LLMClient abstraction."""

from types import SimpleNamespace
from typing import Any

import pytest
from google.genai import errors as genai_errors
from pydantic import BaseModel, Field

from app.config import Settings
from app.exceptions import ConfigurationError, LLMError, LLMOutputError
from app.services.llm import LLMClient


class SamplePlan(BaseModel):
    """Minimal schema for testing structured output validation."""

    topic: str = Field(..., min_length=3)
    subquestions: list[str] = Field(..., min_length=1)


def _llm_settings(**overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "_env_file": None,
        "environment": "test",
        "gemini_api_key": "test-gemini-key",
        "gemini_model": "gemini-2.0-flash",
        "gemini_max_retries": 2,
        "gemini_timeout_seconds": 5.0,
    }
    defaults.update(overrides)
    return Settings(**defaults)  # type: ignore[arg-type]


def _make_fake_response(
    text: str,
    *,
    prompt_tokens: int = 10,
    completion_tokens: int = 20,
) -> SimpleNamespace:
    return SimpleNamespace(
        text=text,
        usage_metadata=SimpleNamespace(
            prompt_token_count=prompt_tokens,
            candidates_token_count=completion_tokens,
            total_token_count=prompt_tokens + completion_tokens,
        ),
    )


def _make_fake_client(responses: list[Any]) -> SimpleNamespace:
    queue = list(responses)

    class _FakeModels:
        async def generate_content(self, **_kwargs: Any) -> Any:
            item = queue.pop(0)
            if isinstance(item, Exception):
                raise item
            return item

    return SimpleNamespace(aio=SimpleNamespace(models=_FakeModels()))


def test_missing_api_key_raises_configuration_error() -> None:
    """Calling LLM without GEMINI_API_KEY raises ConfigurationError."""
    client = LLMClient(_llm_settings(gemini_api_key=""))
    with pytest.raises(ConfigurationError, match="GEMINI_API_KEY"):
        client._get_client()


async def test_generate_structured_valid_output_and_usage() -> None:
    """Valid JSON matching Pydantic schema returns validated model and token usage."""
    fake_client = _make_fake_client(
        [
            _make_fake_response(
                '{"topic": "Local SLMs", "subquestions": ["Latency?", "VRAM?"]}',
                prompt_tokens=15,
                completion_tokens=25,
            )
        ]
    )
    llm = LLMClient(_llm_settings(), client=fake_client)
    result = await llm.generate_structured("Plan research", SamplePlan)

    assert result.data.topic == "Local SLMs"
    assert result.data.subquestions == ["Latency?", "VRAM?"]
    assert result.repaired is False
    assert result.attempts == 1
    assert result.usage.prompt_tokens == 15
    assert result.usage.completion_tokens == 25
    assert result.usage.total_tokens == 40


async def test_generate_structured_repairs_malformed_json() -> None:
    """Malformed JSON (markdown fences + missing brace) is repaired and validated."""
    malformed = '```json\n{"topic": "Edge AI", "subquestions": ["Power?"]\n```'
    fake_client = _make_fake_client([_make_fake_response(malformed)])
    llm = LLMClient(_llm_settings(), client=fake_client)

    result = await llm.generate_structured("Plan edge AI", SamplePlan)
    assert result.data.topic == "Edge AI"
    assert result.repaired is True
    assert result.attempts == 1


async def test_generate_structured_retries_on_schema_validation_error() -> None:
    """Invalid schema triggers bounded retry with error feedback and succeeds."""
    invalid_schema_json = '{"topic": "x", "subquestions": []}'  # fails min_length
    valid_json = '{"topic": "Valid Topic", "subquestions": ["Q1"]}'
    fake_client = _make_fake_client(
        [
            _make_fake_response(invalid_schema_json, prompt_tokens=10, completion_tokens=5),
            _make_fake_response(valid_json, prompt_tokens=20, completion_tokens=15),
        ]
    )
    llm = LLMClient(_llm_settings(gemini_max_retries=2), client=fake_client)

    result = await llm.generate_structured("Plan", SamplePlan)
    assert result.data.topic == "Valid Topic"
    assert result.attempts == 2
    assert result.usage.total_tokens == 50  # accumulated across both attempts


async def test_generate_structured_exhausts_retries_and_raises() -> None:
    """Repeatedly invalid output raises LLMOutputError after bounded retries."""
    bad = '{"topic": "x", "subquestions": []}'
    fake_client = _make_fake_client([_make_fake_response(bad), _make_fake_response(bad)])
    llm = LLMClient(_llm_settings(gemini_max_retries=1), client=fake_client)

    with pytest.raises(LLMOutputError, match="Failed to validate SamplePlan"):
        await llm.generate_structured("Plan", SamplePlan)


async def test_generate_text_retries_transient_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """Transient API timeout retries with backoff and returns text on recovery."""

    async def _no_sleep(_seconds: float) -> None:
        return None

    monkeypatch.setattr("app.services.llm.asyncio.sleep", _no_sleep)

    fake_client = _make_fake_client(
        [
            TimeoutError("network timeout"),
            _make_fake_response("Synthesized summary.", prompt_tokens=12, completion_tokens=8),
        ]
    )
    llm = LLMClient(_llm_settings(gemini_max_retries=1), client=fake_client)

    result = await llm.generate_text("Summarize")
    assert result.text == "Synthesized summary."
    assert result.usage.total_tokens == 20


async def test_permanent_api_error_fails_fast() -> None:
    """Permanent 400 APIError raises LLMError immediately without retrying."""
    err = genai_errors.ClientError(400, {"error": {"message": "Bad Request"}})
    fake_client = _make_fake_client([err])
    llm = LLMClient(_llm_settings(gemini_max_retries=3), client=fake_client)

    with pytest.raises(LLMError, match="Gemini API call failed"):
        await llm.generate_text("Hello")
