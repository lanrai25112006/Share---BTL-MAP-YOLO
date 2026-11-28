# Hướng dẫn cấu hình & vận hành dự án — Phiên bản v2 (WebODM + TiTiler + YOLO)

Tài liệu này mô tả đầy đủ kiến trúc, cấu trúc thư mục, thư viện, cách cấu hình đường dẫn và quy trình chạy cho **phiên bản v2** khi tải mã nguồn từ GitHub về máy mới.

---

## 1. Tổng quan kiến trúc & Luồng xử lý (v2)

Ở **v2**, toàn bộ dự án đã được chuẩn hóa về **một luồng xử lý thống nhất**, loại bỏ hardcode đường dẫn theo máy cá nhân và bổ sung **Cross-tile NMS** + **SQLite R-Tree API**:

```text
1. Ảnh trực giao gốc (.tif) trong data/raw/
       │
       ▼  ingest.py (tự bỏ qua nếu đã có COG mới nhất)
2. Ảnh chuẩn COG (cog_*.tif, EPSG:3857, tiled + overviews) trong data/processed/
       │
       ▼  detect.py (tile 640x640, imgsz=1024, RGB->BGR, Cross-tile NMS)
3. Kết quả nhận diện:
   ├── data/detections.db   (SQLite + chỉ mục không gian R-Tree)
   └── detections.geojson   (GeoJSON FeatureCollection đồng bộ)
       │
       ▼  server.py (FastAPI + TiTiler)
4. WebGIS tại http://127.0.0.1:8000 (index.html)
   ├── /cog/tiles/...       (Render ảnh COG siêu nhanh)
   ├── /api/map-info        (Thông tin ảnh & bounds GPS)
   └── /api/detections      (Truy vấn đối tượng theo khung nhìn bản đồ)
```

---

## 2. Yêu cầu hệ thống & Cài đặt thư viện

### 2.1. Yêu cầu nền tảng
- **Python:** Khuyến nghị **Python 3.11** (`3.11.9`).
- **Hệ điều hành:**
  - **Windows:** Hỗ trợ chạy nhanh bằng 1 click qua `start.bat` hoặc `CHAY_WEB.bat` (yêu cầu môi trường ảo đặt tên là `venv` tại thư mục gốc).
  - **Linux / macOS:** Chạy trực tiếp qua terminal (`python ingest.py`, `python detect.py`, `uvicorn server:app ...`). Nhờ `config.py` tự động dò `proj_data` từ `rasterio`, dự án không còn phụ thuộc cứng vào đường dẫn Windows.
- **Kết nối Internet:** Cần có mạng khi mở web để tải thư viện **Leaflet 1.9.4** (CDN `unpkg.com`) và bản đồ nền vệ tinh **Esri World Imagery**.

### 2.2. Tạo môi trường ảo & Cài đặt thư viện từ `requirements.txt`

Mở **PowerShell** (Windows) hoặc **Terminal** (Linux/macOS) tại thư mục gốc của dự án:

```powershell
# 1. Tạo môi trường ảo tên "venv"
python -m venv venv

# 2. Kích hoạt môi trường ảo
# --- Trên Windows PowerShell:
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\venv\Scripts\Activate.ps1
# --- Trên Linux / macOS:
# source venv/bin/activate

# 3. Cập nhật pip và cài toàn bộ thư viện từ requirements.txt
python -m pip install --upgrade pip
pip install --default-timeout=1000 --retries 10 -r requirements.txt
```

### 2.3. Danh sách thư viện trong `requirements.txt`

| Thư viện | Vai trò trong v2 |
| :--- | :--- |
| `fastapi`, `uvicorn` | WebGIS Backend API & Static File Server (`server.py`) |
| `titiler.core` | Dynamic Tile Server cho Cloud Optimized GeoTIFF (`server.py`) |
| `rasterio` | Đọc/ghi GeoTIFF, chuyển đổi COG, build overviews (`ingest.py`, `detect.py`, `server.py`) |
| `pyproj` | Chuyển đổi hệ tọa độ bản đồ (ví dụ `EPSG:3857`) sang GPS `EPSG:4326` |
| `ultralytics` | Chạy mô hình YOLO nhận diện đối tượng (`detect.py`) |
| `torchvision` | Cung cấp `torchvision.ops.nms` cho thuật toán **Cross-tile NMS** chống trùng khung mép cắt |
| `numpy` | Xử lý mảng pixel từ các cửa sổ cắt ảnh (`rasterio.windows.Window`) |

---

## 3. Cấu trúc dự án & Cây thư mục chuẩn (v2)

