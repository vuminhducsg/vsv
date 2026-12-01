"""Quản lý job tải video/âm thanh bằng yt-dlp."""
from __future__ import annotations

import re
import shutil
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from pathlib import Path
from urllib.parse import urlparse

import yt_dlp

from . import config
from .archive import create_archive

AUDIO_FORMATS = {"mp3", "m4a", "opus", "wav", "flac"}
VIDEO_QUALITIES = ["best", "1080", "720", "480", "360"]
AUDIO_BITRATES = {"128", "192", "256", "320"}
MEDIA_SUFFIXES = {
    ".mp3", ".m4a", ".opus", ".wav", ".flac", ".ogg", ".aac",
    ".mp4", ".mkv", ".webm", ".mov",
}


class ValidationError(ValueError):
    pass


def validate_url(url: str) -> str:
    url = url.strip()
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValidationError(f"Link không hợp lệ: {url}")
    if "*" in config.ALLOWED_DOMAINS:
        return url
    host = parsed.hostname.lower()
    if not any(host == d or host.endswith("." + d) for d in config.ALLOWED_DOMAINS):
        raise ValidationError(
            f"Trang không được hỗ trợ: {host} (chỉ hỗ trợ YouTube và Facebook)"
        )
    return url


@dataclass
class JobOptions:
    mode: str = "audio"            # "audio" | "video"
    audio_format: str = "mp3"
    audio_bitrate: str = "192"
    video_quality: str = "best"
    archive: str = "zip"           # "zip" | "rar" | "7z" | "none"
    playlist: bool = False

    def validate(self) -> None:
        if self.mode not in ("audio", "video"):
            raise ValidationError("Chế độ phải là 'audio' hoặc 'video'")
        if self.audio_format not in AUDIO_FORMATS:
            raise ValidationError(f"Định dạng âm thanh không hỗ trợ: {self.audio_format}")
        if self.audio_bitrate not in AUDIO_BITRATES:
            raise ValidationError(f"Bitrate không hỗ trợ: {self.audio_bitrate}")
        if self.video_quality not in VIDEO_QUALITIES:
            raise ValidationError(f"Chất lượng video không hỗ trợ: {self.video_quality}")
        if self.archive not in ("zip", "rar", "7z", "none"):
            raise ValidationError(f"Định dạng nén không hỗ trợ: {self.archive}")


@dataclass
class Item:
    url: str
    status: str = "queued"         # queued | downloading | processing | done | error
    title: str | None = None
    progress: float = 0.0
    files: list[str] = field(default_factory=list)
    error: str | None = None


@dataclass
class Job:
    id: str
    options: JobOptions
    items: list[Item]
    status: str = "queued"         # queued | running | archiving | done | error
    created_at: float = field(default_factory=time.time)
    finished_at: float | None = None
    archive_file: str | None = None
    archive_error: str | None = None

    @property
    def dir(self) -> Path:
        return config.DOWNLOAD_DIR / self.id

    def to_dict(self) -> dict:
        d = asdict(self)
        d["options"] = asdict(self.options)
        return d


def _format_selector(opts: JobOptions) -> str:
    if opts.mode == "audio":
        return "bestaudio/best"
    if opts.video_quality == "best":
        return "bv*+ba/b"
    h = opts.video_quality
    return f"bv*[height<={h}]+ba/b[height<={h}]/b"


class _ErrorLogger:
    """Logger cho yt-dlp: giữ lại thông báo lỗi cuối cùng."""

    def __init__(self) -> None:
        self.last_error: str | None = None

    def debug(self, msg: str) -> None:
        pass

    def info(self, msg: str) -> None:
        pass

    def warning(self, msg: str) -> None:
        pass

    def error(self, msg: str) -> None:
        self.last_error = msg


def build_ydl_opts(opts: JobOptions, out_dir: Path, progress_hook, logger=None) -> dict:
    ydl_opts: dict = {
        "format": _format_selector(opts),
        "outtmpl": str(out_dir / "%(title).150B [%(id)s].%(ext)s"),
        "windowsfilenames": True,
        "noplaylist": not opts.playlist,
        "playlistend": config.MAX_PLAYLIST_ITEMS,
        # Với playlist: bỏ qua video lỗi để tải tiếp các video còn lại
        "ignoreerrors": "only_download" if opts.playlist else False,
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "progress_hooks": [progress_hook],
        "logger": logger or _ErrorLogger(),
        "retries": 3,
        "fragment_retries": 3,
    }
    if config.COOKIES_FILE:
        ydl_opts["cookiefile"] = config.COOKIES_FILE

    if opts.mode == "audio":
        pp = {"key": "FFmpegExtractAudio", "preferredcodec": opts.audio_format}
        if opts.audio_format in ("mp3", "m4a", "opus"):
            pp["preferredquality"] = opts.audio_bitrate
        ydl_opts["postprocessors"] = [
            pp,
            {"key": "FFmpegMetadata", "add_metadata": True},
        ]
    else:
        ydl_opts["merge_output_format"] = "mp4"
        ydl_opts["postprocessors"] = [{"key": "FFmpegMetadata", "add_metadata": True}]
    return ydl_opts


