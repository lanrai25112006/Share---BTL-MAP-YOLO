import os
import glob

base_dir = os.path.dirname(os.path.abspath(__file__))
venv_proj = os.path.join(base_dir, "venv", "Lib", "site-packages", "rasterio", "proj_data")
os.environ["PROJ_LIB"] = venv_proj
os.environ["PROJ_DATA"] = venv_proj

import rasterio
from rasterio.crs import CRS
from rasterio.warp import transform_bounds
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from titiler.core.factory import TilerFactory
from titiler.core.errors import DEFAULT_STATUS_CODES, add_exception_handlers

app = FastAPI(title="WebODM + YOLO Auto Server")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/api/current-tif")
def current_tif():
    tif_files = glob.glob(os.path.join(base_dir, "*.tif"))
    if not tif_files:
        return {"error": "Không tìm thấy file .tif nào trong thư mục!"}

    latest_tif = max(tif_files, key=os.path.getmtime)

    # Ép chuẩn EPSG:3857 nếu file đang dính nhãn Unknown engineering datum
    try:
        with rasterio.open(latest_tif, "r+") as dst:
            if dst.crs is None or dst.crs.to_epsg() is None:
                dst.crs = CRS.from_epsg(3857)
    except Exception as e:
        print("Cảnh báo ghi CRS:", e)

    # Đọc khung tọa độ và đổi thẳng sang GPS (EPSG:4326)
    with rasterio.open(latest_tif) as src:
        src_crs = src.crs if (src.crs and src.crs.to_epsg()) else CRS.from_epsg(3857)
        min_lon, min_lat, max_lon, max_lat = transform_bounds(src_crs, "EPSG:4326", *src.bounds)

    return {
        "full_path": latest_tif.replace("\\", "/"),
        "bounds": [min_lon, min_lat, max_lon, max_lat]
    }

cog = TilerFactory()
app.include_router(cog.router, prefix="/cog", tags=["Cloud Optimized GeoTIFF"])
add_exception_handlers(app, DEFAULT_STATUS_CODES)

app.mount("/", StaticFiles(directory=base_dir, html=True), name="static")