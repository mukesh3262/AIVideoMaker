"""Orchestrates the six pipeline stages for one job."""
import asyncio
import json
import logging
import re
import shutil
from pathlib import Path

from . import config, store
from .models import JobState, JobStatus
from .services import animate, ffmpeg, images, text_api, tts
from .styles import style_suffix
from .voices import subtitle_font

log = logging.getLogger("aivideo")


async def run(job: JobState) -> None:
    req = job.request
    work = config.WORK_DIR / job.job_id
    work.mkdir(parents=True, exist_ok=True)
    aspect = config.ASPECT_RATIOS.get(req.aspect, config.ASPECT_RATIOS["16:9"])
    img_size, video_size = aspect["img"], aspect["video"]

    try:
        _check_disk()

        # Stage 1 — script -> scenes
        job.publish(JobStatus.PLANNING, "Splitting script into scenes…")
        scenes, used_fallback = await text_api.split_scenes(req.script)
        if used_fallback:
            job.warnings.append("AI scene planner unavailable — used sentence-based scene split.")
        job.publish(total_scenes=len(scenes), message=f"Planned {len(scenes)} scenes")

        # Stage 2 — images (bounded concurrency; Pollinations rate-limits)
        job.publish(JobStatus.IMAGES, "Generating images…", scene_index=0)
        sem = asyncio.Semaphore(config.IMAGE_CONCURRENCY)
        done_count = 0

        async def gen_image(i, scene):
            nonlocal done_count
            dest = work / f"scene_{i}.jpg"
            async with sem:
                ok = await images.generate_image(
                    scene.image_prompt, style_suffix(req.style), img_size, i, dest)
            if not ok:
                await ffmpeg.make_placeholder_image(i, img_size, dest)
                scene.degraded.append("image")
                job.warnings.append(f"Scene {i + 1}: image generation failed, used placeholder.")
            scene.image_path = str(dest)
            done_count += 1
            job.publish(scene_index=done_count,
                        message=f"Generating image {done_count}/{len(scenes)}")

        await asyncio.gather(*(gen_image(i, s) for i, s in enumerate(scenes)))

        # Stage 3 — narration
        job.publish(JobStatus.NARRATION, "Creating voiceover…", scene_index=0)
        for i, scene in enumerate(scenes):
            dest = work / f"scene_{i}.mp3"
            duration = await tts.narrate(scene.narration, req.voice, dest)
            if duration > 0:
                scene.audio_path = str(dest)
                scene.duration = duration
            else:
                scene.audio_path = None
                scene.duration = config.SILENT_SCENE_SECONDS
                scene.degraded.append("tts")
                job.warnings.append(f"Scene {i + 1}: voiceover failed, scene is silent.")
            job.publish(scene_index=i + 1, message=f"Narrating {i + 1}/{len(scenes)}")

        # Stage 4 — scene clips: real animation (HF space) or Ken Burns camera motion.
        # Sequential: ZeroGPU allows one job at a time; encodes use several threads anyway.
        use_animation = req.animate and animate.available()
        if req.animate and not animate.available():
            job.warnings.append("Real animation needs an HF_TOKEN in .env — used camera motion.")
        job.publish(JobStatus.RENDERING_CLIPS, "Rendering scene clips…", scene_index=0)
        clips = []
        for i, scene in enumerate(scenes):
            clip = work / f"clip_{i}.mp4"
            audio = Path(scene.audio_path) if scene.audio_path else None
            image = work / f"scene_{i}.jpg"
            animated = False
            if use_animation and "image" not in scene.degraded:
                job.publish(scene_index=i,
                            message=f"Animating scene {i + 1}/{len(scenes)} (1–5 min)…")
                raw = work / f"anim_{i}.mp4"
                try:
                    await animate.animate_scene(
                        image, scene.motion_prompt or scene.image_prompt,
                        req.aspect, scene.duration, i, raw)
                    await ffmpeg.render_animated_clip(
                        raw, audio, scene.duration, video_size, clip)
                    animated = True
                except Exception as exc:  # noqa: BLE001 - quota/queue/space failures expected
                    log.warning("Animation failed for scene %d, using camera motion: %s", i, exc)
                    if "ZeroGPU quota" in str(exc):
                        # Daily free GPU quota is gone — skip animation for the rest
                        # of the scenes instead of burning time on doomed attempts.
                        use_animation = False
                        retry = re.search(r"Try again in [\d:]+", str(exc))
                        job.warnings.append(
                            f"Free GPU quota for today ran out at scene {i + 1} — remaining "
                            f"scenes use camera motion. {retry.group(0) if retry else ''}".strip())
                    else:
                        job.warnings.append(f"Scene {i + 1}: animation unavailable, used camera motion.")
            if not animated:
                await ffmpeg.render_scene_clip(
                    image, audio, scene.duration, video_size, i, clip)
            clips.append(clip)
            job.publish(scene_index=i + 1, message=f"Rendering clip {i + 1}/{len(scenes)}")

        # Stage 5 — subtitles
        srt = work / "subs.srt"
        ffmpeg.write_srt(scenes, srt)

        # Stage 6 — final assembly
        job.publish(JobStatus.ASSEMBLING, "Assembling final video…")
        bgm_path = None
        if req.bgm:
            candidate = config.BGM_DIR / req.bgm
            if candidate.is_file() and candidate.suffix.lower() in (".mp3", ".m4a", ".wav", ".ogg"):
                bgm_path = candidate
        final = config.OUTPUT_DIR / f"{job.job_id}.mp4"
        await ffmpeg.assemble(clips, srt, subtitle_font(req.voice), bgm_path, work, final)

        # Persist: thumbnail, sidecar, history row; then reclaim scratch space.
        shutil.copyfile(work / "scene_0.jpg", config.OUTPUT_DIR / f"{job.job_id}.jpg")
        duration = await ffmpeg.probe_duration(final)
        title = req.title.strip() or req.script.strip()[:60]
        meta = {
            "job_id": job.job_id, "title": title, "style": req.style,
            "voice": req.voice, "aspect": req.aspect, "duration": duration,
            "warnings": job.warnings,
            "scenes": [{"narration": s.narration, "image_prompt": s.image_prompt,
                        "duration": s.duration, "degraded": s.degraded} for s in scenes],
        }
        (config.OUTPUT_DIR / f"{job.job_id}.json").write_text(
            json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        store.add_video(job.job_id, title, req.style, req.voice, req.aspect,
                        duration, job.warnings)
        shutil.rmtree(work, ignore_errors=True)

        job.video_url = f"/outputs/{job.job_id}.mp4"
        job.thumb_url = f"/outputs/{job.job_id}.jpg"
        job.publish(JobStatus.DONE, "Video ready!")

    except Exception as exc:  # noqa: BLE001
        log.exception("Job %s failed", job.job_id)
        job.error = str(exc)[:2000]
        job.publish(JobStatus.FAILED, f"Failed: {job.error}")
        # keep work dir for debugging


def _check_disk() -> None:
    free = shutil.disk_usage(config.BASE_DIR).free
    if free < config.MIN_FREE_DISK_BYTES:
        raise RuntimeError(
            f"Not enough disk space: {free // 1024**2} MB free, "
            f"need at least {config.MIN_FREE_DISK_BYTES // 1024**2} MB. "
            "Delete old videos from History to reclaim space."
        )
