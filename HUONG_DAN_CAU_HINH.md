# Hướng dẫn cấu hình & chạy dự án (WebODM + TiTiler + YOLO)

Tài liệu này phân tích chi tiết những gì **người khác cần chuẩn bị và cấu hình** sau khi `git pull` / `git clone` mã nguồn từ GitHub về máy của họ, bao gồm: chuẩn bị trước khi push lên GitHub, cài đặt thư viện, cấu hình cây thư mục, xử lý đường dẫn và quy trình khởi chạy.

---

## 1. Lưu ý cho chủ repo trước khi đẩy code lên GitHub

Hiện tại trong thư mục dự án đang có các file dung lượng lớn và môi trường ảo cục bộ. Trước khi `git push`, bạn nên tạo file `.gitignore` để loại bỏ chúng (vì GitHub giới hạn **100 MB/file** và không nên đẩy `venv` lên repo):

- **Không đẩy lên GitHub**:
  - `venv/` (môi trường ảo Windows chỉ chạy đúng trên máy hiện tại)
  - `__pycache__/`
  - Các file ảnh `.tif` dung lượng lớn (`*.tif`)
  - Các file trọng số mô hình `.pt` (`yolo11x-visdrone.pt` nặng ~109.1 MB — vượt giới hạn 100 MB của GitHub; `model/yolo11m.pt`, `models/yolo11m.pt`)
  - `data/detections.db` (có thể tạo lại bằng `detect.py`)
- **Nên tạo sẵn `requirements.txt`** trong thư mục gốc để người khác cài thư viện chỉ bằng một lệnh `pip install -r requirements.txt`.

Ví dụ file `.gitignore` khuyến nghị:
```gitignore
venv/
__pycache__/
*.pyc
*.tif
*.pt
data/detections.db
```

---

## 2. Yêu cầu hệ thống & Cài đặt thư viện (cho người pull code)

### 2.1. Yêu cầu nền tảng
- **Hệ điều hành**: Khuyến nghị **Windows** (các file khởi động nhanh `start.bat`, `CHAY_WEB.bat` viết cho Windows CMD/PowerShell). Nếu chạy trên Linux/macOS cần chạy trực tiếp bằng lệnh `python` và sửa đường dẫn `PROJ_LIB` (xem mục 4).
- **Python**: Khuyến nghị **Python 3.11** (phiên bản đang dùng để phát triển là `3.11.9`).
- **Kết nối Internet**: Cần có mạng khi mở web vì `index.html` tải thư viện **Leaflet 1.9.4** từ CDN (`unpkg.com`) và bản đồ nền vệ tinh từ **Esri World Imagery**.

### 2.2. Tạo môi trường ảo (`venv`)
> **Quan trọng:** Tên môi trường ảo **bắt buộc là `venv`** và đặt ngay tại **thư mục gốc của dự án**, vì `server.py`, `detect_to_geojson.py`, `start.bat` và `CHAY_WEB.bat` đều trỏ cứng vào `venv\...`.

Mở PowerShell tại thư mục gốc dự án và chạy:

```powershell
# 1. Tạo môi trường ảo tên "venv"
python -m venv venv

# 2. Cấp quyền chạy script cho phiên PowerShell hiện tại và kích hoạt venv
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\venv\Scripts\Activate.ps1

# 3. Cập nhật pip
python -m pip install --upgrade pip
```

### 2.3. Cài đặt các thư viện Python bắt buộc
Chạy lệnh sau (đã tăng timeout vì bộ thư viện PyTorch/Ultralytics khá nặng):

```powershell
pip install --default-timeout=1000 --retries 10 titiler.core uvicorn fastapi rasterio pyproj ultralytics numpy
```

**Danh sách thư viện chính và vai trò trong dự án:**
| Thư viện | Mục đích sử dụng | File sử dụng |
| :--- | :--- | :--- |
| `fastapi`, `uvicorn` | Chạy WebGIS Backend & phục vụ file tĩnh | `server.py` |
| `titiler.core` | Tạo tile bản đồ động từ file Cloud Optimized GeoTIFF (COG) | `server.py` |
| `rasterio` | Đọc/ghi GeoTIFF, chuẩn hóa COG, build overviews | `server.py`, `ingest.py`, `detect.py`, `detect_to_geojson.py` |
| `pyproj` | Chuyển đổi hệ tọa độ (EPSG:3857 ↔ GPS EPSG:4326) | `detect.py`, `detect-ver1.py`, `detect_to_geojson.py` |
| `ultralytics`, `numpy` | Chạy mô hình YOLO nhận diện đối tượng (tự kéo theo `torch`, `torchvision`, `opencv-python`, `pillow`) | `detect.py`, `detect-ver1.py`, `detect_to_geojson.py` |

