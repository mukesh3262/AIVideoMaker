"""Google Gemini provider: image generation + scene splitting (free tier key)."""
import base64
import json
import logging
from pathlib import Path

import httpx

from .. import config

log = logging.getLogger("aivideo")


def available() -> bool:
    return bool(config.GEMINI_API_KEY)


async def _generate_content(model: str, payload: dict) -> dict:
    url = f"{config.GEMINI_BASE}/{model}:generateContent"
    async with httpx.AsyncClient(timeout=config.HTTP_TIMEOUT) as client:
        resp = await client.post(
            url, json=payload,
            headers={"x-goog-api-key": config.GEMINI_API_KEY},
        )
        resp.raise_for_status()
        return resp.json()


async def generate_image(prompt: str, aspect: str, dest: Path) -> None:
    """Generate one image; raises on failure (caller handles retry/fallback)."""
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "responseModalities": ["IMAGE"],
            "imageConfig": {"aspectRatio": aspect},
        },
    }
    data = await _generate_content(config.GEMINI_IMAGE_MODEL, payload)
    for candidate in data.get("candidates", []):
        for part in candidate.get("content", {}).get("parts", []):
            inline = part.get("inlineData") or part.get("inline_data")
            if inline and inline.get("data"):
                dest.write_bytes(base64.b64decode(inline["data"]))
                return
    raise ValueError(f"Gemini returned no image: {json.dumps(data)[:300]}")


async def split_scenes_json(system_prompt: str, script: str) -> str:
    """Ask Gemini to split the script; returns the raw JSON text."""
    payload = {
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"parts": [{"text": script}]}],
        "generationConfig": {"responseMimeType": "application/json"},
    }
    data = await _generate_content(config.GEMINI_TEXT_MODEL, payload)
    try:
        return data["candidates"][0]["content"]["parts"][0]["text"]
    except (KeyError, IndexError) as exc:
        raise ValueError(f"Gemini returned no text: {json.dumps(data)[:300]}") from exc
