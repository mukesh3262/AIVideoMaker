"""Voiceover via edge-tts (free Microsoft neural voices)."""
import logging
from pathlib import Path

import edge_tts

from .ffmpeg import probe_duration
from .retry import with_retry

log = logging.getLogger("aivideo")


async def narrate(text: str, voice: str, dest: Path) -> float:
    """Synthesize `text` to mp3 at `dest`; return duration in seconds.

    Returns 0.0 if synthesis failed permanently (caller falls back to silent clip).
    """
    try:
        await with_retry(lambda: _synthesize(text, voice, dest), "edge-tts")
    except Exception as exc:  # noqa: BLE001
        log.error("TTS failed permanently: %s", exc)
        return 0.0
    return await probe_duration(dest)


async def _synthesize(text: str, voice: str, dest: Path) -> None:
    communicate = edge_tts.Communicate(text, voice)
    await communicate.save(str(dest))
    if not dest.exists() or dest.stat().st_size < 1000:
        raise ValueError("edge-tts produced empty audio")