class JobManager:
    def __init__(self) -> None:
        self._jobs: dict[str, Job] = {}
        self._lock = threading.Lock()
        self._pool = ThreadPoolExecutor(max_workers=config.MAX_WORKERS)
        config.DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)

    # ---- API công khai ----
    def create(self, urls: list[str], options: JobOptions) -> Job:
        options.validate()
        cleaned: list[str] = []
        for u in urls:
            if u.strip():
                v = validate_url(u)
                if v not in cleaned:
                    cleaned.append(v)
        if not cleaned:
            raise ValidationError("Hãy nhập ít nhất một link")
        if len(cleaned) > config.MAX_URLS_PER_JOB:
            raise ValidationError(f"Tối đa {config.MAX_URLS_PER_JOB} link mỗi lần")

        job = Job(id=uuid.uuid4().hex, options=options, items=[Item(url=u) for u in cleaned])
        job.dir.mkdir(parents=True, exist_ok=True)
        with self._lock:
            self._jobs[job.id] = job
        self._pool.submit(self._run, job)
        return job

    def get(self, job_id: str) -> Job | None:
        with self._lock:
            return self._jobs.get(job_id)

    def cleanup_expired(self) -> int:
        now = time.time()
        removed = 0
        with self._lock:
            expired = [
                j for j in self._jobs.values()
                if j.finished_at and now - j.finished_at > config.JOB_TTL_SECONDS
            ]
            for j in expired:
                del self._jobs[j.id]
        for j in expired:
            shutil.rmtree(j.dir, ignore_errors=True)
            removed += 1
        return removed

    # ---- Xử lý nền ----
    def _run(self, job: Job) -> None:
        job.status = "running"
        try:
            for item in job.items:
                self._download_item(job, item)

            all_files = [job.dir / f for it in job.items for f in it.files]
            ok_files = [p for p in all_files if p.exists()]

            if job.options.archive != "none" and ok_files:
                job.status = "archiving"
                name = "audio" if job.options.mode == "audio" else "video"
                try:
                    dest = create_archive(
                        ok_files,
                        job.dir / f"{name}_{job.id[:8]}",
                        job.options.archive,
                    )
                    job.archive_file = dest.name
                except Exception as e:  # noqa: BLE001
                    job.archive_error = str(e)

            job.status = "done" if ok_files else "error"
        except Exception:  # noqa: BLE001
            job.status = "error"
        finally:
            job.finished_at = time.time()

    def _download_item(self, job: Job, item: Item) -> None:
        item.status = "downloading"
        before = set(job.dir.iterdir())

        def hook(d: dict) -> None:
            info = d.get("info_dict") or {}
            if info.get("title"):
                item.title = info["title"]
            if d.get("status") == "downloading":
                total = d.get("total_bytes") or d.get("total_bytes_estimate")
                done = d.get("downloaded_bytes") or 0
                if total:
                    item.progress = round(min(done / total, 1.0) * 100, 1)
            elif d.get("status") == "finished":
                item.progress = 100.0
                item.status = "processing"

        logger = _ErrorLogger()
        try:
            with yt_dlp.YoutubeDL(build_ydl_opts(job.options, job.dir, hook, logger)) as ydl:
                info = ydl.extract_info(item.url, download=True)
                if info and not item.title:
                    item.title = info.get("title")
        except Exception as e:  # noqa: BLE001
            item.status = "error"
            item.error = _clean_error(e)
            return

        new_files = sorted(
            p.name for p in set(job.dir.iterdir()) - before
            if p.is_file() and p.suffix.lower() in MEDIA_SUFFIXES
            and ".part" not in p.name and ".temp" not in p.name
        )
        item.files = new_files
        if new_files:
            item.status = "done"
            item.progress = 100.0
        else:
            item.status = "error"
            item.error = (
                _clean_error(logger.last_error) if logger.last_error
                else "Không tải được file nào từ link này"
            )


def _clean_error(e: Exception | str) -> str:
    msg = str(e)
    for prefix in ("ERROR: ", "yt_dlp.utils.DownloadError: "):
        msg = msg.replace(prefix, "")
    msg = re.sub(r"\x1b\[[0-9;]*m", "", msg).strip()  # bỏ mã màu ANSI
    low = msg.lower()
    if "confirm you" in low and "bot" in low:
        return ("YouTube yêu cầu xác minh (thường gặp khi chạy trên máy chủ cloud). "
                "Hãy chạy app trên máy cá nhân, hoặc cấu hình COOKIES_FILE.")
    if "login" in low or "log in" in low or "private" in low or "cookies" in low:
        return ("Video riêng tư hoặc cần đăng nhập. Hãy cấu hình COOKIES_FILE "
                "(xem README). Chi tiết: " + msg[:300])
    return msg[:500]
