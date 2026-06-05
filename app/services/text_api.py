"""Script -> scenes via Pollinations free text API, with rule-based fallback."""
import json
import logging
import re

import httpx

from .. import config
from ..models import Scene
from . import gemini
from .retry import with_retry

log = logging.getLogger("aivideo")

_SYSTEM_PROMPT = (
    "You split video scripts into scenes. Respond with ONLY a JSON array, no markdown. "
    "Each element: {\"narration\": <spoken text taken from the script, in its original "
    "language>, \"image_prompt\": <vivid concrete ENGLISH visual description of the scene, "
    "mention subjects, setting, mood; never include text or words to render in the image>, "
    "\"motion_prompt\": <one ENGLISH sentence describing the MOVEMENT happening in the scene, "
    "e.g. 'the boy runs across the park, camera follows him'>}. "
    f"Use between {config.MIN_SCENES} and {config.MAX_SCENES} scenes. "
    "Every sentence of the script must appear in exactly one narration."
)

# Sentence terminators incl. Devanagari danda
_SENT_SPLIT = re.compile(r"(?<=[.!?।])\s+")


async def split_scenes(script: str) -> tuple[list[Scene], bool]:
    """Return (scenes, used_fallback). Provider chain: Gemini -> Pollinations -> rules."""
    if gemini.available():
        try:
            scenes = await with_retry(lambda: _gemini_split(script), "scene split (Gemini)")
            return scenes, False
        except Exception as exc:  # noqa: BLE001
            log.warning("Gemini scene split failed, trying Pollinations: %s", exc)
    try:
        scenes = await with_retry(lambda: _llm_split(script), "scene split (Pollinations)")
        return scenes, False
    except Exception as exc:  # noqa: BLE001
        log.warning("LLM scene split failed, using rule-based fallback: %s", exc)
        return _rule_based_split(script), True


async def _gemini_split(script: str) -> list[Scene]:
    text = await gemini.split_scenes_json(_SYSTEM_PROMPT, script)
    return _scenes_from_json(text)


async def _llm_split(script: str) -> list[Scene]:
    payload = {
        "messages": [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": script},
        ],
        "model": "openai",
        "jsonMode": True,
    }
    async with httpx.AsyncClient(timeout=config.HTTP_TIMEOUT) as client:
        resp = await client.post(config.TEXT_API, json=payload)
        resp.raise_for_status()
        text = resp.text
    return _scenes_from_json(text)


def _scenes_from_json(text: str) -> list[Scene]:
    data = _parse_json_array(text)
    scenes = []
    for item in data:
        narration = str(item.get("narration", "")).strip()
        prompt = str(item.get("image_prompt", "")).strip()
        motion = str(item.get("motion_prompt", "")).strip()
        if narration:
            scenes.append(Scene(narration=narration, image_prompt=prompt or narration,
                                motion_prompt=motion))
    if not (1 <= len(scenes) <= config.MAX_SCENES * 2):
        raise ValueError(f"LLM returned {len(scenes)} scenes")
    return scenes[: config.MAX_SCENES]


def _parse_json_array(text: str) -> list[dict]:
    text = text.strip()
    # Strip markdown fences if present
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        # Some responses wrap the array in an object or prose; grab the first [...] block
        match = re.search(r"\[.*\]", text, re.DOTALL)
        if not match:
            raise
        data = json.loads(match.group(0))
    if isinstance(data, dict):  # e.g. {"scenes": [...]}
        for value in data.values():
            if isinstance(value, list):
                data = value
                break
    if not isinstance(data, list):
        raise ValueError("LLM response is not a JSON array")
    return data


def _rule_based_split(script: str) -> list[Scene]:
    """Group sentences into ~12-18 word scenes. Always works offline."""
    sentences = [s.strip() for s in _SENT_SPLIT.split(script.strip()) if s.strip()]
    if not sentences:
        sentences = [script.strip()]

    scenes: list[Scene] = []
    current: list[str] = []
    words = 0
    for sent in sentences:
        current.append(sent)
        words += len(sent.split())
        if words >= 14:
            scenes.append(_scene_from(current))
            current, words = [], 0
    if current:
        scenes.append(_scene_from(current))

    # Merge overflow into the last scene if we exceeded the cap
    if len(scenes) > config.MAX_SCENES:
        head = scenes[: config.MAX_SCENES - 1]
        tail = " ".join(s.narration for s in scenes[config.MAX_SCENES - 1:])
        head.append(Scene(narration=tail, image_prompt=tail))
        scenes = head
    return scenes


def _scene_from(sentences: list[str]) -> Scene:
    text = " ".join(sentences)
    return Scene(narration=text, image_prompt=text)
