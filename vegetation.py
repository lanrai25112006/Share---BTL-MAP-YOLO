"""Tách vùng thực vật từ ảnh COG RGB, tính diện tích (ha) và % độ phủ.

Quy trình: đọc ảnh ở độ phân giải giảm (tối đa --max-size px) -> tính ExG/VARI
-> ngưỡng Otsu (hoặc --threshold) -> làm sạch nhiễu -> polygon -> diện tích theo UTM.
Kết quả lưu vào SQLite R-Tree (vegetation_zones) và vegetation.geojson.

Lưu ý: ảnh RGB không có băng NIR nên đây là ước lượng "vùng xanh", không phân
biệt được cây, cỏ hay vật thể màu xanh. Cấu trúc có sẵn cột class_name để sau
này thêm các loại vùng khác.
"""

from __future__ import annotations

import argparse
import json
import math
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Optional

from config import (
    BASE_DIR,
    DB_PATH,
    DEFAULT_CRS,
    WGS84_CRS,
    configure_proj_env,
    ensure_directories,
    find_latest_cog_tif,
)

configure_proj_env()

import numpy as np
import rasterio
from pyproj import Transformer
from rasterio.crs import CRS
from rasterio.enums import Resampling
from rasterio.features import shapes
from rasterio.transform import Affine
import shapely
from shapely.geometry import Polygon, mapping, shape

from vegetation_tiles import INDICES

VEG_GEOJSON_PATH = BASE_DIR / "vegetation.geojson"
CLASS_NAME = "vegetation"
DEFAULT_MAX_SIZE = 4096
DEFAULT_MIN_AREA_M2 = 1.0
VALUE_RANGE = (-1.0, 2.0)


def project_geom(geom, transformer: Transformer):
    """Chuyển hệ tọa độ cho một geometry shapely (cần shapely >= 2.0)."""
    return shapely.transform(
        geom, lambda c: np.column_stack(transformer.transform(c[:, 0], c[:, 1]))
    )


def utm_epsg_for(lon: float, lat: float) -> int:
    """Chọn vùng UTM theo tọa độ tâm ảnh (WGS84)."""
    zone = int((lon + 180.0) // 6.0) + 1
    zone = min(max(zone, 1), 60)
    return (32600 if lat >= 0 else 32700) + zone


def otsu_threshold(values: np.ndarray, bins: int = 300) -> float:
    """Ngưỡng Otsu tính trên histogram của các giá trị chỉ số."""
    hist, edges = np.histogram(values, bins=bins, range=VALUE_RANGE)
    hist = hist.astype(np.float64)
    total = hist.sum()
    if total == 0:
        raise ValueError("Không có pixel hợp lệ để tính ngưỡng.")
    centers = (edges[:-1] + edges[1:]) / 2.0
    w0 = np.cumsum(hist)
    w1 = total - w0
    m0 = np.cumsum(hist * centers)
    with np.errstate(divide="ignore", invalid="ignore"):
        mean0 = m0 / w0
        mean1 = (m0[-1] - m0) / w1
        between = w0 * w1 * (mean0 - mean1) ** 2
    between = np.nan_to_num(between)
    return float(centers[int(np.argmax(between))])


def init_tables(conn: sqlite3.Connection) -> None:
    cur = conn.cursor()
    for name in ("vegetation_zones", "vegetation_idx", "vegetation_summary"):
        cur.execute(f"DROP TABLE IF EXISTS {name}")
    cur.execute(
        """
        CREATE TABLE vegetation_zones (
            id INTEGER PRIMARY KEY,
            tif_name TEXT NOT NULL,
            class_name TEXT NOT NULL,
            area_m2 REAL NOT NULL,
            min_lon REAL NOT NULL,
            min_lat REAL NOT NULL,
            max_lon REAL NOT NULL,
            max_lat REAL NOT NULL,
            geometry TEXT NOT NULL
        )
        """
    )
    cur.execute(
        "CREATE VIRTUAL TABLE vegetation_idx USING rtree(id, min_lon, max_lon, min_lat, max_lat)"
    )
    cur.execute(
        """
        CREATE TABLE vegetation_summary (
            tif_name TEXT,
            index_name TEXT,
            threshold REAL,
            utm_epsg INTEGER,
            pixel_size_m REAL,
            valid_area_m2 REAL,
            vegetation_area_m2 REAL,
            coverage_pct REAL,
            zone_count INTEGER,
            created_at TEXT
        )
        """
    )
    conn.commit()


def save_outputs(tif_name: str, zones: list, summary: dict) -> None:
    """Lưu polygon vào SQLite R-Tree, tóm tắt vào bảng riêng và ghi GeoJSON."""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))
    try:
        init_tables(conn)
        cur = conn.cursor()
        features = []
        for i, z in enumerate(zones, start=1):
            min_lon, min_lat, max_lon, max_lat = z["bounds"]
            geom_json = json.dumps(z["geometry"], ensure_ascii=False)
            cur.execute(
                """
                INSERT INTO vegetation_zones
                (id, tif_name, class_name, area_m2, min_lon, min_lat, max_lon, max_lat, geometry)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (i, tif_name, CLASS_NAME, z["area_m2"], min_lon, min_lat, max_lon, max_lat, geom_json),
            )
            cur.execute(
                "INSERT INTO vegetation_idx (id, min_lon, max_lon, min_lat, max_lat) VALUES (?, ?, ?, ?, ?)",
                (i, min_lon, max_lon, min_lat, max_lat),
            )
            features.append(
                {
                    "type": "Feature",
                    "properties": {"id": i, "class": CLASS_NAME, "area_m2": round(z["area_m2"], 2)},
                    "geometry": z["geometry"],
                }
            )

        cur.execute(
            """
            INSERT INTO vegetation_summary
            (tif_name, index_name, threshold, utm_epsg, pixel_size_m, valid_area_m2,
             vegetation_area_m2, coverage_pct, zone_count, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                tif_name,
                summary["index_name"],
                summary["threshold"],
                summary["utm_epsg"],
                summary["pixel_size_m"],
                summary["valid_area_m2"],
                summary["vegetation_area_m2"],
                summary["coverage_pct"],
                len(zones),
                datetime.now().isoformat(timespec="seconds"),
            ),
        )
        conn.commit()
    finally:
        conn.close()

    with open(VEG_GEOJSON_PATH, "w", encoding="utf-8") as f:
        json.dump({"type": "FeatureCollection", "features": features}, f, ensure_ascii=False)


