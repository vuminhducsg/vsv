"""Đóng gói nhiều file thành một file nén (ZIP / RAR / 7z)."""
from __future__ import annotations

import shutil
import subprocess
import zipfile
from pathlib import Path

# Vị trí mặc định của Rar.exe khi cài WinRAR trên Windows
_WINRAR_PATHS = [
    r"C:\Program Files\WinRAR\Rar.exe",
    r"C:\Program Files (x86)\WinRAR\Rar.exe",
]


def _rar_exe() -> str | None:
    exe = shutil.which("rar")
    if exe:
        return exe
    return next((p for p in _WINRAR_PATHS if Path(p).is_file()), None)


def available_formats() -> list[str]:
    """Các định dạng nén mà máy chủ hiện tại hỗ trợ."""
    formats = ["zip"]
    if _rar_exe():
        formats.append("rar")
    if shutil.which("7z") or shutil.which("7za"):
        formats.append("7z")
    return formats


def create_archive(files: list[Path], dest_without_ext: Path, fmt: str) -> Path:
    """Tạo file nén chứa `files`, trả về đường dẫn file nén."""
    if not files:
        raise ValueError("Không có file nào để nén")
    fmt = fmt.lower()
    if fmt not in available_formats():
        raise ValueError(f"Máy chủ không hỗ trợ định dạng nén '{fmt}'")

    dest = dest_without_ext.with_suffix(f".{fmt}")
    if dest.exists():
        dest.unlink()

    if fmt == "zip":
        # File âm thanh/video đã được nén sẵn → ZIP_STORED cho nhanh
        with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_STORED) as zf:
            for f in files:
                zf.write(f, arcname=f.name)
    elif fmt == "rar":
        # -ep1: bỏ đường dẫn thư mục, -m0: chỉ đóng gói (không nén lại), -idq: im lặng
        cmd = [_rar_exe(), "a", "-ep1", "-m0", "-idq", str(dest), *map(str, files)]
        subprocess.run(cmd, check=True, capture_output=True)
    elif fmt == "7z":
        exe = shutil.which("7z") or shutil.which("7za")
        cmd = [exe, "a", "-mx=0", "-bd", str(dest), *map(str, files)]
        subprocess.run(cmd, check=True, capture_output=True)

    return dest
