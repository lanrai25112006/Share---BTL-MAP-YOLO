import os
import glob
import rasterio
from rasterio.crs import CRS
from rasterio.enums import Resampling
from rasterio.shutil import copy as rio_copy

RAW_DIR = os.path.join("data", "raw")
PROCESSED_DIR = os.path.join("data", "processed")
os.makedirs(PROCESSED_DIR, exist_ok=True)

def process_to_cog(raw_path):
    filename = os.path.basename(raw_path)
    temp_path = os.path.join(PROCESSED_DIR, f"temp_{filename}")
    cog_path = os.path.join(PROCESSED_DIR, f"cog_{filename}")

    with rasterio.open(raw_path) as src:
        profile = src.profile.copy()
        # Chuẩn hóa hệ tọa độ EPSG:3857 nếu file gốc bị thiếu mã EPSG
        if src.crs is None or src.crs.to_epsg() is None:
            profile["crs"] = CRS.from_epsg(3857)

        profile.update(
            driver="GTiff",
            tiled=True,
            blockxsize=512,
            blockysize=512,
            compress="DEFLATE",
            predictor=2
        )

        with rasterio.open(temp_path, "w", **profile) as dst:
            for i in range(1, src.count + 1):
                dst.write(src.read(i), i)

            # Xây dựng Overviews (tỷ lệ thu nhỏ 2x, 4x, 8x, 16x) giúp TiTiler tải cực nhanh
            overviews = [2, 4, 8, 16]
            dst.build_overviews(overviews, Resampling.average)
            dst.update_tags(ns="rio_overview", resampling="average")

    # Đóng gói thành chuẩn COG thực thụ (đưa metadata và overviews lên đầu file)
    rio_copy(temp_path, cog_path, copy_src_overviews=True, driver="GTiff", tiled=True, compress="DEFLATE")
    os.remove(temp_path)
    print(f"[INGEST OK] Đã xuất chuẩn COG: {cog_path}")

if __name__ == "__main__":
    raw_files = glob.glob(os.path.join(RAW_DIR, "*.tif"))
    if not raw_files:
        print("Không có file .tif nào trong data/raw/")
    for f in raw_files:
        process_to_cog(f)