# VSV Downloader

Web app tải **video** hoặc **âm thanh** (MP3, M4A, OPUS, WAV, FLAC) từ **YouTube** và **Facebook**.
Có thể dán nhiều link cùng lúc (hoặc cả một playlist), rồi nhận **một link tải file nén ZIP / RAR** chứa toàn bộ file âm thanh.

Bên dưới dùng [yt-dlp](https://github.com/yt-dlp/yt-dlp) để tải và `ffmpeg` để chuyển đổi định dạng.

## Tính năng

- 🎵 Tách âm thanh: mp3 / m4a / opus / wav / flac, chọn bitrate 128–320 kbps
- 🎞️ Tải video MP4: chất lượng tốt nhất, 1080p, 720p, 480p, 360p
- 📋 Nhiều link một lần (mặc định tối đa 20), hỗ trợ playlist YouTube
- 📦 Đóng gói thành **ZIP**, **RAR** (nếu máy có `rar`/WinRAR) hoặc **7z**, kèm link tải và nút sao chép link
- ⬇ Vẫn tải được từng file riêng lẻ
- 📊 Hiển thị tiến độ từng link, báo lỗi dễ hiểu bằng tiếng Việt
- 🧹 Tự xoá file sau 2 giờ (cấu hình được)

## Cài đặt & chạy

### Windows
1. Cài [Python 3.10+](https://www.python.org/downloads/) (tick "Add Python to PATH").
2. Cài ffmpeg: `winget install Gyan.FFmpeg` (mở lại cửa sổ lệnh sau khi cài).
3. (Tuỳ chọn) Cài [WinRAR](https://www.win-rar.com/) để xuất file `.rar`. App tự tìm `Rar.exe` trong thư mục WinRAR.
4. Double-click `run.bat`, rồi mở http://localhost:8000

### Linux / macOS
```bash
sudo apt install ffmpeg            # hoặc: brew install ffmpeg
sudo apt install rar               # tuỳ chọn, để xuất .rar (gói non-free) — macOS: brew install rar
./run.sh                           # mở http://localhost:8000
```

### Docker (đã có sẵn ffmpeg + rar + 7z)
```bash
docker build -t vsv-downloader .
docker run -p 8000:8000 -v vsv-data:/data vsv-downloader
```

## Cách dùng

1. Chọn **Âm thanh** hoặc **Video**.
2. Dán link, mỗi dòng một link, ví dụ:
   - `https://www.youtube.com/watch?v=...`
   - `https://youtu.be/...`
   - `https://www.youtube.com/playlist?list=...` (nhớ tick *Tải cả playlist*)
   - `https://www.facebook.com/watch/?v=...`, `https://fb.watch/...`, link reel Facebook
3. Chọn định dạng, chất lượng, kiểu đóng gói (ZIP / RAR / không nén).
4. Bấm **Bắt đầu tải**. Khi xong, bấm **Tải file nén** hoặc **Sao chép link** để gửi cho người khác.
   Link có hiệu lực trong 2 giờ, và người nhận phải truy cập được máy chủ của bạn.

## Video riêng tư / cần đăng nhập (cookies)

Video Facebook trong nhóm kín, video riêng tư, hay video YouTube giới hạn độ tuổi cần cookies đăng nhập:

1. Cài một tiện ích trình duyệt xuất cookies dạng **Netscape `cookies.txt`** (ví dụ "Get cookies.txt LOCALLY").
2. Đăng nhập Facebook/YouTube, xuất cookies ra file `cookies.txt`.
3. Chạy app với biến môi trường `COOKIES_FILE`:
   ```bash
   COOKIES_FILE=/đường/dẫn/cookies.txt ./run.sh
   ```
   Windows: `set COOKIES_FILE=C:\đường\dẫn\cookies.txt` rồi chạy `run.bat`.

> ⚠️ File cookies cho phép truy cập tài khoản của bạn: đừng chia sẻ hay commit lên git.

**Lưu ý:** YouTube thường chặn IP của máy chủ cloud/VPS ("Sign in to confirm you're not a bot").
Chạy trên máy cá nhân sẽ ổn định nhất; nếu chạy trên VPS thì cần cookies.

## Cấu hình (biến môi trường)

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `DOWNLOAD_DIR` | `downloads` | Thư mục lưu file |
| `MAX_WORKERS` | `2` | Số job chạy song song |
| `MAX_URLS_PER_JOB` | `20` | Số link tối đa mỗi lần |
| `MAX_PLAYLIST_ITEMS` | `50` | Số video tối đa lấy từ một playlist |
| `JOB_TTL_SECONDS` | `7200` | Thời gian giữ file trước khi tự xoá |
| `ALLOWED_DOMAINS` | YouTube + Facebook | Danh sách tên miền, phân cách bằng dấu phẩy. `*` = mọi trang yt-dlp hỗ trợ |
| `COOKIES_FILE` | _(trống)_ | File cookies.txt cho video cần đăng nhập |

## API

| Method | Đường dẫn | Mô tả |
|---|---|---|
| `GET` | `/api/capabilities` | Các định dạng/kiểu nén máy chủ hỗ trợ |
| `POST` | `/api/jobs` | Tạo job. Body: `{"urls": [...], "mode": "audio", "audio_format": "mp3", "audio_bitrate": "192", "video_quality": "best", "archive": "rar", "playlist": false}` |
| `GET` | `/api/jobs/{id}` | Trạng thái, tiến độ, link từng file và `archive_url` |
| `GET` | `/files/{id}/{tên file}` | Tải file |

## Cập nhật yt-dlp

YouTube/Facebook thay đổi thường xuyên. Nếu tải bị lỗi, hãy cập nhật yt-dlp:
```bash
pip install -U yt-dlp
```
(`run.sh` / `run.bat` tự cập nhật mỗi lần chạy.)

## Phát triển

```bash
pip install -r requirements-dev.txt
pytest
```

## Lưu ý pháp lý

Chỉ tải nội dung bạn sở hữu hoặc được phép sử dụng. Tôn trọng bản quyền và điều khoản sử dụng của YouTube/Facebook.
