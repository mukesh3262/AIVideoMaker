"""Scene image generation. Provider chain: Gemini (free key) -> Pollinations (keyless)."""
import logging
import urllib.parse
from pathlib import Path

import httpx

from .. import config
from . import cloudflare, together
from .retry import with_retry

log = logging.getLogger("aivideo")

_MAGIC = (b"\xff\xd8\xff", b"\x89PNG", b"RIFF")  # jpeg, png, webp


async def generate_image(prompt: str, style_suffix: str,
                         size: tuple[int, int], seed: int, dest: Path) -> bool:
    """Generate one scene image to `dest`. Returns False if every provider failed."""
    full_prompt = f"{prompt}, {style_suffix}"

    if cloudflare.available():
        try:
            await with_retry(
                lambda: cloudflare.generate_image(full_prompt, size, seed, dest),
                f"cloudflare image scene#{seed}")
            return True
        except Exception as exc:  # noqa: BLE001
            log.warning("Cloudflare image failed for scene %d, trying next provider: %s", seed, exc)

    if together.available():
        try:
            await with_retry(
                lambda: together.generate_image(full_prompt, size, seed, dest),
                f"together image scene#{seed}")
            return True
        except Exception as exc:  # noqa: BLE001
            log.warning("Together image failed for scene %d, trying Pollinations: %s", seed, exc)

    try:
        await with_retry(
            lambda: _pollinations_fetch(full_prompt, size, seed, dest),
            f"pollinations image scene#{seed}")
        return True
    except Exception as exc:  # noqa: BLE001
        log.error("Image generation failed permanently for scene %d: %s", seed, exc)
        return False


async def _pollinations_fetch(full_prompt: str, size: tuple[int, int],
                              seed: int, dest: Path) -> None:
    url = config.IMAGE_API.format(prompt=urllib.parse.quote(full_prompt[:800]))
    params = {"width": size[0], "height": size[1], "nologo": "true", "seed": seed}
    async with httpx.AsyncClient(timeout=config.HTTP_TIMEOUT, follow_redirects=True) as client:
        resp = await client.get(url, params=params)
        resp.raise_for_status()
        body = resp.content
    if len(body) < 5000 or not body.startswith(_MAGIC):
        raise ValueError(f"response is not a valid image ({len(body)} bytes)")
    dest.write_bytes(body)
