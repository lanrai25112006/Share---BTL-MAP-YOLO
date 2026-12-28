"""WebGIS Server (FastAPI + TiTiler + SQLite R-Tree) phục vụ ảnh COG và kết quả YOLO."""

from __future__ import annotations

import sqlite3
from collections import Counter
from typing import Optional

from config import (
    FRONTEND_DIR,
    DB_PATH,
    DEFAULT_CRS,
    WGS84_CRS,
    configure_proj_env,
    find_latest_cog_tif,
)
from vegetation_tiles import router as veg_router

configure_proj_env()

import rasterio
from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from rasterio.crs import CRS
from rasterio.warp import transform_bounds
from titiler.core.errors import DEFAULT_STATUS_CODES, add_exception_handlers
from titiler.core.factory import TilerFactory

app = FastAPI(title="WebODM + YOLO Auto Server")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def _get_current_tif_metadata() -> dict:
    """Đọc đường dẫn và khung tọa độ GPS (EPSG:4326) của file COG/TIFF mới nhất."""
    tif_path = find_latest_cog_tif()
    if not tif_path or not tif_path.exists():
        return {"error": "Không tìm thấy file .tif nào trong data/processed/ hoặc thư mục gốc!"}

    with rasterio.open(tif_path) as src:
        src_crs = src.crs if (src.crs and src.crs.to_epsg()) else CRS.from_string(DEFAULT_CRS)
        min_lon, min_lat, max_lon, max_lat = transform_bounds(src_crs, WGS84_CRS, *src.bounds)

    normalized_path = str(tif_path).replace("\\", "/")
    return {
        "tif_name": tif_path.name,
        "cog_path": normalized_path,
        "full_path": normalized_path,
        "bounds": [min_lon, min_lat, max_lon, max_lat],
    }


@app.get("/api/map-info")
def map_info():
    """Trả về thông tin ảnh COG và khung tọa độ bản đồ."""
    return _get_current_tif_metadata()


@app.get("/api/current-tif")
def current_tif():
    """Endpoint tương thích ngược cho frontend cũ."""
    return _get_current_tif_metadata()


@app.get("/api/detections")
def get_detections(
    min_lon: Optional[float] = Query(None),
    min_lat: Optional[float] = Query(None),
    max_lon: Optional[float] = Query(None),
    max_lat: Optional[float] = Query(None),
):
    """Truy vấn đối tượng YOLO từ SQLite R-Tree theo khung nhìn bản đồ (GeoJSON FeatureCollection)."""
    if not DB_PATH.exists():
        return {"type": "FeatureCollection", "features": [], "summary": {}}

    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    try:
        if None not in (min_lon, min_lat, max_lon, max_lat):
            cur.execute(
                """
                SELECT d.id, d.class_name, d.confidence, d.min_lon, d.min_lat, d.max_lon, d.max_lat
                FROM detections d
                JOIN detections_idx idx ON d.id = idx.id
                WHERE idx.max_lon >= ? AND idx.min_lon <= ?
                  AND idx.max_lat >= ? AND idx.min_lat <= ?
                """,
                (min_lon, max_lon, min_lat, max_lat),
            )
        else:
            cur.execute(
                "SELECT id, class_name, confidence, min_lon, min_lat, max_lon, max_lat FROM detections"
            )
        rows = cur.fetchall()
    except sqlite3.Error:
        rows = []
    finally:
        conn.close()

    features = []
    summary: Counter = Counter()
    for row in rows:
        summary[row["class_name"]] += 1
        features.append(
            {
                "type": "Feature",
                "properties": {
                    "id": row["id"],
                    "class": row["class_name"],
                    "confidence": row["confidence"],
                },
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [
                        [
                            [row["min_lon"], row["max_lat"]],
                            [row["max_lon"], row["max_lat"]],
                            [row["max_lon"], row["min_lat"]],
                            [row["min_lon"], row["min_lat"]],
                            [row["min_lon"], row["max_lat"]],
                        ]
                    ],
                },
            }
        )

    return {
        "type": "FeatureCollection",
        "features": features,
        "summary": dict(summary),
    }


cog = TilerFactory()
app.include_router(cog.router, prefix="/cog", tags=["Cloud Optimized GeoTIFF"])
add_exception_handlers(app, DEFAULT_STATUS_CODES)
app.include_router(veg_router)
app.mount("/", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="static")
