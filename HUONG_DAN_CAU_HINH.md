# Hướng dẫn cấu hình & vận hành dự án — Phiên bản v2 (WebODM + TiTiler + YOLO + Thực vật)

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
   ├── /api/detections      (Truy vấn đối tượng theo khung nhìn bản đồ)
   ├── /api/veg-tiles/...   (Tile chỉ số thực vật VARI/ExG, tính bằng numpy)
   └── /api/vegetation      (Polygon vùng thực vật + thống kê độ phủ)
```

**Nhánh phân tích thực vật (bổ sung, chạy độc lập với YOLO):**

```text
Ảnh COG (data/processed/)
       │
       ▼  vegetation.py (ExG/VARI -> ngưỡng Otsu -> polygon -> diện tích theo UTM)
data/detections.db (bảng vegetation_*) + vegetation.geojson
       │
       ▼  server.py -> /api/vegetation, /api/vegetation-summary
Lớp polygon + bảng thống kê độ phủ trên WebGIS (chi tiết ở Mục 7)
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
| `numpy` | Xử lý mảng pixel từ các cửa sổ cắt ảnh (`rasterio.windows.Window`) và tính chỉ số thực vật |
| `shapely` (>= 2.0) | Tạo/làm mịn polygon, tính diện tích vùng thực vật (`vegetation.py`) |
| `scipy` | Làm sạch nhiễu mặt nạ thực vật (`vegetation.py`) |

---

## 3. Cấu trúc dự án & Cây thư mục chuẩn (v2)

