"""All ffmpeg/ffprobe invocations: probing, Ken Burns clips, SRT, final assembly."""
import asyncio
import logging
import math
import re
from pathlib import Path

from .. import config

log = logging.getLogger("aivideo")


class FFmpegError(RuntimeError):
    pass


async def _run(*args: str) -> str:
    """Run a subprocess; raise FFmpegError with trimmed stderr on failure."""
    proc = await asyncio.create_subprocess_exec(
        *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
    )
    stdout, stderr = await proc.communicate()
    if proc.returncode != 0:
        raise FFmpegError(f"{args[0]} failed: ...{stderr.decode(errors='replace')[-2000:]}")
    return stdout.decode(errors="replace")


async def ffmpeg_available() -> bool:
    try:
        await _run("ffmpeg", "-version")
        await _run("ffprobe", "-version")
        return True
    except (FFmpegError, FileNotFoundError):
        return False


async def probe_duration(path: Path) -> float:
    out = await _run(
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-of", "csv=p=0", str(path),
    )
    try:
        return float(out.strip())
    except ValueError:
        return 0.0


async def make_placeholder_image(scene_index: int, size: tuple[int, int], dest: Path) -> None:
    """Solid dark frame used when image generation fails; narration still shows via subtitles."""
    w, h = size
    await _run(
        "ffmpeg", "-y",
        "-f", "lavfi", "-i", f"color=c=0x2b2d42:s={w}x{h}:d=1",
        "-frames:v", "1", str(dest),
    )


# --- Ken Burns motion variants, rotated per scene for variety -----------------

def _motion(scene_index: int, frames: int) -> tuple[str, str, str]:
    """Return (z, x, y) zoompan expressions."""
    center_x = "iw/2-(iw/zoom/2)"
    center_y = "ih/2-(ih/zoom/2)"
    variant = scene_index % 4
    if variant == 0:  # slow zoom in, centered
        return ("min(zoom+0.0015,1.5)", center_x, center_y)
    if variant == 1:  # zoom out from 1.5x
        return (f"if(lte(on,1),1.5,max(1.0,zoom-0.0015))", center_x, center_y)
    if variant == 2:  # pan left -> right at fixed 1.2x
        return ("1.2", f"(iw-iw/zoom)*on/{max(frames - 1, 1)}", center_y)
    # pan top -> bottom at fixed 1.2x
    return ("1.2", center_x, f"(ih-ih/zoom)*on/{max(frames - 1, 1)}")


async def render_scene_clip(image: Path, audio: Path | None, duration: float,
                            size: tuple[int, int], scene_index: int, dest: Path) -> None:
    """One Ken Burns clip: still image + narration audio, length = audio duration.

    All clips share identical codec params so the concat demuxer can join them.
    """
    w, h = size
    frames = max(int(math.ceil(duration * config.FPS)), config.FPS)  # >= 1s
    z, x, y = _motion(scene_index, frames)

    # Pre-upscale 8x before zoompan: pan coords are integers on the INPUT grid,
    # so a large input is the standard anti-jitter trick.
    big_w, big_h = w * 8, h * 8
    vf = (
        f"scale={big_w}:{big_h}:force_original_aspect_ratio=increase,"
        f"crop={big_w}:{big_h},"
        f"zoompan=z='{z}':x='{x}':y='{y}':d={frames}:fps={config.FPS}:s={w}x{h},"
        f"format=yuv420p"
    )

    audio_args = (
        ["-i", str(audio)] if audio
        else ["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100"]
    )
    await _run(
        "ffmpeg", "-y",
        "-loop", "1", "-i", str(image),
        *audio_args,
        "-filter_complex", f"[0:v]{vf}[v]",
        "-map", "[v]", "-map", "1:a",
        "-c:v", "libx264", "-preset", config.PRESET, "-crf", str(config.CRF),
        "-r", str(config.FPS), "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2",
        "-t", f"{duration:.3f}",
        "-threads", "4",
        str(dest),
    )
    if not dest.exists() or dest.stat().st_size == 0:
        raise FFmpegError(f"clip {dest.name} was not produced")


