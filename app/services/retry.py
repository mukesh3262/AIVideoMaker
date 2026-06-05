"""Shared retry-with-backoff helper for flaky free APIs."""
import asyncio
import logging

from .. import config

log = logging.getLogger("aivideo")


async def with_retry(factory, label: str):
    """Run `await factory()` up to RETRY_ATTEMPTS times with backoff.

    `factory` is a zero-arg callable returning a fresh coroutine per attempt.
    Raises the last exception if every attempt fails.
    """
    last_exc = None
    for attempt in range(config.RETRY_ATTEMPTS):
        try:
            return await factory()
        except Exception as exc:  # noqa: BLE001 - network/API errors vary widely
            last_exc = exc
            wait = config.RETRY_BACKOFF[min(attempt, len(config.RETRY_BACKOFF) - 1)]
            log.warning("%s failed (attempt %d/%d): %s — retrying in %ss",
                        label, attempt + 1, config.RETRY_ATTEMPTS, exc, wait)
            if attempt < config.RETRY_ATTEMPTS - 1:
                await asyncio.sleep(wait)
    raise last_exc
