#!/usr/bin/env bash
# Chạy app trên Linux/macOS: ./run.sh  → mở http://localhost:8000
set -e
cd "$(dirname "$0")"
command -v ffmpeg >/dev/null || { echo "Cần cài ffmpeg trước (apt install ffmpeg / brew install ffmpeg)"; exit 1; }
[ -d .venv ] || python3 -m venv .venv
. .venv/bin/activate
pip install -q -U -r requirements.txt
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}"
