"""Web server: API tạo job tải + phục vụ file đã tải."""
from __future__ import annotations

import asyncio
import contextlib
from pathlib import Path
from urllib.parse import quote

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import config
from .archive import available_formats
from .downloader import (
    AUDIO_BITRATES,
    AUDIO_FORMATS,
    VIDEO_QUALITIES,
    JobManager,
    JobOptions,
    ValidationError,
)

STATIC_DIR = Path(__file__).parent / "static"

manager = JobManager()


async def _cleanup_loop() -> None:
    while True:
        await asyncio.sleep(300)
        manager.cleanup_expired()


@contextlib.asynccontextmanager
async def lifespan(_: FastAPI):
    task = asyncio.create_task(_cleanup_loop())
    yield
    task.cancel()


app = FastAPI(title="VSV Downloader", lifespan=lifespan)


class JobRequest(BaseModel):
    urls: list[str] = Field(..., description="Danh sách link YouTube/Facebook")
    mode: str = "audio"
    audio_format: str = "mp3"
    audio_bitrate: str = "192"
    video_quality: str = "best"
    archive: str = "zip"
    playlist: bool = False


def _job_payload(job) -> dict:
    data = job.to_dict()
    base = f"/files/{job.id}"
    for item in data["items"]:
        item["links"] = [{"name": f, "url": f"{base}/{quote(f)}"} for f in item["files"]]
    data["archive_url"] = f"{base}/{quote(job.archive_file)}" if job.archive_file else None
    data["expires_in"] = config.JOB_TTL_SECONDS
    return data


@app.get("/api/capabilities")
def capabilities() -> dict:
    return {
        "archive_formats": available_formats(),
        "audio_formats": sorted(AUDIO_FORMATS),
        "audio_bitrates": sorted(AUDIO_BITRATES, key=int),
        "video_qualities": VIDEO_QUALITIES,
        "max_urls": config.MAX_URLS_PER_JOB,
        "allowed_domains": config.ALLOWED_DOMAINS,
    }


@app.post("/api/jobs", status_code=201)
def create_job(req: JobRequest) -> dict:
    opts = JobOptions(
        mode=req.mode,
        audio_format=req.audio_format,
        audio_bitrate=req.audio_bitrate,
        video_quality=req.video_quality,
        archive=req.archive,
        playlist=req.playlist,
    )
    if opts.archive not in ("none", *available_formats()):
        raise HTTPException(400, f"Máy chủ chưa cài công cụ nén '{opts.archive}'")
    try:
        job = manager.create(req.urls, opts)
    except ValidationError as e:
        raise HTTPException(400, str(e)) from e
    return _job_payload(job)


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str) -> dict:
    job = manager.get(job_id)
    if not job:
        raise HTTPException(404, "Không tìm thấy job (có thể đã hết hạn)")
    return _job_payload(job)


@app.get("/files/{job_id}/{filename}")
def download_file(job_id: str, filename: str):
    job = manager.get(job_id)
    if not job:
        raise HTTPException(404, "Không tìm thấy job (có thể đã hết hạn)")
    path = (job.dir / filename).resolve()
    # Chặn path traversal
    if path.parent != job.dir.resolve() or not path.is_file():
        raise HTTPException(404, "Không tìm thấy file")
    return FileResponse(path, filename=path.name)


app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