> **Lưu ý riêng về `convert-epsg.py`:** File `convert-epsg.py` dùng `from osgeo import gdal`. Thư viện `gdal` (`osgeo`) **không** được cài trong lệnh `pip install` ở trên (và dễ lỗi biên dịch trên Windows). Nếu người dùng không có nhu cầu chạy `convert-epsg.py`, có thể bỏ qua và dùng `ingest.py` (dùng `rasterio`, hoạt động tương tự). Nếu cần chạy `convert-epsg.py`, phải cài thêm GDAL (qua Conda hoặc wheel từ Christoph Gohlke / OSGeo4W).

---

## 3. Cấu hình cây thư mục chuẩn

Sau khi pull code từ GitHub và tạo `venv`, người dùng cần bố trí **cây thư mục** đúng như sau để các script tìm thấy ảnh, mô hình và cơ sở dữ liệu:

```text
Bai_tap_lon/                         <-- Thư mục gốc (Working Directory khi chạy lệnh)
├── venv/                            <-- [Tự tạo] Môi trường ảo Python 3.11
├── data/
│   ├── raw/                         <-- [Tự tạo/đặt file] Chứa ảnh .tif gốc từ WebODM
│   │   └── <ten_anh>.tif
│   ├── processed/                   <-- [Tự sinh bởi ingest.py] Chứa ảnh COG: cog_<ten_anh>.tif
│   └── detections.db                <-- [Tự sinh bởi detect.py] SQLite + R-Tree lưu kết quả YOLO
├── models/                          <-- [Tự tạo/đặt file] Chứa trọng số YOLO
│   └── yolo11m.pt                   <-- File model mà detect.py / detect-ver1.py sẽ load
├── frontend/
│   └── index.html                   <-- Giao diện bản đồ (dành cho API /api/map-info & /api/detections)
├── index.html                       <-- Giao diện bản đồ chính được server.py phục vụ tại "/"
├── server.py                        <-- Server FastAPI + TiTiler
├── ingest.py                        <-- Chuẩn hóa ảnh trong data/raw/ -> data/processed/cog_*.tif
├── detect.py                        <-- Chạy YOLO trên COG -> lưu vào data/detections.db
├── detect_to_geojson.py             <-- Chạy YOLO trên ortho_cog_3857.tif -> xuất detections.geojson
├── start.bat                        <-- Script Windows chạy ingest.py + bật server.py + mở trình duyệt
├── CHAY_WEB.bat                     <-- Script Windows bật nhanh server.py + mở trình duyệt
└── <ten_anh>.tif                    <-- (Nếu dùng server.py hiện tại) File .tif đặt ở thư mục gốc
```

> **Ghi chú về dữ liệu cần tự bổ sung sau khi pull:**
> Vì file `.tif` và `.pt` thường bị loại khỏi GitHub, bạn cần gửi kèm link Google Drive / OneDrive cho người pull tải về và đặt đúng vào:
> - Ảnh đầu vào cho `ingest.py`: đặt vào `data/raw/`.
> - Ảnh đầu vào cho `server.py` (luồng hiện tại): đặt file `.tif` tại thư mục gốc (hoặc sửa `server.py` để đọc từ `data/processed/`).
> - File model YOLO (`yolo11m.pt` hoặc `best.pt`): đặt vào `models/yolo11m.pt` (hoặc sửa biến `MODEL_PATH` trong `detect.py` thành `"yolo11m.pt"` để thư viện `ultralytics` tự tải từ internet).

---

## 4. Phân tích Setup đường dẫn & Các điểm cần sửa/lưu ý

Khi người khác tải code về máy họ, các vấn đề về đường dẫn sau đây **bắt buộc phải chú ý**:

### 4.1. Đường dẫn cứng tới `venv` cho thư viện `PROJ` (`PROJ_LIB` / `PROJ_DATA`)
Trong `server.py` (dòng 4–7), `detect_to_geojson.py` (dòng 4–7) và `start.bat` (dòng 4–5) đang thiết lập biến môi trường:
```python
base_dir = os.path.dirname(os.path.abspath(__file__))
venv_proj = os.path.join(base_dir, "venv", "Lib", "site-packages", "rasterio", "proj_data")
os.environ["PROJ_LIB"] = venv_proj
os.environ["PROJ_DATA"] = venv_proj
```
- **Trên Windows:** Người dùng **phải** tạo môi trường ảo tên là `venv` ngay tại thư mục gốc thì đường dẫn trên mới hợp lệ.
- **Trên Linux/macOS:** Đường dẫn trong môi trường ảo là `venv/lib/python3.11/site-packages/rasterio/proj_data` (chữ `lib` viết thường và có thêm `python3.11`). Nếu chạy trên Linux/macOS, cần sửa lại đoạn này (hoặc dùng `rasterio` mặc định nếu không xung đột PROJ hệ thống).

