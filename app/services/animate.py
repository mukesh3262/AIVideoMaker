"""Real animation: image -> short motion clip via a free HF ZeroGPU space (LTX-Video).

gradio_client is synchronous, so calls run in a worker thread. ZeroGPU has a small
free daily quota and a queue — callers must treat failures as expected and fall
back to Ken Burns motion.
"""
import asyncio
import logging
import shutil
from pathlib import Path

from .. import config

log = logging.getLogger("aivideo")

_NEGATIVE = ("worst quality, inconsistent motion, blurry, jittery, distorted, "
             "watermark, text, logo")


def available() -> bool:
    return bool(config.HF_TOKEN)


async def animate_scene(image: Path, motion_prompt: str, aspect: str,
                        duration: float, seed: int, dest: Path) -> None:
    """Animate `image` into a clip of ~`duration` seconds at `dest` (mp4).

    Raises on any failure (quota, queue timeout, space down).
    """
    seconds = max(config.ANIM_MIN_SECONDS, min(config.ANIM_MAX_SECONDS, duration))
    width, height = config.ANIM_DIMS.get(aspect, config.ANIM_DIMS["16:9"])
    await asyncio.to_thread(_predict, image, motion_prompt, width, height,
                            seconds, seed, dest)
    if not dest.exists() or dest.stat().st_size < 10_000:
        raise ValueError("animation space returned an empty clip")


def _predict(image: Path, motion_prompt: str, width: int, height: int,
             seconds: float, seed: int, dest: Path) -> None:
    """Call the Wan 2.2 image-to-video space (/generate_video endpoint)."""
    from gradio_client import Client, handle_file  # import here: slow module

    client = Client(config.HF_VIDEO_SPACE, token=config.HF_TOKEN, verbose=False)
    result = client.predict(
        input_image=handle_file(str(image)),
        prompt=motion_prompt[:1000],
        steps=6,
        negative_prompt=_NEGATIVE,
        duration_seconds=seconds,
        guidance_scale=1,
        guidance_scale_2=1,
        seed=seed,
        randomize_seed=False,
        api_name="/generate_video",
    )
    video_path = result[0] if isinstance(result, (list, tuple)) else result
    if isinstance(video_path, dict):
        video_path = video_path.get("video") or video_path.get("path")
    shutil.move(video_path, dest)
