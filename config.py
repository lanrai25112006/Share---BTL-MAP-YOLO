"""Cấu hình trung tâm và các hàm tiện ích dùng chung cho toàn bộ dự án WebGIS + YOLO."""

from __future__ import annotations

import glob
import os
from pathlib import Path
from typing import Optional

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
RAW_DIR = DATA_DIR / "raw"
PROCESSED_DIR = DATA_DIR / "processed"
MODELS_DIR = BASE_DIR / "models"
FRONTEND_DIR = BASE_DIR / "frontend"

DB_PATH = DATA_DIR / "detections.db"
GEOJSON_PATH = BASE_DIR / "detections.geojson"

DEFAULT_CRS = "EPSG:3857"
WGS84_CRS = "EPSG:4326"


def configure_proj_env() -> None:
    """Tự động trỏ PROJ_LIB/PROJ_DATA về proj_data của rasterio (chạy mọi OS và mọi tên venv)."""
    try:
        import rasterio

        proj_dir = Path(rasterio.__file__).resolve().parent / "proj_data"
        if proj_dir.is_dir():
            os.environ["PROJ_LIB"] = str(proj_dir)
            os.environ["PROJ_DATA"] = str(proj_dir)
    except Exception:
        pass


def ensure_directories() -> None:
    """Đảm bảo các thư mục dữ liệu chuẩn tồn tại."""
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    MODELS_DIR.mkdir(parents=True, exist_ok=True)


def find_latest_cog_tif() -> Optional[Path]:
    """Ưu tiên tìm file COG mới nhất trong data/processed/, fallback sang *.tif ở thư mục gốc."""
    processed_tifs = sorted(
        PROCESSED_DIR.glob("cog_*.tif"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    if processed_tifs:
        return processed_tifs[0]

    root_tifs = sorted(
        (Path(p) for p in glob.glob(str(BASE_DIR / "*.tif"))),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    return root_tifs[0] if root_tifs else None


def resolve_model_path(explicit_path: Optional[str] = None) -> str:
    """Chọn file trọng số YOLO tốt nhất hiện có (ưu tiên mô hình VisDrone cho ảnh trên cao)."""
    if explicit_path:
        candidate = Path(explicit_path)
        if candidate.exists():
            return str(candidate)
        in_models = MODELS_DIR / explicit_path
        if in_models.exists():
            return str(in_models)

    candidates = [
        MODELS_DIR / "best.pt",
        BASE_DIR / "best.pt",
        MODELS_DIR / "yolo11x-visdrone.pt",
        BASE_DIR / "yolo11x-visdrone.pt",
        MODELS_DIR / "yolo11m.pt",
        BASE_DIR / "model" / "yolo11m.pt",
    ]
    for path in candidates:
        if path.exists():
            return str(path)

    return "yolo11m.pt"