### 4.2. Lỗi đường dẫn tuyệt đối trên máy tác giả trong `index1.html`
- Trong `index1.html` (dòng 16) đang ghi cứng đường dẫn máy cá nhân:
  ```javascript
  const tifUrl = encodeURIComponent("G:/Nam 3/Xu ly anh/Bai tap lon/ortho_cog_3857.tif");
  ```
- Người khác tải về mở `index1.html` sẽ **chắc chắn bị lỗi** không tìm thấy file. Hãy hướng dẫn họ dùng `index.html` (gọi API `/api/current-tif` tự động lấy đường dẫn thực tế trên máy) hoặc xóa/cập nhật `index1.html`.

### 4.3. Đường dẫn tương đối phụ thuộc thư mục làm việc (Working Directory)
Các file `ingest.py`, `detect.py`, `detect-ver1.py`, `detect_to_geojson.py`, `convert-epsg.py` đều dùng đường dẫn tương đối (`"data/raw"`, `"models/yolo11m.pt"`, `"ortho_cog_3857.tif"`, `"best.pt"`).
- **Quy tắc bắt buộc:** Luôn `cd` vào đúng thư mục gốc dự án trước khi chạy lệnh Python (ví dụ: `.\venv\Scripts\python.exe detect.py`). Không đứng từ thư mục con khác để gọi script.
- Nếu chạy bằng `start.bat` hoặc `CHAY_WEB.bat`, dòng `cd /d "%~dp0"` đã tự động chuyển về đúng thư mục gốc.

### 4.4. Lưu ý đồng bộ giữa Backend (`server.py`) và Frontend (`index.html` vs `frontend/index.html`)
Hiện tại trong code đang tồn tại **2 luồng dữ liệu hơi lệch nhau** mà người pull code cần biết:
1. **Luồng đang chạy mặc định (`server.py` + `index.html` + `CHAY_WEB.bat`):**
   - `server.py` tìm file `*.tif` mới nhất nằm ở **thư mục gốc** (không phải trong `data/processed/`).
   - `index.html` ở thư mục gốc vẽ thêm lớp YOLO từ file `detections.geojson` (file này do `detect_to_geojson.py` tạo ra từ `ortho_cog_3857.tif` và `best.pt`).
2. **Luồng `ingest.py` + `detect.py` + `frontend/index.html`:**
   - `ingest.py` chuẩn hóa ảnh từ `data/raw/` sang `data/processed/cog_*.tif`.
   - `detect.py` đọc ảnh từ `data/processed/` và lưu kết quả vào `data/detections.db` (SQLite R-Tree).
   - `frontend/index.html` gọi `/api/map-info` và `/api/detections` để hiển thị từ `detections.db`, tuy nhiên trong `server.py` hiện tại **chưa có** 2 route `/api/map-info` và `/api/detections`.

> **Khuyến nghị trước khi push GitHub:** Nên thống nhất một luồng duy nhất (hoặc cập nhật `server.py` bổ sung `/api/map-info` và `/api/detections` đọc từ `data/processed/` và `data/detections.db`, hoặc ghi rõ cho người pull về dùng luồng `server.py` + `index.html` + file `.tif` ở thư mục gốc).

---

## 5. Quy trình chạy cho người mới pull code về

Sau khi hoàn thành bước 2 (cài thư viện) và bước 3 (đặt ảnh `.tif` và model `.pt` vào đúng thư mục):

### Cách 1: Chạy nhanh trên Windows (khuyến nghị)
1. Đặt ít nhất 1 file `.tif` vào **thư mục gốc** (để `server.py` nhận diện) và/hoặc vào `data/raw/` (nếu muốn `ingest.py` chuẩn hóa COG).
2. Nhấp đúp vào file `start.bat` (chạy `ingest.py` rồi bật server) hoặc `CHAY_WEB.bat` (bật thẳng server).
3. Trình duyệt sẽ tự động mở tại địa chỉ: **`http://127.0.0.1:8000`**.

### Cách 2: Chạy thủ công bằng PowerShell
Mở PowerShell tại thư mục gốc của dự án:

```powershell
# Kích hoạt môi trường ảo
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\venv\Scripts\Activate.ps1

# (Tùy chọn) Bước 1: Chuẩn hóa ảnh trong data/raw/ sang COG trong data/processed/
python ingest.py

# (Tùy chọn) Bước 2: Chạy YOLO nhận diện đối tượng
# - Nếu dùng SQLite (data/detections.db):
python detect.py
# - Nếu dùng GeoJSON (detections.geojson cho index.html ở thư mục gốc):
#   (Cần có ortho_cog_3857.tif và best.pt ở thư mục gốc, hoặc sửa biến TIF_PATH, MODEL_PATH trong file)
python detect_to_geojson.py

# Bước 3: Khởi động WebGIS Server
python -m uvicorn server:app --host 127.0.0.1 --port 8000
```

Sau khi server báo `Application startup complete`, mở trình duyệt truy cập: **`http://127.0.0.1:8000`**.
