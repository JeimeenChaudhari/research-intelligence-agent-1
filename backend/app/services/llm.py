"""Centralized Gemini LLM abstraction with Pydantic validation and JSON repair."""

import asyncio
import re
from dataclasses import dataclass
from typing import Any, TypeVar

import structlog
from google import genai
from google.genai import errors as genai_errors
from google.genai import types as genai_types
from json_repair import repair_json
from pydantic import BaseModel, ValidationError

from app.config import Settings
from app.exceptions import ConfigurationError, LLMError, LLMOutputError

logger = structlog.get_logger(__name__)

T = TypeVar("T", bound=BaseModel)

_CODE_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE | re.MULTILINE)
_RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}


class LLMUsage(BaseModel):
    """Token usage metadata for a single logical LLM operation."""

    model: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0


@dataclass(slots=True)
class StructuredLLMResult[T: BaseModel]:
    """Validated structured output paired with token usage and repair telemetry."""

    data: T
    usage: LLMUsage
    repaired: bool = False
    attempts: int = 1


@dataclass(slots=True)
class TextLLMResult:
    """Plain text output paired with token usage."""

    text: str
    usage: LLMUsage
    attempts: int = 1


def _strip_code_fences(raw_text: str) -> str:
    return _CODE_FENCE_RE.sub("", raw_text).strip()


def _extract_usage(response: Any, model: str) -> LLMUsage:
    usage_meta = getattr(response, "usage_metadata", None)
    if usage_meta is None:
        return LLMUsage(model=model)
    prompt_tokens = int(getattr(usage_meta, "prompt_token_count", 0) or 0)
    completion_tokens = int(getattr(usage_meta, "candidates_token_count", 0) or 0)
    total_tokens = int(getattr(usage_meta, "total_token_count", 0) or 0)
    if total_tokens == 0:
        total_tokens = prompt_tokens + completion_tokens
    return LLMUsage(
        model=model,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=total_tokens,
    )


def _accumulate_usage(total: LLMUsage, delta: LLMUsage) -> LLMUsage:
    return LLMUsage(
        model=total.model,
        prompt_tokens=total.prompt_tokens + delta.prompt_tokens,
        completion_tokens=total.completion_tokens + delta.completion_tokens,
        total_tokens=total.total_tokens + delta.total_tokens,
    )


def _is_retryable_api_error(exc: Exception) -> bool:
    if isinstance(exc, (TimeoutError, asyncio.TimeoutError)):
        return True
    if isinstance(exc, genai_errors.APIError):
        code = getattr(exc, "code", None)
        return code in _RETRYABLE_STATUS_CODES
    return False


