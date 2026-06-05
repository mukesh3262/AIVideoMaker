"""SQLite-backed history of generated videos."""
import sqlite3
import time

from . import config

_SCHEMA = """
CREATE TABLE IF NOT EXISTS videos (
    job_id     TEXT PRIMARY KEY,
    title      TEXT NOT NULL,
    style      TEXT NOT NULL,
    voice      TEXT NOT NULL,
    aspect     TEXT NOT NULL,
    duration   REAL NOT NULL DEFAULT 0,
    warnings   TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL
);
"""


def _conn() -> sqlite3.Connection:
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute(_SCHEMA)
    return conn


def add_video(job_id: str, title: str, style: str, voice: str, aspect: str,
              duration: float, warnings: list[str]) -> None:
    with _conn() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO videos VALUES (?,?,?,?,?,?,?,?)",
            (job_id, title, style, voice, aspect, duration, "; ".join(warnings), time.time()),
        )


def list_videos() -> list[dict]:
    with _conn() as conn:
        rows = conn.execute("SELECT * FROM videos ORDER BY created_at DESC").fetchall()
    return [
        {
            **dict(row),
            "video_url": f"/outputs/{row['job_id']}.mp4",
            "thumb_url": f"/outputs/{row['job_id']}.jpg",
        }
        for row in rows
    ]


def delete_video(job_id: str) -> bool:
    with _conn() as conn:
        cur = conn.execute("DELETE FROM videos WHERE job_id = ?", (job_id,))
    for suffix in (".mp4", ".jpg", ".json"):
        path = config.OUTPUT_DIR / f"{job_id}{suffix}"
        path.unlink(missing_ok=True)
    return cur.rowcount > 0
