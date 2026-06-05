"""Cloudflare Workers AI image generation — free 10k neurons/day."""
import base64
import logging
from pathlib import Path

import httpx

from .. import config

log = logging.getLogger("aivideo")

_MAGIC = (b"\xff\xd8\xff", b"\x89PNG", b"RIFF")


def available() -> bool:
    return bool(config.CF_ACCOUNT_ID and config.CF_API_TOKEN)


async def generate_image(prompt: str, size: tuple[int, int], seed: int, dest: Path) -> None:
    """Generate one image; raises on failure (caller handles retry/fallback).

    Tries FLUX schnell first (square output — the ffmpeg chain crops to the
    target aspect), then SDXL-lightning with exact dimensions.
    """
    try:
        await _flux(prompt, seed, dest)
    except Exception as exc:  # noqa: BLE001
        log.warning("CF flux failed (%s), trying SDXL-lightning", exc)
        await _sdxl(prompt, size, dest)


def _headers() -> dict:
    return {"Authorization": f"Bearer {config.CF_API_TOKEN}"}


def _url(model: str) -> str:
    return config.CF_AI_RUN.format(account=config.CF_ACCOUNT_ID, model=model)


async def _flux(prompt: str, seed: int, dest: Path) -> None:
    async with httpx.AsyncClient(timeout=config.HTTP_TIMEOUT) as client:
        resp = await client.post(
            _url(config.CF_IMAGE_MODEL), headers=_headers(),
            json={"prompt": prompt[:2048], "steps": 8, "seed": seed},
        )
        resp.raise_for_status()
        data = resp.json()
    b64 = (data.get("result") or {}).get("image")
    if not data.get("success") or not b64:
        raise ValueError(f"CF flux returned no image: {str(data)[:300]}")
    dest.write_bytes(base64.b64decode(b64))


async def _sdxl(prompt: str, size: tuple[int, int], dest: Path) -> None:
    async with httpx.AsyncClient(timeout=config.HTTP_TIMEOUT) as client:
        resp = await client.post(
            _url(config.CF_IMAGE_MODEL_FALLBACK), headers=_headers(),
            json={"prompt": prompt[:2048], "width": size[0], "height": size[1]},
        )
        resp.raise_for_status()
        body = resp.content
    if len(body) < 5000 or not body.startswith(_MAGIC):
        raise ValueError(f"CF SDXL response is not an image ({len(body)} bytes)")
    dest.write_bytes(body)
