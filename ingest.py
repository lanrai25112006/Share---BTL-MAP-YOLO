"""Chuẩn hóa ảnh GeoTIFF từ data/raw/ sang Cloud Optimized GeoTIFF (COG) trong data/processed/."""

from __future__ import annotations

import argparse
from pathlib import Path

from config import DEFAULT_CRS, PROCESSED_DIR, RAW_DIR, configure_proj_env, ensure_directories

configure_proj_env()

import rasterio
from rasterio.crs import CRS
from rasterio.enums import Resampling
from rasterio.shutil import copy as rio_copy


def process_to_cog(raw_path: Path, force: bool = False) -> Path:
    """Chuyển đổi một file GeoTIFF sang chuẩn COG có overviews [2, 4, 8, 16]."""
    cog_path = PROCESSED_DIR / f"cog_{raw_path.name}"
    if not force and cog_path.exists() and cog_path.stat().st_mtime >= raw_path.stat().st_mtime:
        print(f"[SKIP] Đã có bản COG mới nhất: {cog_path.name}")
        return cog_path

    temp_path = PROCESSED_DIR / f"temp_{raw_path.name}"
    try:
        with rasterio.open(raw_path) as src:
            profile = src.profile.copy()
            if src.crs is None or src.crs.to_epsg() is None:
                profile["crs"] = CRS.from_string(DEFAULT_CRS)

            profile.update(
                driver="GTiff",
                tiled=True,
                blockxsize=512,
                blockysize=512,
                compress="DEFLATE",
                predictor=2,
            )

            with rasterio.open(temp_path, "w", **profile) as dst:
                for i in range(1, src.count + 1):
                    dst.write(src.read(i), i)

                dst.build_overviews([2, 4, 8, 16], Resampling.average)
                dst.update_tags(ns="rio_overview", resampling="average")

        rio_copy(
            temp_path,
            cog_path,
            copy_src_overviews=True,
            driver="GTiff",
            tiled=True,
            compress="DEFLATE",
        )
        print(f"[INGEST OK] Đã xuất chuẩn COG: {cog_path.name}")
        return cog_path
    finally:
        if temp_path.exists():
            temp_path.unlink()


def run_ingest(force: bool = False) -> None:
    """Quét và chuẩn hóa toàn bộ file .tif trong data/raw/."""
    ensure_directories()
    raw_files = sorted(RAW_DIR.glob("*.tif"))
    if not raw_files:
        print(f"Không có file .tif nào trong {RAW_DIR}")
        return

    for raw_file in raw_files:
        process_to_cog(raw_file, force=force)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Chuẩn hóa GeoTIFF sang COG.")
    parser.add_argument("--force", action="store_true", help="Tạo lại COG kể cả khi đã tồn tại.")
    args = parser.parse_args()
    run_ingest(force=args.force)