class LLMClient:
    """Model abstraction layer for Gemini structured and text generation.

    All agent nodes must call this class rather than the Gemini SDK directly.
    """

    def __init__(
        self,
        settings: Settings,
        *,
        model: str | None = None,
        client: Any | None = None,
    ) -> None:
        self._settings = settings
        self.model = model or settings.gemini_model
        self._client = client

    def _get_client(self) -> Any:
        if self._client is not None:
            return self._client
        api_key = self._settings.gemini_api_key.get_secret_value().strip()
        if not api_key:
            raise ConfigurationError("GEMINI_API_KEY is not configured.")
        self._client = genai.Client(api_key=api_key)
        return self._client

    async def generate_structured[T: BaseModel](
        self,
        prompt: str,
        response_schema: type[T],
        *,
        system_instruction: str | None = None,
        temperature: float | None = None,
        max_retries: int | None = None,
    ) -> StructuredLLMResult[T]:
        """Generate and validate a Pydantic-structured response from Gemini.

        Pipeline:
        1. Call Gemini with response_mime_type='application/json' and response_schema.
        2. Validate output with Pydantic.
        3. If invalid, attempt JSON repair and re-validate.
        4. If still invalid, retry up to max_retries with validation error feedback.
        """
        retries = self._settings.gemini_max_retries if max_retries is None else max_retries
        temp = self._settings.gemini_temperature if temperature is None else temperature
        client = self._get_client()

        cumulative_usage = LLMUsage(model=self.model)
        current_prompt = prompt
        last_error: Exception | None = None

        for attempt in range(retries + 1):
            config = genai_types.GenerateContentConfig(
                temperature=temp,
                response_mime_type="application/json",
                response_schema=response_schema,
                system_instruction=system_instruction,
            )
            response = await self._call_with_backoff(
                client=client,
                contents=current_prompt,
                config=config,
                retries=retries,
            )
            cumulative_usage = _accumulate_usage(
                cumulative_usage, _extract_usage(response, self.model)
            )
            raw_text = (getattr(response, "text", None) or "").strip()

            try:
                validated = response_schema.model_validate_json(raw_text)
                return StructuredLLMResult(
                    data=validated,
                    usage=cumulative_usage,
                    repaired=False,
                    attempts=attempt + 1,
                )
            except ValidationError as exc:
                last_error = exc
                cleaned = _strip_code_fences(raw_text)
                try:
                    repaired_json = repair_json(cleaned)
                    validated = response_schema.model_validate_json(repaired_json)
                    logger.info(
                        "Repaired malformed LLM JSON output",
                        model=self.model,
                        schema=response_schema.__name__,
                        attempt=attempt + 1,
                    )
                    return StructuredLLMResult(
                        data=validated,
                        usage=cumulative_usage,
                        repaired=True,
                        attempts=attempt + 1,
                    )
                except Exception as repair_exc:
                    last_error = repair_exc
                    logger.warning(
                        "LLM structured output validation failed",
                        model=self.model,
                        schema=response_schema.__name__,
                        attempt=attempt + 1,
                        error=str(repair_exc),
                    )
                    if attempt < retries:
                        current_prompt = (
                            f"{prompt}\n\n"
                            f"Your previous JSON output failed validation with error: "
                            f"{repair_exc}. Return valid JSON matching the required schema."
                        )

        raise LLMOutputError(
            f"Failed to validate {response_schema.__name__} after {retries + 1} attempts: "
            f"{last_error}"
        )

    async def generate_text(
        self,
        prompt: str,
        *,
        system_instruction: str | None = None,
        temperature: float | None = None,
        max_retries: int | None = None,
    ) -> TextLLMResult:
        """Generate plain text from Gemini with bounded retries on transient errors."""
        retries = self._settings.gemini_max_retries if max_retries is None else max_retries
        temp = self._settings.gemini_temperature if temperature is None else temperature
        client = self._get_client()

        config = genai_types.GenerateContentConfig(
            temperature=temp,
            system_instruction=system_instruction,
        )
        response = await self._call_with_backoff(
            client=client,
            contents=prompt,
            config=config,
            retries=retries,
        )
        usage = _extract_usage(response, self.model)
        text = (getattr(response, "text", None) or "").strip()
        if not text:
            raise LLMOutputError("Gemini returned an empty text response.")
        return TextLLMResult(text=text, usage=usage, attempts=1)

    async def _call_with_backoff(
        self,
        *,
        client: Any,
        contents: str,
        config: genai_types.GenerateContentConfig,
        retries: int,
    ) -> Any:
        for attempt in range(retries + 1):
            try:
                return await asyncio.wait_for(
                    client.aio.models.generate_content(
                        model=self.model,
                        contents=contents,
                        config=config,
                    ),
                    timeout=self._settings.gemini_timeout_seconds,
                )
            except Exception as exc:
                if _is_retryable_api_error(exc) and attempt < retries:
                    delay = 0.5 * (2**attempt)
                    logger.warning(
                        "Retryable Gemini API error",
                        model=self.model,
                        attempt=attempt + 1,
                        delay_seconds=delay,
                        exc_type=type(exc).__name__,
                    )
                    await asyncio.sleep(delay)
                    continue
                if isinstance(exc, LLMError):
                    raise
                raise LLMError(f"Gemini API call failed: {type(exc).__name__}") from exc
