import os

# Ép PROJ trỏ về đúng bộ dữ liệu bên trong venv
base_dir = os.path.dirname(os.path.abspath(__file__))
venv_proj = os.path.join(base_dir, "venv", "Lib", "site-packages", "rasterio", "proj_data")
os.environ["PROJ_LIB"] = venv_proj
os.environ["PROJ_DATA"] = venv_proj

import json
import numpy as np
import rasterio
from rasterio.windows import Window
from pyproj import Transformer
from ultralytics import YOLO

# --- 1. SỬA TÊN FILE CỦA BẠN Ở ĐÂY ---
TIF_PATH = "ortho_cog_3857.tif"      # Tên file ảnh TIFF đã chuẩn hóa GDAL
MODEL_PATH = "best.pt"               # Tên file checkpoint YOLO (.pt)
OUTPUT_GEOJSON = "detections.geojson"

TILE_SIZE = 1024                     # Cắt ảnh lớn thành từng ô 1024x1024 để YOLO nhìn rõ vật thể nhỏ
OVERLAP = 128                        # Chồng lấn mép 128px để không cắt đôi đối tượng
CONF_THRESHOLD = 0.4                 # Ngưỡng độ tin cậy (0.0 -> 1.0)

model = YOLO(MODEL_PATH)
features = []

with rasterio.open(TIF_PATH) as src:
    width, height = src.width, src.height
    transform = src.transform
    transformer = Transformer.from_crs(src.crs, "EPSG:4326", always_xy=True)

    # Tính tọa độ tâm bức ảnh để lát nữa dán vào file HTML
    center_x, center_y = rasterio.transform.xy(transform, height // 2, width // 2)
    center_lon, center_lat = transformer.transform(center_x, center_y)
    print(f"\n[QUAN TRỌNG] Copy tọa độ này dán vào index.html: [{center_lat:.6f}, {center_lon:.6f}]\n")

    step = TILE_SIZE - OVERLAP
    for y in range(0, height, step):
        for x in range(0, width, step):
            win_w = min(TILE_SIZE, width - x)
            win_h = min(TILE_SIZE, height - y)
            window = Window(x, y, win_w, win_h)

            img_data = src.read([1, 2, 3], window=window)
            img_rgb = np.transpose(img_data, (1, 2, 0))

            # Bỏ qua vùng viền đen/trắng rỗng xung quanh ảnh trực giao
            if np.all(img_rgb == 0) or np.all(img_rgb == 255):
                continue

            results = model.predict(img_rgb, conf=CONF_THRESHOLD, verbose=False)

            for box in results[0].boxes:
                bx1, by1, bx2, by2 = box.xyxy[0].cpu().numpy()
                gx1, gy1 = x + bx1, y + by1
                gx2, gy2 = x + bx2, y + by2

                # Đổi 4 góc khung nhận diện từ Pixel sang GPS (Lon, Lat)
                corners_px = [(gx1, gy1), (gx2, gy1), (gx2, gy2), (gx1, gy2), (gx1, gy1)]
                polygon_coords = []
                for col, row in corners_px:
                    map_x, map_y = rasterio.transform.xy(transform, row, col)
                    lon, lat = transformer.transform(map_x, map_y)
                    polygon_coords.append([lon, lat])

                cls_id = int(box.cls[0])
                features.append({
                    "type": "Feature",
                    "properties": {
                        "class": model.names[cls_id],
                        "confidence": round(float(box.conf[0]), 3)
                    },
                    "geometry": {
                        "type": "Polygon",
                        "coordinates": [polygon_coords]
                    }
                })

with open(OUTPUT_GEOJSON, "w", encoding="utf-8") as f:
    json.dump({"type": "FeatureCollection", "features": features}, f, ensure_ascii=False, indent=2)

print(f"[HOÀN THÀNH] Đã nhận diện {len(features)} đối tượng và lưu vào {OUTPUT_GEOJSON}")