def run_vegetation(
    tif_path: Optional[str] = None,
    index_name: str = "exg",
    threshold: Optional[float] = None,
    max_size: int = DEFAULT_MAX_SIZE,
    min_area_m2: float = DEFAULT_MIN_AREA_M2,
    morphology: bool = True,
) -> Optional[dict]:
    ensure_directories()
    target = Path(tif_path) if tif_path else find_latest_cog_tif()
    if not target or not target.exists():
        print("Không tìm thấy file .tif nào. Hãy chạy ingest.py trước.")
        return None
    if index_name not in INDICES:
        raise SystemExit(f"Chỉ số không hỗ trợ: {index_name}. Chọn một trong {list(INDICES)}")

    func = INDICES[index_name][0]
    print(f"[VEG] Ảnh đầu vào : {target.name}")
    print(f"[VEG] Chỉ số      : {index_name.upper()}")

    with rasterio.open(target) as src:
        if src.count < 3:
            raise SystemExit("Ảnh cần ít nhất 3 băng (R, G, B).")
        src_crs = src.crs if (src.crs and src.crs.to_epsg()) else CRS.from_string(DEFAULT_CRS)

        factor = min(1.0, max_size / max(src.width, src.height))
        out_w = max(1, int(round(src.width * factor)))
        out_h = max(1, int(round(src.height * factor)))
        data = src.read(
            [1, 2, 3], out_shape=(3, out_h, out_w), resampling=Resampling.average
        ).astype(np.float32)
        valid = src.read_masks(1, out_shape=(out_h, out_w)) > 0
        transform = src.transform @ Affine.scale(src.width / out_w, src.height / out_h)
        bounds = src.bounds

    print(f"[VEG] Lưới xử lý   : {out_w}x{out_h} px (ảnh gốc giảm {1 / factor:.1f} lần)")

    to_wgs = Transformer.from_crs(src_crs, WGS84_CRS, always_xy=True)
    cx, cy = (bounds.left + bounds.right) / 2, (bounds.bottom + bounds.top) / 2
    center_lon, center_lat = to_wgs.transform(cx, cy)
    utm_epsg = utm_epsg_for(center_lon, center_lat)
    to_utm = Transformer.from_crs(src_crs, f"EPSG:{utm_epsg}", always_xy=True)

    # Diện tích 1 pixel ở tâm ảnh (m²) trong hệ UTM
    px_w, px_h = abs(transform.a), abs(transform.e)
    cell = Polygon([(cx, cy), (cx + px_w, cy), (cx + px_w, cy + px_h), (cx, cy + px_h)])
    pixel_area_m2 = project_geom(cell, to_utm).area
    pixel_size_m = math.sqrt(pixel_area_m2)
    valid_px = int(valid.sum())
    if valid_px == 0:
        print("Ảnh không có pixel hợp lệ.")
        return None
    valid_area_m2 = valid_px * pixel_area_m2

    r, g, b = data
    with np.errstate(divide="ignore", invalid="ignore"):
        values = func(r, g, b)
    values = np.nan_to_num(values, nan=VALUE_RANGE[0], posinf=VALUE_RANGE[1], neginf=VALUE_RANGE[0])
    values = np.clip(values, *VALUE_RANGE)

    if threshold is None:
        threshold = otsu_threshold(values[valid])
        print(f"[VEG] Ngưỡng Otsu  : {threshold:.3f}")
    else:
        print(f"[VEG] Ngưỡng chỉ định: {threshold:.3f}")

    mask = (values > threshold) & valid
    if morphology and mask.any():
        try:
            from scipy import ndimage

            structure = np.ones((3, 3), dtype=bool)
            mask = ndimage.binary_opening(mask, structure=structure)
            mask = ndimage.binary_closing(mask, structure=structure) & valid
        except ImportError:
            print("[VEG] Không có scipy, bỏ qua bước làm sạch nhiễu.")

    simplify_tol = max(px_w, px_h) * 0.5
    zones = []
    for geom_dict, _ in shapes(mask.astype(np.uint8), mask=mask, transform=transform, connectivity=8):
        geom = shape(geom_dict).simplify(simplify_tol, preserve_topology=True)
        if geom.is_empty:
            continue
        area_m2 = project_geom(geom, to_utm).area
        if area_m2 < min_area_m2:
            continue
        geom_wgs = project_geom(geom, to_wgs)
        zones.append(
            {
                "geometry": mapping(geom_wgs),
                "area_m2": float(area_m2),
                "bounds": tuple(float(v) for v in geom_wgs.bounds),
            }
        )

    veg_area_m2 = float(sum(z["area_m2"] for z in zones))
    coverage = 100.0 * veg_area_m2 / valid_area_m2
    summary = {
        "index_name": index_name,
        "threshold": float(threshold),
        "utm_epsg": utm_epsg,
        "pixel_size_m": float(pixel_size_m),
        "valid_area_m2": float(valid_area_m2),
        "vegetation_area_m2": veg_area_m2,
        "coverage_pct": float(coverage),
    }
    save_outputs(target.name, zones, summary)

    print(f"[VEG OK] {len(zones)} vùng thực vật -> {DB_PATH.name} và {VEG_GEOJSON_PATH.name}")
    print(f"[VEG] Hệ tọa độ tính diện tích: EPSG:{utm_epsg} (pixel ~{pixel_size_m * 100:.1f} cm)")
    print(f"[VEG] Diện tích ảnh hợp lệ : {valid_area_m2 / 10000:.3f} ha")
    print(f"[VEG] Diện tích thực vật   : {veg_area_m2 / 10000:.3f} ha")
    print(f"[VEG] Độ phủ               : {coverage:.1f}%")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Tách vùng thực vật từ ảnh COG RGB.")
    parser.add_argument("--tif", help="Đường dẫn file COG (mặc định chọn ảnh mới nhất).")
    parser.add_argument("--index", default="exg", choices=list(INDICES), help="Chỉ số dùng để tạo mask.")
    parser.add_argument("--threshold", type=float, help="Ngưỡng cố định (mặc định tự tính bằng Otsu).")
    parser.add_argument("--max-size", type=int, default=DEFAULT_MAX_SIZE, help="Cạnh dài tối đa của lưới xử lý (px).")
    parser.add_argument("--min-area", type=float, default=DEFAULT_MIN_AREA_M2, help="Bỏ polygon nhỏ hơn (m²).")
    parser.add_argument("--no-morphology", action="store_true", help="Không làm sạch nhiễu.")
    args = parser.parse_args()

    run_vegetation(
        tif_path=args.tif,
        index_name=args.index,
        threshold=args.threshold,
        max_size=args.max_size,
        min_area_m2=args.min_area,
        morphology=not args.no_morphology,
    )
