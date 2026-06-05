"""Pydantic request models and in-memory job state."""
from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class GenerateRequest(BaseModel):
    script: str = Field(min_length=10, max_length=5000)
    style: str = "cartoon"
    voice: str = "en-US-AriaNeural"
    aspect: str = "16:9"
    bgm: str = ""  # filename inside static/bgm/ or "" for none
    title: str = ""
    animate: bool = False  # real animation (HF space) vs Ken Burns camera motion


class JobStatus(str, Enum):
    QUEUED = "queued"
    PLANNING = "planning"
    IMAGES = "images"
    NARRATION = "narration"
    RENDERING_CLIPS = "rendering_clips"
    ASSEMBLING = "assembling"
    DONE = "done"
    FAILED = "failed"


# Stage weight ranges for coarse percent: (start%, end%)
STAGE_WEIGHTS = {
    JobStatus.QUEUED: (0, 0),
    JobStatus.PLANNING: (0, 5),
    JobStatus.IMAGES: (5, 45),
    JobStatus.NARRATION: (45, 65),
    JobStatus.RENDERING_CLIPS: (65, 90),
    JobStatus.ASSEMBLING: (90, 99),
    JobStatus.DONE: (100, 100),
    JobStatus.FAILED: (0, 0),
}


@dataclass
class Scene:
    narration: str
    image_prompt: str
    motion_prompt: str = ""  # action description for image-to-video (falls back to image_prompt)
    image_path: Optional[str] = None
    audio_path: Optional[str] = None
    duration: float = 0.0
    degraded: list = field(default_factory=list)  # e.g. ["image", "tts"]


@dataclass
class JobState:
    job_id: str
    request: GenerateRequest
    status: JobStatus = JobStatus.QUEUED
    scene_index: int = 0
    total_scenes: int = 0
    message: str = "Queued"
    error: str = ""
    warnings: list = field(default_factory=list)
    created_at: float = field(default_factory=time.time)
    video_url: str = ""
    thumb_url: str = ""
    subscribers: list = field(default_factory=list)  # asyncio.Queue per SSE client

    @property
    def percent(self) -> int:
        lo, hi = STAGE_WEIGHTS[self.status]
        if self.total_scenes and hi > lo:
            return int(lo + (hi - lo) * min(self.scene_index, self.total_scenes) / self.total_scenes)
        return lo

    def snapshot(self) -> dict:
        return {
            "job_id": self.job_id,
            "status": self.status.value,
            "scene": self.scene_index,
            "total": self.total_scenes,
            "message": self.message,
            "percent": self.percent,
            "error": self.error,
            "warnings": self.warnings,
            "video_url": self.video_url,
            "thumb_url": self.thumb_url,
        }

    def publish(self, status: JobStatus | None = None, message: str | None = None,
                scene_index: int | None = None, total_scenes: int | None = None):
        if status is not None:
            self.status = status
        if message is not None:
            self.message = message
        if scene_index is not None:
            self.scene_index = scene_index
        if total_scenes is not None:
            self.total_scenes = total_scenes
        snap = self.snapshot()
        for q in list(self.subscribers):
            try:
                q.put_nowait(snap)
            except asyncio.QueueFull:
                pass
