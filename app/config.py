"""Cấu hình ứng dụng, đọc từ biến môi trường."""
import os
from pathlib import Path


def _env_list(name: str, default: str) -> list[str]:
    raw = os.getenv(name, default)
    return [x.strip().lower() for x in raw.split(",") if x.strip()]


# Thư mục lưu file tải về (mỗi job một thư mục con)
DOWNLOAD_DIR = Path(os.getenv("DOWNLOAD_DIR", "downloads")).resolve()

# Số job chạy song song
MAX_WORKERS = int(os.getenv("MAX_WORKERS", "2"))

# Số link tối đa trong một lần gửi
MAX_URLS_PER_JOB = int(os.getenv("MAX_URLS_PER_JOB", "20"))

# Số video tối đa lấy từ một playlist
MAX_PLAYLIST_ITEMS = int(os.getenv("MAX_PLAYLIST_ITEMS", "50"))

# Thời gian giữ file (giây) trước khi tự xoá
JOB_TTL_SECONDS = int(os.getenv("JOB_TTL_SECONDS", str(2 * 60 * 60)))

# Tên miền được phép. "*" = cho phép mọi trang mà yt-dlp hỗ trợ.
ALLOWED_DOMAINS = _env_list(
    "ALLOWED_DOMAINS",
    "youtube.com,youtu.be,youtube-nocookie.com,"
    "facebook.com,fb.watch,fb.com",
)

# File cookies (định dạng Netscape) để tải video Facebook/YouTube cần đăng nhập
COOKIES_FILE = os.getenv("COOKIES_FILE") or None
