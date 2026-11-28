from osgeo import gdal

input_path = "anh.tif"
output_path = "anh-epsgtest.tif"

print("Đang tiến hành chuẩn hóa tọa độ và chuyển đổi sang COG...")

# Cấu hình các tùy chọn chuyển đổi
warp_options = gdal.WarpOptions(
    format="COG",
    dstSRS="EPSG:3857",
    resampleAlg="bilinear",
    dstNodata=0,
    creationOptions=[
        "COMPRESS=DEFLATE",
        "NUM_THREADS=ALL_CPUS",
        "OVERVIEW_RESAMPLING=BILINEAR"
    ]
)

# Thực thi chuẩn hóa
gdal.Warp(output_path, input_path, options=warp_options)

print(f"Đã tạo file chuẩn hóa thành công: {output_path}")