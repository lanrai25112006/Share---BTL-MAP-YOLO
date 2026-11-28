"""Nhận diện đối tượng YOLO theo lưới tile có Cross-tile NMS, lưu SQLite R-Tree và GeoJSON."""

from __future__ import annotations

import argparse
import json
import sqlite3
from collections import Counter
from pathlib import Path
from typing import List, Optional, Tuple

from config import (
    DB_PATH,
    DEFAULT_CRS,
    GEOJSON_PATH,
    WGS84_CRS,
    configure_proj_env,
    ensure_directories,
    find_latest_cog_tif,
    resolve_model_path,
)

configure_proj_env()

import numpy as np
import rasterio
import torch
from pyproj import Transformer
from rasterio.crs import CRS
from rasterio.windows import Window
from torchvision.ops import nms
from ultralytics import YOLO

DEFAULT_TILE_SIZE = 640
DEFAULT_OVERLAP = 128
DEFAULT_IMGSZ = 1024
DEFAULT_CONF = 0.30
DEFAULT_IOU = 0.45


def init_db(db_path: Path) -> sqlite3.Connection:
    """Khởi tạo bảng detections và chỉ mục không gian R-Tree trong SQLite."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    cur = conn.cursor()
    cur.execute("DROP TABLE IF EXISTS detections")
    cur.execute("DROP TABLE IF EXISTS detections_idx")
    cur.execute(
        """
        CREATE TABLE detections (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tif_name TEXT NOT NULL,
            class_name TEXT NOT NULL,
            confidence REAL NOT NULL,
            min_lon REAL NOT NULL,
            min_lat REAL NOT NULL,
            max_lon REAL NOT NULL,
            max_lat REAL NOT NULL
        )
        """
    )
    cur.execute(
        """
        CREATE VIRTUAL TABLE detections_idx USING rtree(
            id, min_lon, max_lon, min_lat, max_lat
        )
        """
    )
    conn.commit()
    return conn


def apply_cross_tile_nms(
    raw_boxes: List[Tuple[float, float, float, float, float, int]],
    iou_threshold: float = DEFAULT_IOU,
) -> List[Tuple[float, float, float, float, float, int]]:
    """Loại bỏ các khung nhận diện trùng lặp ở vùng chồng lấn giữa các ô ảnh."""
    if not raw_boxes:
        return []

    boxes_tensor = torch.tensor([b[:4] for b in raw_boxes], dtype=torch.float32)
    scores_tensor = torch.tensor([b[4] for b in raw_boxes], dtype=torch.float32)
    keep_indices = nms(boxes_tensor, scores_tensor, iou_threshold).tolist()
    return [raw_boxes[i] for i in keep_indices]


def save_outputs(
    tif_name: str,
    detections: List[dict],
    db_path: Path = DB_PATH,
    geojson_path: Path = GEOJSON_PATH,
) -> None:
    """Lưu đồng thời kết quả vào SQLite R-Tree và file GeoJSON."""
    conn = init_db(db_path)
    cur = conn.cursor()
    features = []

    for det in detections:
        cur.execute(
            """
            INSERT INTO detections (tif_name, class_name, confidence, min_lon, min_lat, max_lon, max_lat)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                tif_name,
                det["class_name"],
                det["confidence"],
                det["min_lon"],
                det["min_lat"],
                det["max_lon"],
                det["max_lat"],
            ),
        )
        row_id = cur.lastrowid
        cur.execute(
            "INSERT INTO detections_idx (id, min_lon, max_lon, min_lat, max_lat) VALUES (?, ?, ?, ?, ?)",
            (row_id, det["min_lon"], det["max_lon"], det["min_lat"], det["max_lat"]),
        )

        features.append(
            {
                "type": "Feature",
                "properties": {
                    "id": row_id,
                    "class": det["class_name"],
                    "confidence": det["confidence"],
                },
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [
                        [
                            [det["min_lon"], det["max_lat"]],
                            [det["max_lon"], det["max_lat"]],
                            [det["max_lon"], det["min_lat"]],
                            [det["min_lon"], det["min_lat"]],
                            [det["min_lon"], det["max_lat"]],
                        ]
                    ],
                },
            }
        )

    conn.commit()
    conn.close()

    with open(geojson_path, "w", encoding="utf-8") as f:
        json.dump({"type": "FeatureCollection", "features": features}, f, ensure_ascii=False, indent=2)