```text
Bai_tap_lon/
├── config.py                  # Cấu hình trung tâm, tự set PROJ_LIB/PROJ_DATA, dò ảnh & model
├── ingest.py                  # Chuẩn hóa ảnh data/raw/*.tif -> data/processed/cog_*.tif
├── detect.py                  # Pipeline YOLO chính (Cross-tile NMS -> SQLite R-Tree + GeoJSON)
├── detect_to_geojson.py       # Wrapper tương thích ngược gọi từ detect.py
├── vegetation.py              # Tách vùng thực vật (ExG/VARI + Otsu) -> SQLite R-Tree + GeoJSON
├── server.py                  # Server FastAPI + TiTiler + R-Tree API (/api/map-info, /api/detections)
├── vegetation_tiles.py        # Tile chỉ số VARI/ExG + API /api/vegetation, /api/vegetation-summary
├── vegetation.geojson         # [Tự sinh] Polygon vùng thực vật
├── index.html                 # Bản sao giao diện (server.py phục vụ file trong frontend/)
├── frontend/
│   └── index.html             # Giao diện Leaflet chính do server.py phục vụ (sửa file này)
├── start.bat                  # Script Windows: chạy ingest.py -> bật server.py -> mở trình duyệt
├── CHAY_WEB.bat               # Script Windows: bật nhanh server.py -> mở trình duyệt
├── requirements.txt           # Danh sách thư viện chuẩn để pip install
├── .gitignore                 # Loại trừ venv/, *.tif, *.pt, data/detections.db khi push GitHub
├── venv/                      # [Tự tạo] Môi trường ảo Python
├── data/
│   ├── raw/                   # [Đặt ảnh vào đây] Ảnh .tif gốc từ WebODM
│   ├── processed/             # [Tự sinh] Ảnh COG đã tối ưu: cog_<ten_anh>.tif
│   └── detections.db          # [Tự sinh] SQLite + R-Tree: đối tượng YOLO (detections) và vùng thực vật (vegetation_*)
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
   python vegetation.py   # (tùy chọn) tách vùng thực vật, xem Mục 7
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
| `/api/veg-tiles/{z}/{x}/{y}.png` | `GET` | Tile chỉ số thực vật (tham số `url`, `index` = `vari`/`exg`, `vmin`, `vmax`). Chỉ đọc COG trong `data/processed/`. |
| `/api/vegetation` | `GET` | Truy vấn R-Tree polygon thực vật theo `min_lon, min_lat, max_lon, max_lat` (tối đa 3000 vùng lớn nhất), trả về GeoJSON |
| `/api/vegetation-summary` | `GET` | Thống kê: diện tích, % độ phủ, ngưỡng, hệ tọa độ UTM |

---

## 7. Phân tích thực vật từ ảnh RGB (VARI / ExG)

Phần bổ sung này cho phép **hiển thị chỉ số thực vật trên bản đồ**, **tách vùng cây xanh thành polygon** và **tính diện tích (ha) cùng % độ phủ**.

### 7.1. Giới hạn cần biết trước khi dùng

- Ảnh trực giao từ WebODM thường chỉ có **4 băng: R, G, B và Alpha** (Alpha chỉ là độ trong suốt). Ảnh **không có băng cận hồng ngoại (NIR)** nên **không tính được NDVI thật**. Dự án dùng **VARI** và **ExG**, là các chỉ số tính từ ba băng màu nhìn thấy.
- Các chỉ số này chỉ cho biết "vùng nào xanh". Chúng **không phân biệt được cây, cỏ và vật thể màu xanh** (ví dụ mái nhà xanh), và dễ nhầm bóng râm hoặc mặt nước tối với thực vật.
- Diện tích và % độ phủ là **số ước lượng**, không phải số đo chính xác.
- Ảnh đa phổ có băng NIR hoặc file đã có sẵn băng NDVI **chưa được hỗ trợ**. Code hiện chỉ đọc băng 1-3 (R, G, B). Muốn dùng loại ảnh đó cần mở rộng thêm.

### 7.2. Cài thêm thư viện

```powershell
pip install "shapely>=2.0" scipy
```


| Thư viện | Vai trò |
| :--- | :--- |
| `shapely` (>= 2.0) | Tạo, làm mịn polygon và tính diện tích (`vegetation.py`) |
| `scipy` | Làm sạch nhiễu cho mặt nạ thực vật (`vegetation.py`). Thư viện này thường có sẵn khi đã cài `ultralytics`. |

### 7.3. Các file liên quan

| File | Vai trò |
| :--- | :--- |
| `vegetation.py` | Tách vùng thực vật, tính diện tích và độ phủ, lưu vào SQLite R-Tree và `vegetation.geojson` |
| `vegetation_tiles.py` | Tile chỉ số VARI/ExG (`/api/veg-tiles/...`) và API vùng thực vật (`/api/vegetation`, `/api/vegetation-summary`) |
| `frontend/index.html` | Bảng chọn chỉ số, chú giải màu, lớp polygon và bảng thống kê độ phủ |


### 7.4. Quy trình chạy

```powershell
.\venv\Scripts\Activate.ps1
python ingest.py                 # chuẩn hóa ảnh sang COG (nếu chưa làm)
python vegetation.py             # tách vùng thực vật, tính diện tích và độ phủ
python -m uvicorn server:app --host 127.0.0.1 --port 8000
```

Sau đó mở `http://127.0.0.1:8000`. Cần chạy lại `python vegetation.py` mỗi khi **đổi ảnh** hoặc muốn **đổi ngưỡng / chỉ số**. Mỗi lần chạy sẽ ghi đè kết quả thực vật cũ.

### 7.5. Tham số dòng lệnh của `vegetation.py`

| Tham số | Mặc định | Ý nghĩa |
| :--- | :--- | :--- |
| `--tif` | ảnh COG mới nhất | Chỉ định file COG cụ thể |
| `--index` | `exg` | Chỉ số dùng để tạo mặt nạ: `exg` hoặc `vari` |
| `--threshold` | tự tính (Otsu) | Ngưỡng cố định. Pixel có giá trị chỉ số lớn hơn ngưỡng được coi là thực vật. |
| `--max-size` | `4096` | Cạnh dài tối đa (px) của lưới xử lý. Tăng lên nếu cần chi tiết hơn (tốn RAM hơn). |
| `--min-area` | `1.0` | Bỏ các polygon nhỏ hơn giá trị này (m²) |
| `--no-morphology` | tắt | Không làm sạch nhiễu mặt nạ |

```powershell
# Chạy mặc định
python vegetation.py

# Đổi ngưỡng thủ công, dùng VARI, giữ lại polygon nhỏ từ 0.5 m²
python vegetation.py --index vari --threshold 0.08 --min-area 0.5
```

Khi chạy xong, terminal in ra ngưỡng đã dùng, hệ tọa độ tính diện tích, diện tích thực vật (ha) và độ phủ (%).

### 7.6. Dữ liệu tạo ra

