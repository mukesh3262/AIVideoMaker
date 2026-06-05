"""Together.ai image generation — free FLUX.1-schnell model."""
import base64
import logging
from pathlib import Path

import httpx

from .. import config

log = logging.getLogger("aivideo")


def available() -> bool:
    return bool(config.TOGETHER_API_KEY)


async def generate_image(prompt: str, size: tuple[int, int], seed: int, dest: Path) -> None:
    """Generate one image; raises on failure (caller handles retry/fallback)."""
    payload = {
        "model": config.TOGETHER_IMAGE_MODEL,
        "prompt": prompt,
        "width": size[0],
        "height": size[1],
        "steps": 4,  # schnell-free maximum
        "n": 1,
        "seed": seed,
        "response_format": "b64_json",
    }
    async with httpx.AsyncClient(timeout=config.HTTP_TIMEOUT) as client:
        resp = await client.post(
            config.TOGETHER_IMAGE_API, json=payload,
            headers={"Authorization": f"Bearer {config.TOGETHER_API_KEY}"},
        )
        resp.raise_for_status()
        data = resp.json()
    b64 = data.get("data", [{}])[0].get("b64_json")
    if not b64:
        raise ValueError(f"Together returned no image: {str(data)[:300]}")
    dest.write_bytes(base64.b64decode(b64))