```text
Bai_tap_lon/
├── config.py                  # Cấu hình trung tâm, tự set PROJ_LIB/PROJ_DATA, dò ảnh & model
├── ingest.py                  # Chuẩn hóa ảnh data/raw/*.tif -> data/processed/cog_*.tif
├── detect.py                  # Pipeline YOLO chính (Cross-tile NMS -> SQLite R-Tree + GeoJSON)
├── detect_to_geojson.py       # Wrapper tương thích ngược gọi từ detect.py
├── server.py                  # Server FastAPI + TiTiler + R-Tree API (/api/map-info, /api/detections)
├── index.html                 # Giao diện bản đồ Leaflet chính (kèm bảng thống kê & bounds chống 404)
├── frontend/
│   └── index.html             # Bản sao đồng bộ của giao diện chính
├── start.bat                  # Script Windows: chạy ingest.py -> bật server.py -> mở trình duyệt
├── CHAY_WEB.bat               # Script Windows: bật nhanh server.py -> mở trình duyệt
├── requirements.txt           # Danh sách thư viện chuẩn để pip install
├── .gitignore                 # Loại trừ venv/, *.tif, *.pt, data/detections.db khi push GitHub
├── venv/                      # [Tự tạo] Môi trường ảo Python
├── data/
│   ├── raw/                   # [Đặt ảnh vào đây] Ảnh .tif gốc từ WebODM
│   ├── processed/             # [Tự sinh] Ảnh COG đã tối ưu: cog_<ten_anh>.tif
│   └── detections.db          # [Tự sinh] SQLite + R-Tree lưu tọa độ đối tượng
└── models/                    # [Đặt model vào đây] Trọng số YOLO (.pt)
    └── yolo11x-visdrone.pt    # Khuyến nghị dùng model VisDrone cho ảnh trên cao
```

### Lưu ý quan trọng khi bổ sung dữ liệu (`.tif` và `.pt`) sau khi pull từ GitHub
Do GitHub giới hạn **100 MB/file**, các file ảnh `.tif` và trọng số `.pt` được loại trừ trong `.gitignore`. Sau khi clone/pull code về, người dùng cần tự đặt file vào đúng vị trí:

1. **Ảnh bản đồ (`.tif`):**
   - Đặt ảnh gốc từ WebODM vào `data/raw/`.
   - Hàm `find_latest_cog_tif()` trong `config.py` sẽ **ưu tiên lấy file `cog_*.tif` mới nhất trong `data/processed/`**; nếu chưa có mới tìm `*.tif` ở thư mục gốc.
2. **Trọng số YOLO (`.pt`):**
   - Đặt file model vào thư mục `models/` (hoặc thư mục gốc).
   - Hàm `resolve_model_path()` trong `config.py` tự động tìm theo thứ tự ưu tiên:
     1. `models/best.pt` hoặc `best.pt`
     2. `models/yolo11x-visdrone.pt` hoặc `yolo11x-visdrone.pt` *(khuyến nghị cho ảnh drone/trên cao)*
     3. `models/yolo11m.pt` hoặc `model/yolo11m.pt` *(chỉ dùng dự phòng; model COCO gốc dễ nhận diện nhầm trên góc nhìn từ trên xuống)*

---

## 4. Cấu hình đường dẫn & Tham số (v2)

- **Tự động cấu hình `PROJ_LIB` / `PROJ_DATA`:** Hàm `configure_proj_env()` trong `config.py` tự động trỏ về `<rasterio>/proj_data` bên trong môi trường Python đang chạy. Người dùng không cần chỉnh sửa đường dẫn thủ công kể cả khi đổi ổ đĩa, đổi tên thư mục hay chạy trên Linux/macOS.
- **Tùy chỉnh tham số bằng dòng lệnh (CLI):**
  - Chuẩn hóa lại toàn bộ COG (kể cả khi file đích đã tồn tại):
    ```powershell
    python ingest.py --force
    ```
  - Chạy YOLO với tùy chọn riêng:
    ```powershell
    # Chạy mặc định (tự lấy ảnh COG mới nhất + model ưu tiên)
    python detect.py

    # Hoặc chỉ định cụ thể ảnh, model, ngưỡng độ tin cậy:
    python detect.py --tif data/processed/cog_ten_anh.tif --model models/yolo11x-visdrone.pt --conf 0.30 --tile-size 640 --imgsz 1024
    ```

---

## 5. Quy trình chạy cho người mới pull v2 về

1. **Cài đặt thư viện** theo Mục 2 (`python -m venv venv` → `pip install -r requirements.txt`).
2. **Đặt dữ liệu đầu vào:**
   - Copy file ảnh `.tif` vào `data/raw/`.
   - Copy file trọng số YOLO (ví dụ `yolo11x-visdrone.pt` hoặc `best.pt`) vào `models/`.
3. **Chuẩn hóa ảnh & nhận diện đối tượng:**
   ```powershell
   .\venv\Scripts\Activate.ps1
   python ingest.py
   python detect.py
   ```
4. **Khởi động WebGIS Server:**
   - **Trên Windows:** Nhấp đúp `start.bat` (chạy `ingest.py` rồi mở web) hoặc `CHAY_WEB.bat` (mở thẳng web).
   - **Trên Linux/macOS hoặc chạy tay:**
     ```powershell
     python -m uvicorn server:app --host 127.0.0.1 --port 8000
     ```
5. Truy cập **`http://127.0.0.1:8000`** trên trình duyệt.

---

## 6. Danh sách API của Server (`server.py`)

| Endpoint | Phương thức | Mô tả |
| :--- | :--- | :--- |
| `/` | `GET` | Giao diện bản đồ WebGIS (`index.html`) |
| `/api/map-info` | `GET` | Trả về `tif_name`, `cog_path` và `bounds` (`EPSG:4326`) của ảnh mới nhất |
| `/api/current-tif` | `GET` | Endpoint tương thích ngược trả về `full_path` và `bounds` |
| `/api/detections` | `GET` | Truy vấn R-Tree trong `data/detections.db` theo `min_lon, min_lat, max_lon, max_lat`, trả về GeoJSON + `summary` |
| `/cog/tiles/...` | `GET` | Endpoint TiTiler cắt và trả về ảnh tile PNG cho Leaflet |
