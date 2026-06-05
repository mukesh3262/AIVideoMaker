"""In-process job registry. Single-user tool: a dict + asyncio tasks is enough."""
import asyncio
import logging
import uuid

from .models import GenerateRequest, JobState

log = logging.getLogger("aivideo")

MAX_CONCURRENT_JOBS = 1  # protect the small disk / CPU


class JobManager:
    def __init__(self):
        self.jobs: dict[str, JobState] = {}
        self._semaphore = asyncio.Semaphore(MAX_CONCURRENT_JOBS)

    def create(self, request: GenerateRequest) -> JobState:
        job = JobState(job_id=uuid.uuid4().hex[:12], request=request)
        self.jobs[job.job_id] = job
        return job

    def get(self, job_id: str) -> JobState | None:
        return self.jobs.get(job_id)

    def start(self, job: JobState, pipeline_run) -> None:
        async def _guarded():
            async with self._semaphore:
                try:
                    await pipeline_run(job)
                except Exception:  # noqa: BLE001 - pipeline sets FAILED itself; belt & braces
                    log.exception("Job %s crashed", job.job_id)
        asyncio.create_task(_guarded())

    def subscribe(self, job: JobState) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=200)
        job.subscribers.append(q)
        q.put_nowait(job.snapshot())  # immediate current state
        return q

    def unsubscribe(self, job: JobState, q: asyncio.Queue) -> None:
        if q in job.subscribers:
            job.subscribers.remove(q)


manager = JobManager()
