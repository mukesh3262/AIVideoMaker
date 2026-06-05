"""FastAPI app: routes, SSE progress stream, static serving."""
import asyncio
import json
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from . import config, pipeline, store
from .jobs import manager
from .models import GenerateRequest, JobStatus
from .services import animate, cloudflare, gemini, together
from .services.ffmpeg import ffmpeg_available
from .styles import STYLES
from .voices import VOICES

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("aivideo")

_ffmpeg_ok = False


# StaticFiles checks the directory at mount time — ensure dirs exist at import.
config.OUTPUT_DIR.mkdir(exist_ok=True)
config.WORK_DIR.mkdir(exist_ok=True)
config.BGM_DIR.mkdir(parents=True, exist_ok=True)


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _ffmpeg_ok
    _ffmpeg_ok = await ffmpeg_available()
    if not _ffmpeg_ok:
        log.error("ffmpeg/ffprobe not found — install with: sudo apt install -y ffmpeg")
    yield


app = FastAPI(title="AIVideo", lifespan=lifespan)


@app.get("/")
async def index():
    return FileResponse(config.STATIC_DIR / "index.html")


@app.get("/api/options")
async def options():
    bgm_files = sorted(
        f.name for f in config.BGM_DIR.glob("*")
        if f.suffix.lower() in (".mp3", ".m4a", ".wav", ".ogg")
    )
    return {
        "ffmpeg_ok": _ffmpeg_ok,
        "image_provider_ok": cloudflare.available() or together.available(),
        "text_provider_ok": gemini.available(),
        "animation_ok": animate.available(),
        "styles": [{"id": k, "label": v["label"]} for k, v in STYLES.items()],
        "voices": VOICES,
        "aspect_ratios": [{"id": k, "label": v["label"]} for k, v in config.ASPECT_RATIOS.items()],
        "bgm": bgm_files,
        "script_max_chars": config.SCRIPT_MAX_CHARS,
    }


@app.post("/api/generate", status_code=202)
async def generate(req: GenerateRequest):
    if not _ffmpeg_ok:
        raise HTTPException(503, "ffmpeg is not installed. Run: sudo apt install -y ffmpeg, then restart the server.")
    if req.style not in STYLES:
        raise HTTPException(422, "Unknown style.")
    if req.aspect not in config.ASPECT_RATIOS:
        raise HTTPException(422, "Unknown aspect ratio.")
    job = manager.create(req)
    manager.start(job, pipeline.run)
    return {"job_id": job.job_id}


@app.get("/api/jobs/{job_id}")
async def job_snapshot(job_id: str):
    job = manager.get(job_id)
    if not job:
        raise HTTPException(404, "Job not found.")
    return job.snapshot()


@app.get("/api/jobs/{job_id}/stream")
async def job_stream(job_id: str):
    job = manager.get(job_id)
    if not job:
        raise HTTPException(404, "Job not found.")

    async def event_source():
        q = manager.subscribe(job)
        try:
            while True:
                try:
                    snap = await asyncio.wait_for(q.get(), timeout=15)
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
                    continue
                yield f"data: {json.dumps(snap, ensure_ascii=False)}\n\n"
                if snap["status"] in (JobStatus.DONE.value, JobStatus.FAILED.value):
                    break
        finally:
            manager.unsubscribe(job, q)

    return StreamingResponse(event_source(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache"})


@app.get("/api/history")
async def history():
    return store.list_videos()


@app.delete("/api/history/{job_id}")
async def delete_history(job_id: str):
    if not store.delete_video(job_id):
        raise HTTPException(404, "Video not found.")
    return JSONResponse({"deleted": job_id})


@app.get("/api/download/{job_id}")
async def download(job_id: str):
    path = config.OUTPUT_DIR / f"{job_id}.mp4"
    if not path.is_file():
        raise HTTPException(404, "Video not found.")
    return FileResponse(path, media_type="video/mp4", filename=f"aivideo_{job_id}.mp4")


app.mount("/outputs", StaticFiles(directory=config.OUTPUT_DIR), name="outputs")
app.mount("/static", StaticFiles(directory=config.STATIC_DIR), name="static")