async def render_animated_clip(video_in: Path, audio: Path | None, duration: float,
                               size: tuple[int, int], dest: Path) -> None:
    """Fit a generated motion clip to the scene: resize/crop to the video size,
    freeze the last frame if narration outlasts the clip, trim if shorter.
    Codec params identical to render_scene_clip so the concat demuxer works."""
    w, h = size
    vf = (
        f"scale={w}:{h}:force_original_aspect_ratio=increase,"
        f"crop={w}:{h},fps={config.FPS},"
        f"tpad=stop_mode=clone:stop_duration={config.ANIM_MAX_PAD},"
        f"format=yuv420p"
    )
    audio_args = (
        ["-i", str(audio)] if audio
        else ["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100"]
    )
    await _run(
        "ffmpeg", "-y",
        "-i", str(video_in),
        *audio_args,
        "-filter_complex", f"[0:v]{vf}[v]",
        "-map", "[v]", "-map", "1:a",
        "-c:v", "libx264", "-preset", config.PRESET, "-crf", str(config.CRF),
        "-r", str(config.FPS), "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2",
        "-t", f"{duration:.3f}",
        "-threads", "4",
        str(dest),
    )
    if not dest.exists() or dest.stat().st_size == 0:
        raise FFmpegError(f"animated clip {dest.name} was not produced")


# --- Subtitles -----------------------------------------------------------------

def _srt_time(seconds: float) -> str:
    ms = int(round(seconds * 1000))
    h, rem = divmod(ms, 3600_000)
    m, rem = divmod(rem, 60_000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def write_srt(scenes, dest: Path, max_words: int = 8) -> None:
    """One SRT for the whole video; long narrations split into ~max_words chunks
    with time distributed proportionally to word count."""
    entries = []
    cursor = 0.0
    for scene in scenes:
        words = scene.narration.split()
        chunks = [words[i:i + max_words] for i in range(0, len(words), max_words)] or [[]]
        total_words = max(len(words), 1)
        start = cursor
        for chunk in chunks:
            dur = scene.duration * len(chunk) / total_words
            entries.append((start, start + dur, " ".join(chunk)))
            start += dur
        cursor += scene.duration
    lines = []
    for i, (start, end, text) in enumerate(e for e in entries if e[2].strip()):
        lines.append(f"{i + 1}\n{_srt_time(start)} --> {_srt_time(end)}\n{text}\n")
    dest.write_text("\n".join(lines), encoding="utf-8")


# --- Final assembly --------------------------------------------------------------

def _escape_filter_path(path: Path) -> str:
    # Escape chars meaningful inside an ffmpeg filter argument
    return str(path).replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")


async def assemble(clips: list[Path], srt: Path, font_name: str,
                   bgm: Path | None, work_dir: Path, dest: Path) -> None:
    """Concat clips + burn subtitles + optional ducked background music."""
    concat_file = work_dir / "concat.txt"
    concat_file.write_text(
        "".join(f"file '{c}'\n" for c in clips), encoding="utf-8"
    )
    style = (
        f"FontName={font_name},FontSize=18,PrimaryColour=&H00FFFFFF,"
        f"OutlineColour=&H00000000,BorderStyle=1,Outline=2,Shadow=0,"
        f"Alignment=2,MarginV=40"
    )
    sub_filter = f"subtitles='{_escape_filter_path(srt)}':force_style='{style}'"

    cmd = ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_file)]
    if bgm:
        cmd += ["-stream_loop", "-1", "-i", str(bgm)]
        filter_complex = (
            f"[0:v]{sub_filter}[v];"
            f"[1:a]volume={config.BGM_VOLUME}[bg];"
            f"[0:a][bg]amix=inputs=2:duration=first:dropout_transition=2[a]"
        )
        cmd += ["-filter_complex", filter_complex, "-map", "[v]", "-map", "[a]"]
    else:
        cmd += ["-filter_complex", f"[0:v]{sub_filter}[v]", "-map", "[v]", "-map", "0:a"]

    cmd += [
        "-c:v", "libx264", "-preset", config.PRESET, "-crf", str(config.CRF),
        "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "160k",
        "-movflags", "+faststart",
        "-threads", "0",
        str(dest),
    ]
    await _run(*cmd)
    if not dest.exists() or dest.stat().st_size == 0:
        raise FFmpegError("final video was not produced")