- **`data/detections.db`** có thêm 3 bảng (cùng file với dữ liệu YOLO, `detect.py` không xóa các bảng này):
  - `vegetation_zones`: từng polygon (loại `vegetation`, diện tích m², khung bao, hình học GeoJSON)
  - `vegetation_idx`: chỉ mục không gian R-Tree cho truy vấn theo khung nhìn
  - `vegetation_summary`: tóm tắt (chỉ số, ngưỡng, hệ tọa độ UTM, diện tích, % độ phủ)
- **`vegetation.geojson`** ở thư mục gốc: toàn bộ polygon để mở bằng phần mềm GIS khác.

Bảng `vegetation_zones` có sẵn cột `class_name` để sau này thêm các loại vùng khác (nước, đất...).

### 7.7. Cách dùng trên giao diện web

- **Bảng "Chỉ số thực vật (RGB)"** (góc trái): chọn VARI hoặc ExG, chỉnh độ mờ. Có chú giải màu (đỏ là ít xanh, xanh đậm là nhiều xanh). Chỉ số mặc định tắt.
- **Thống kê thực vật** (cùng bảng): độ phủ, diện tích (ha), số vùng, chỉ số và ngưỡng đã dùng.
- **Menu layer** (góc phải): bật **"Vùng thực vật (polygon)"** để xem polygon, bấm vào một vùng để xem diện tích. Layer **"Chỉ số thực vật"** là lớp tô màu theo chỉ số.
- Lớp tô màu chỉ hiển thị từ mức zoom 10 trở lên.
- Nếu màu bị đỏ hoặc xanh toàn bộ, chỉnh khoảng giá trị `rescale` của từng chỉ số trong `VEG_INDICES` ở `frontend/index.html` (mặc định VARI: -0.2 đến 0.6, ExG: -0.1 đến 0.5).

### 7.8. Cách tính

1. Đọc ảnh ở độ phân giải đã giảm (tối đa `--max-size` px), dùng băng Alpha để bỏ vùng trong suốt.
2. Tính chỉ số, chọn ngưỡng (Otsu hoặc `--threshold`), làm sạch nhiễu, rồi chuyển mặt nạ thành polygon.
3. Hệ tọa độ tính diện tích là **UTM, tự chọn theo tọa độ tâm ảnh** (ví dụ Hà Nội dùng EPSG:32648). Không tính trực tiếp trên EPSG:3857 vì diện tích ở vĩ độ cao bị phóng đại đáng kể.
4. **Độ phủ (%)** = tổng diện tích polygon thực vật / diện tích vùng ảnh hợp lệ (không tính vùng trong suốt).

### 7.9. Xử lý sự cố

| Triệu chứng | Nguyên nhân thường gặp | Cách xử lý |
| :--- | :--- | :--- |
| Mở web báo `404 Not Found` ở `/` | `server.py` phục vụ giao diện từ thư mục `frontend/`, nhưng `index.html` không có trong đó | Đặt (hoặc sao chép) `index.html` vào `frontend/`, rồi khởi động lại server |
| Bảng báo "Chưa có dữ liệu thực vật" | Chưa chạy `vegetation.py`, hoặc `detections.db` bị xóa | Chạy `python vegetation.py` rồi tải lại trang |
| Lớp "Chỉ số thực vật" không hiện, log báo `404` ở `/api/veg-tiles/...` | Chưa gắn router, hoặc `include_router(veg_router)` nằm sau `app.mount("/", ...)` | Xem Mục 7.3 |
| Lỗi `403 Đường dẫn không hợp lệ` | Endpoint chỉ đọc file COG nằm trong `data/processed/` | Dùng đúng ảnh COG do `ingest.py` tạo |
| `ModuleNotFoundError: shapely` hoặc `scipy` | Chưa cài thư viện | `pip install "shapely>=2.0" scipy` |
| Polygon phủ cả bóng râm, mặt nước hoặc bỏ sót cây | Ngưỡng Otsu tự động chưa phù hợp ảnh | Chạy lại với `--threshold` khác hoặc `--index vari` rồi so với ảnh thực tế |
| Tile chỉ số trắng khi tự gọi `/cog/tiles/...&expression=...` | Với titiler-core 2.4.1 và rio-tiler 9.4.14, tham số `expression` trả ảnh trắng trên ảnh này | Không dùng `expression` của TiTiler. Dự án dùng endpoint riêng `/api/veg-tiles/...` tính bằng numpy. |
