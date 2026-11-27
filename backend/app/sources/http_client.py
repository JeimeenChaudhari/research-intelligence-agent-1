"""Resilient async HTTP transport with rate limiting, retries, and TTL cache."""

import asyncio
import time
from typing import Any

import httpx
import structlog

from app.sources.base import SourceClientError

logger = structlog.get_logger(__name__)

_RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}


class AsyncRateLimiter:
    """Enforces a minimum interval between requests for a single provider."""

    def __init__(self, requests_per_second: float) -> None:
        self._min_interval = 1.0 / requests_per_second if requests_per_second > 0 else 0.0
        self._last_request_at = 0.0
        self._lock = asyncio.Lock()

    async def acquire(self) -> None:
        """Wait if necessary to respect the configured request rate."""
        if self._min_interval <= 0:
            return
        async with self._lock:
            now = time.monotonic()
            elapsed = now - self._last_request_at
            if elapsed < self._min_interval:
                await asyncio.sleep(self._min_interval - elapsed)
            self._last_request_at = time.monotonic()


class TTLCache:
    """Simple in-process dictionary cache with per-entry TTL."""

    def __init__(self, ttl_seconds: int = 3600) -> None:
        self._ttl = ttl_seconds
        self._store: dict[str, tuple[float, Any]] = {}

    def get(self, key: str) -> Any | None:
        """Return cached value if present and not expired, else None."""
        if self._ttl <= 0:
            return None
        entry = self._store.get(key)
        if entry is None:
            return None
        expires_at, value = entry
        if time.monotonic() >= expires_at:
            self._store.pop(key, None)
            return None
        return value

    def set(self, key: str, value: Any) -> None:
        """Store a value with the configured TTL."""
        if self._ttl <= 0:
            return
        self._store[key] = (time.monotonic() + self._ttl, value)


class ResilientSourceTransport:
    """Shared async HTTP transport with rate limiting, bounded retries, and caching."""

    def __init__(
        self,
        *,
        provider: str,
        rate_limit_per_sec: float,
        timeout_seconds: float = 15.0,
        max_retries: int = 3,
        cache_ttl_seconds: int = 3600,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.provider = provider
        self._rate_limiter = AsyncRateLimiter(rate_limit_per_sec)
        self._timeout = timeout_seconds
        self._max_retries = max_retries
        self._cache = TTLCache(ttl_seconds=cache_ttl_seconds)
        self._external_client = http_client

    async def get(
        self,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        cache_key: str | None = None,
        allow_404: bool = False,
    ) -> httpx.Response | None:
        """Execute a GET request with caching, rate limiting, and bounded retries.

        Returns None if allow_404=True and the server responds with 404.
        Raises SourceClientError on permanent 4xx errors or exhausted retries.
        """
        if cache_key is not None:
            cached = self._cache.get(cache_key)
            if cached is not None:
                return cached

        last_error: Exception | None = None
        for attempt in range(self._max_retries + 1):
            await self._rate_limiter.acquire()
            try:
                response = await self._send_once(url, params=params, headers=headers)
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_error = exc
                if attempt < self._max_retries:
                    await asyncio.sleep(0.5 * (2**attempt))
                    continue
                raise SourceClientError(
                    self.provider,
                    f"Request failed after {self._max_retries + 1} attempts: {type(exc).__name__}",
                ) from exc

            if allow_404 and response.status_code == 404:
                return None

            if response.status_code in _RETRYABLE_STATUS_CODES:
                if attempt < self._max_retries:
                    retry_after = _parse_retry_after(response.headers.get("Retry-After"))
                    delay = retry_after if retry_after is not None else 0.5 * (2**attempt)
                    logger.warning(
                        "Retryable source response",
                        provider=self.provider,
                        status_code=response.status_code,
                        attempt=attempt + 1,
                        delay_seconds=delay,
                    )
                    await asyncio.sleep(delay)
                    continue
                raise SourceClientError(
                    self.provider,
                    f"HTTP {response.status_code} after {self._max_retries + 1} attempts",
                    status_code=502,
                )

            if response.status_code >= 400:
                raise SourceClientError(
                    self.provider,
                    f"HTTP {response.status_code} error",
                    status_code=502,
                )

            if cache_key is not None:
                self._cache.set(cache_key, response)
            return response

        raise SourceClientError(  # pragma: no cover
            self.provider, f"Unexpected failure: {last_error}"
        )

    async def _send_once(
        self,
        url: str,
        *,
        params: dict[str, Any] | None,
        headers: dict[str, str] | None,
    ) -> httpx.Response:
        if self._external_client is not None:
            return await self._external_client.get(
                url,
                params=params,
                headers=headers,
                timeout=self._timeout,
            )
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            return await client.get(url, params=params, headers=headers)


def _parse_retry_after(value: str | None) -> float | None:
    if not value:
        return None
    try:
        seconds = float(value)
        return max(0.0, min(seconds, 10.0))
    except ValueError:
        return None