def run_detection(
    tif_path: Optional[str] = None,
    model_path: Optional[str] = None,
    tile_size: int = DEFAULT_TILE_SIZE,
    overlap: int = DEFAULT_OVERLAP,
    imgsz: int = DEFAULT_IMGSZ,
    conf_threshold: float = DEFAULT_CONF,
    iou_threshold: float = DEFAULT_IOU,
) -> int:
    """Chạy YOLO trên ảnh GeoTIFF với Cross-tile NMS và lưu kết quả vào DB + GeoJSON."""
    ensure_directories()

    target_tif = Path(tif_path) if tif_path else find_latest_cog_tif()
    if not target_tif or not target_tif.exists():
        print("Không tìm thấy file .tif nào. Hãy đặt ảnh vào data/raw/ và chạy ingest.py.")
        return 0

    resolved_model = resolve_model_path(model_path)
    print(f"[YOLO] Ảnh đầu vào : {target_tif.name}")
    print(f"[YOLO] Mô hình     : {resolved_model}")
    print(f"[YOLO] Tham số     : tile={tile_size}, overlap={overlap}, imgsz={imgsz}, conf={conf_threshold}")

    model = YOLO(resolved_model)
    raw_boxes: List[Tuple[float, float, float, float, float, int]] = []

    with rasterio.open(target_tif) as src:
        width, height = src.width, src.height
        transform = src.transform
        src_crs = src.crs if (src.crs and src.crs.to_epsg()) else CRS.from_string(DEFAULT_CRS)
        transformer = Transformer.from_crs(src_crs, WGS84_CRS, always_xy=True)

        step = max(1, tile_size - overlap)
        band_indices = [1, 2, 3] if src.count >= 3 else [1]

        for y in range(0, height, step):
            for x in range(0, width, step):
                window = Window(x, y, min(tile_size, width - x), min(tile_size, height - y))
                data = src.read(band_indices, window=window)
                if len(band_indices) == 1:
                    data = np.repeat(data, 3, axis=0)
                img_rgb = np.transpose(data, (1, 2, 0))

                if np.all(img_rgb == 0) or np.all(img_rgb == 255):
                    continue

                # Ultralytics nhận numpy array theo chuẩn BGR (OpenCV)
                img_bgr = img_rgb[:, :, ::-1]
                results = model.predict(
                    img_bgr,
                    imgsz=imgsz,
                    conf=conf_threshold,
                    iou=iou_threshold,
                    agnostic_nms=True,
                    verbose=False,
                )

                for box in results[0].boxes:
                    bx1, by1, bx2, by2 = box.xyxy[0].cpu().numpy()
                    raw_boxes.append(
                        (
                            float(x + bx1),
                            float(y + by1),
                            float(x + bx2),
                            float(y + by2),
                            float(box.conf[0]),
                            int(box.cls[0]),
                        )
                    )

    clean_boxes = apply_cross_tile_nms(raw_boxes, iou_threshold=iou_threshold)
    print(f"[NMS] Lọc trùng mép cắt: {len(raw_boxes)} -> {len(clean_boxes)} đối tượng")

    detections = []
    class_counts: Counter = Counter()
    for gx1, gy1, gx2, gy2, conf, cls_id in clean_boxes:
        x_min_m, y_max_m = rasterio.transform.xy(transform, gy1, gx1)
        x_max_m, y_min_m = rasterio.transform.xy(transform, gy2, gx2)
        min_lon, max_lat = transformer.transform(x_min_m, y_max_m)
        max_lon, min_lat = transformer.transform(x_max_m, y_min_m)

        cls_name = model.names[cls_id]
        class_counts[cls_name] += 1
        detections.append(
            {
                "class_name": cls_name,
                "confidence": round(conf, 3),
                "min_lon": min_lon,
                "min_lat": min_lat,
                "max_lon": max_lon,
                "max_lat": max_lat,
            }
        )

    save_outputs(target_tif.name, detections)
    print(f"[DETECT OK] Đã lưu {len(detections)} đối tượng vào {DB_PATH.name} và {GEOJSON_PATH.name}")
    print(f"[THỐNG KÊ] {dict(class_counts)}")
    return len(detections)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Nhận diện đối tượng YOLO trên ảnh trực giao.")
    parser.add_argument("--tif", help="Đường dẫn file .tif cụ thể (mặc định chọn ảnh mới nhất).")
    parser.add_argument("--model", help="Đường dẫn file trọng số .pt.")
    parser.add_argument("--tile-size", type=int, default=DEFAULT_TILE_SIZE)
    parser.add_argument("--overlap", type=int, default=DEFAULT_OVERLAP)
    parser.add_argument("--imgsz", type=int, default=DEFAULT_IMGSZ)
    parser.add_argument("--conf", type=float, default=DEFAULT_CONF)
    args = parser.parse_args()

    run_detection(
        tif_path=args.tif,
        model_path=args.model,
        tile_size=args.tile_size,
        overlap=args.overlap,
        imgsz=args.imgsz,
        conf_threshold=args.conf,
    )
