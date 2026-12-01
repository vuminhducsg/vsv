import functools
import http.server
import os
import stat
import subprocess
import threading
import time
import zipfile
from pathlib import Path

import pytest

from app import archive, config
from app.downloader import JobOptions, ValidationError, validate_url


# ---------- Kiểm tra link ----------

@pytest.mark.parametrize("url", [
    "https://www.youtube.com/watch?v=abc",
    "https://youtu.be/abc",
    "https://m.facebook.com/watch/?v=123",
    "https://fb.watch/xyz/",
])
def test_validate_url_allows_youtube_facebook(url, monkeypatch):
    monkeypatch.setattr(config, "ALLOWED_DOMAINS", ["youtube.com", "youtu.be", "facebook.com", "fb.watch"])
    assert validate_url(url) == url


@pytest.mark.parametrize("url", [
    "ftp://youtube.com/x",
    "not a url",
    "https://evil.com/youtube.com",
    "https://notyoutube.com/watch",
    "http://127.0.0.1/file.mp4",
])
def test_validate_url_rejects(url, monkeypatch):
    monkeypatch.setattr(config, "ALLOWED_DOMAINS", ["youtube.com", "facebook.com"])
    with pytest.raises(ValidationError):
        validate_url(url)


def test_options_validation():
    JobOptions().validate()
    with pytest.raises(ValidationError):
        JobOptions(mode="gif").validate()
    with pytest.raises(ValidationError):
        JobOptions(archive="tar").validate()


# ---------- Nén ----------

def test_zip_archive(tmp_path):
    files = []
    for name in ("a.mp3", "b.mp3"):
        p = tmp_path / name
        p.write_bytes(b"x" * 100)
        files.append(p)
    out = archive.create_archive(files, tmp_path / "bundle", "zip")
    assert out.name == "bundle.zip"
    assert sorted(zipfile.ZipFile(out).namelist()) == ["a.mp3", "b.mp3"]


def test_rar_archive_invokes_rar(tmp_path, monkeypatch):
    # Giả lập lệnh `rar` để kiểm tra tham số được truyền đúng
    bindir = tmp_path / "bin"
    bindir.mkdir()
    log = tmp_path / "rar_args.txt"
    fake = bindir / "rar"
    fake.write_text(f'#!/bin/sh\necho "$@" > {log}\ntouch "$5"\n')
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{bindir}{os.pathsep}{os.environ['PATH']}")

    assert "rar" in archive.available_formats()
    src = tmp_path / "song.mp3"
    src.write_bytes(b"x")
    out = archive.create_archive([src], tmp_path / "bundle", "rar")
    assert out == tmp_path / "bundle.rar"
    args = log.read_text().split()
    assert args[:4] == ["a", "-ep1", "-m0", "-idq"]
    assert args[4] == str(out) and args[5] == str(src)


def test_archive_rejects_unavailable_format(tmp_path, monkeypatch):
    monkeypatch.setattr(archive.shutil, "which", lambda _: None)
    monkeypatch.setattr(archive, "_WINRAR_PATHS", [])
    f = tmp_path / "a.mp3"
    f.write_bytes(b"x")
    with pytest.raises(ValueError):
        archive.create_archive([f], tmp_path / "x", "rar")


# ---------- Toàn bộ luồng qua API (dùng file video local) ----------

@pytest.fixture(scope="module")
def media_server(tmp_path_factory):
    d = tmp_path_factory.mktemp("media")
    for name in ("clip1.mp4", "clip2.mp4"):
        subprocess.run([
            "ffmpeg", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", "testsrc=size=320x240:rate=25",
            "-f", "lavfi", "-i", "sine=frequency=440",
            "-t", "2", "-c:v", "libx264", "-c:a", "aac", "-shortest", str(d / name),
        ], check=True)
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(d))
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


@pytest.fixture()
def client(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    monkeypatch.setattr(config, "ALLOWED_DOMAINS", ["*"])
    monkeypatch.setattr(config, "DOWNLOAD_DIR", tmp_path / "dl")
    from app import main
    from app.downloader import JobManager
    monkeypatch.setattr(main, "manager", JobManager())
    return TestClient(main.app)


def _wait(client, job_id, timeout=60):
    end = time.time() + timeout
    while time.time() < end:
        data = client.get(f"/api/jobs/{job_id}").json()
        if data["status"] in ("done", "error"):
            return data
        time.sleep(0.5)
    raise AssertionError("job timeout")


def test_audio_job_with_zip(client, media_server):
    r = client.post("/api/jobs", json={
        "urls": [f"{media_server}/clip1.mp4", f"{media_server}/clip2.mp4"],
        "mode": "audio", "audio_format": "mp3", "archive": "zip",
    })
    assert r.status_code == 201, r.text
    data = _wait(client, r.json()["id"])
    assert data["status"] == "done"
    assert all(i["status"] == "done" for i in data["items"])
    assert all(i["files"][0].endswith(".mp3") for i in data["items"])

    z = client.get(data["archive_url"])
    assert z.status_code == 200
    zip_path = Path(config.DOWNLOAD_DIR) / "check.zip"
    zip_path.write_bytes(z.content)
    names = zipfile.ZipFile(zip_path).namelist()
    assert len(names) == 2 and all(n.endswith(".mp3") for n in names)

    single = client.get(data["items"][0]["links"][0]["url"])
    assert single.status_code == 200 and len(single.content) > 1000


def test_video_job_without_archive(client, media_server):
    r = client.post("/api/jobs", json={
        "urls": [f"{media_server}/clip1.mp4"], "mode": "video",
        "video_quality": "720", "archive": "none",
    })
    data = _wait(client, r.json()["id"])
    assert data["status"] == "done"
    assert data["archive_url"] is None
    assert data["items"][0]["files"][0].endswith(".mp4")


def test_bad_link_reports_error(client, media_server):
    r = client.post("/api/jobs", json={"urls": [f"{media_server}/missing.mp4"], "archive": "zip"})
    data = _wait(client, r.json()["id"])
    assert data["status"] == "error"
    assert data["items"][0]["error"]


def test_api_rejects_disallowed_domain(client, monkeypatch):
    monkeypatch.setattr(config, "ALLOWED_DOMAINS", ["youtube.com"])
    r = client.post("/api/jobs", json={"urls": ["https://example.com/v.mp4"]})
    assert r.status_code == 400


def test_file_route_blocks_traversal(client, media_server):
    r = client.post("/api/jobs", json={"urls": [f"{media_server}/clip1.mp4"], "archive": "none"})
    job_id = r.json()["id"]
    _wait(client, job_id)
    assert client.get(f"/files/{job_id}/..%2F..%2Fetc%2Fpasswd").status_code == 404
    assert client.get("/files/nonexistent/x.mp3").status_code == 404
