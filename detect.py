import os
import glob
import sqlite3
import numpy as np
import rasterio
from rasterio.windows import Window
from pyproj import Transformer
from ultralytics import YOLO

PROCESSED_DIR = os.path.join("data", "processed")
# Nếu đã tải file đặt trong thư mục models/ thì dùng dòng dưới:
MODEL_PATH = os.path.join("models", "yolo11m.pt")
# Hoặc để chuỗi "yolo11m.pt" để thư viện tự tải về nếu chưa có file:
# MODEL_PATH = "yolo11m.pt"

DB_PATH = os.path.join("data", "detections.db")

TILE_SIZE = 1024
OVERLAP = 128
CONF_THRESHOLD = 0.35  # Đặt 0.35 cho góc nhìn trên cao để tránh bỏ sót xe/vật thể nhỏ

def init_db():
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("DROP TABLE IF EXISTS detections")
    cur.execute("DROP TABLE IF EXISTS detections_idx")
    cur.execute("""
        CREATE TABLE detections (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tif_name TEXT,
            class_name TEXT,
            confidence REAL,
            min_lon REAL, min_lat REAL,
            max_lon REAL, max_lat REAL
        )
    """)
    cur.execute("""
        CREATE VIRTUAL TABLE detections_idx USING rtree(
            id, min_lon, max_lon, min_lat, max_lat
        )
    """)
    conn.commit()
    return conn

def run_detection():
    tif_files = glob.glob(os.path.join(PROCESSED_DIR, "cog_*.tif"))
    if not tif_files:
        print("Chưa có file COG trong data/processed/. Hãy chạy ingest.py trước.")
        return

    tif_path = max(tif_files, key=os.path.getmtime)
    tif_name = os.path.basename(tif_path)
    
    print(f"Đang nạp mô hình {MODEL_PATH}...")
    model = YOLO(MODEL_PATH)
    
    conn = init_db()
    cur = conn.cursor()

    with rasterio.open(tif_path) as src:
        width, height = src.width, src.height
        transform = src.transform
        transformer = Transformer.from_crs(src.crs, "EPSG:4326", always_xy=True)

        step = TILE_SIZE - OVERLAP
        count = 0
        for y in range(0, height, step):
            for x in range(0, width, step):
                window = Window(x, y, min(TILE_SIZE, width - x), min(TILE_SIZE, height - y))
                img_rgb = np.transpose(src.read([1, 2, 3], window=window), (1, 2, 0))

                if np.all(img_rgb == 0) or np.all(img_rgb == 255):
                    continue

                # Giữ nguyên imgsz=TILE_SIZE (1024) để yolo11m bắt tốt vật thể nhỏ
                results = model.predict(
                    img_rgb,
                    imgsz=TILE_SIZE,
                    conf=CONF_THRESHOLD,
                    iou=0.45,
                    agnostic_nms=True,
                    verbose=False
                )

                for box in results[0].boxes:
                    bx1, by1, bx2, by2 = box.xyxy[0].cpu().numpy()
                    gx1, gy1, gx2, gy2 = x + bx1, y + by1, x + bx2, y + by2

                    x_min_m, y_max_m = rasterio.transform.xy(transform, gy1, gx1)
                    x_max_m, y_min_m = rasterio.transform.xy(transform, gy2, gx2)
                    min_lon, max_lat = transformer.transform(x_min_m, y_max_m)
                    max_lon, min_lat = transformer.transform(x_max_m, y_min_m)

                    cls_name = model.names[int(box.cls[0])]
                    conf = round(float(box.conf[0]), 3)

                    cur.execute(
                        "INSERT INTO detections (tif_name, class_name, confidence, min_lon, min_lat, max_lon, max_lat) VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (tif_name, cls_name, conf, min_lon, min_lat, max_lon, max_lat)
                    )
                    row_id = cur.lastrowid
                    cur.execute(
                        "INSERT INTO detections_idx (id, min_lon, max_lon, min_lat, max_lat) VALUES (?, ?, ?, ?, ?)",
                        (row_id, min_lon, max_lon, min_lat, max_lat)
                    )
                    count += 1

    conn.commit()
    conn.close()
    print(f"[DETECT OK] Đã lưu {count} đối tượng vào CSDL không gian {DB_PATH}")

if __name__ == "__main__":
    run_detection()