"""Tile chỉ số thực vật (VARI, ExG) tính trực tiếp bằng numpy, kèm API vùng thực vật.

Không phụ thuộc vào tham số expression/colormap của TiTiler nên chạy ổn định
giữa các phiên bản titiler/rio-tiler.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Optional

import numpy as np
from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response
from rio_tiler.errors import TileOutsideBounds
from rio_tiler.io import Reader
from rio_tiler.utils import render

from config import DB_PATH, PROCESSED_DIR

router = APIRouter()

TILE_SIZE = 256
EPS = 1e-4

# Ảnh có 4 băng: R, G, B, Alpha. Chỉ đọc 3 băng đầu; alpha được dùng làm mask.
INDICES = {
    "vari": (lambda r, g, b: (g - r) / (g + r - b + EPS), -0.2, 0.6),
    "exg": (lambda r, g, b: (2.0 * g - r - b) / (r + g + b + EPS), -0.1, 0.5),
}

# Bảng màu RdYlGn (đỏ -> vàng -> xanh), nội suy thành 256 màu
_STOPS = np.array(
    [
        [165, 0, 38],
        [244, 109, 67],
        [254, 224, 139],
        [166, 217, 106],
        [26, 152, 80],
    ],
    dtype=np.float32,
)


def _build_lut() -> np.ndarray:
    positions = np.linspace(0, 1, len(_STOPS))
    samples = np.linspace(0, 1, 256)
    channels = [np.interp(samples, positions, _STOPS[:, c]) for c in range(3)]
    return np.stack(channels, axis=1).astype(np.uint8)


LUT = _build_lut()


def _png(rgb: np.ndarray, mask: np.ndarray) -> Response:
    content = render(rgb, mask=mask, img_format="PNG")
    return Response(
        content,
        media_type="image/png",
        headers={"Cache-Control": "public, max-age=300"},
    )


def _transparent_tile() -> Response:
    rgb = np.zeros((3, TILE_SIZE, TILE_SIZE), dtype=np.uint8)
    mask = np.zeros((TILE_SIZE, TILE_SIZE), dtype=np.uint8)
    return _png(rgb, mask)


@router.get("/api/veg-tiles/{z}/{x}/{y}.png")
def vegetation_tile(
    z: int,
    x: int,
    y: int,
    url: str = Query(..., description="Đường dẫn file COG trong data/processed/"),
    index: str = Query("vari"),
    vmin: Optional[float] = Query(None),
    vmax: Optional[float] = Query(None),
):
    if index not in INDICES:
        raise HTTPException(status_code=400, detail=f"Chỉ số không hỗ trợ: {index}")

    # Chỉ cho đọc file nằm trong data/processed/
    path = Path(url).resolve()
    if PROCESSED_DIR.resolve() not in path.parents:
        raise HTTPException(status_code=403, detail="Đường dẫn không hợp lệ.")
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Không tìm thấy file COG.")

    func, default_min, default_max = INDICES[index]
    lo = default_min if vmin is None else vmin
    hi = default_max if vmax is None else vmax
    if hi <= lo:
        raise HTTPException(status_code=400, detail="vmax phải lớn hơn vmin.")

    try:
        with Reader(str(path)) as src:
            img = src.tile(x, y, z, tilesize=TILE_SIZE, indexes=(1, 2, 3))
    except TileOutsideBounds:
        return _transparent_tile()

    r, g, b = img.array.data.astype("float32")
    with np.errstate(divide="ignore", invalid="ignore"):
        values = func(r, g, b)
    values = np.nan_to_num(values, nan=lo, posinf=hi, neginf=lo)

    t = np.clip((values - lo) / (hi - lo), 0.0, 1.0)
    colored = LUT[(t * 255).astype(np.uint8)]  # (h, w, 3)
    rgb = np.transpose(colored, (2, 0, 1))

    mask = img.mask
    if mask.ndim == 3:
        mask = mask[0]
    return _png(rgb, mask.astype(np.uint8))


# ---------------------------------------------------------------------------
# API vùng thực vật (dữ liệu do vegetation.py tạo ra)
# ---------------------------------------------------------------------------
_EMPTY_COLLECTION = {"type": "FeatureCollection", "features": [], "truncated": False}


@router.get("/api/vegetation")
def get_vegetation(
    min_lon: Optional[float] = Query(None),
    min_lat: Optional[float] = Query(None),
    max_lon: Optional[float] = Query(None),
    max_lat: Optional[float] = Query(None),
    limit: int = Query(3000, ge=1, le=20000),
):
    """Truy vấn polygon thực vật theo khung nhìn (R-Tree), ưu tiên vùng lớn nhất."""
    if not DB_PATH.exists():
        return dict(_EMPTY_COLLECTION)

    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    try:
        if None not in (min_lon, min_lat, max_lon, max_lat):
            rows = conn.execute(
                """
                SELECT v.id, v.class_name, v.area_m2, v.geometry
                FROM vegetation_zones v JOIN vegetation_idx i ON v.id = i.id
                WHERE i.max_lon >= ? AND i.min_lon <= ? AND i.max_lat >= ? AND i.min_lat <= ?
                ORDER BY v.area_m2 DESC LIMIT ?
                """,
                (min_lon, max_lon, min_lat, max_lat, limit + 1),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT id, class_name, area_m2, geometry FROM vegetation_zones ORDER BY area_m2 DESC LIMIT ?",
                (limit + 1,),
            ).fetchall()
    except sqlite3.Error:
        return dict(_EMPTY_COLLECTION)
    finally:
        conn.close()

    truncated = len(rows) > limit
    features = [
        {
            "type": "Feature",
            "properties": {"id": r["id"], "class": r["class_name"], "area_m2": r["area_m2"]},
            "geometry": json.loads(r["geometry"]),
        }
        for r in rows[:limit]
    ]
    return {"type": "FeatureCollection", "features": features, "truncated": truncated}


@router.get("/api/vegetation-summary")
def get_vegetation_summary():
    """Thống kê tổng hợp: diện tích, % độ phủ, ngưỡng và hệ tọa độ đã dùng."""
    if not DB_PATH.exists():
        return {}
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    try:
        row = conn.execute("SELECT * FROM vegetation_summary LIMIT 1").fetchone()
    except sqlite3.Error:
        return {}
    finally:
        conn.close()
    return dict(row) if row else {}
