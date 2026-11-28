"""Wrapper tương thích ngược: gọi pipeline chuẩn từ detect.py để xuất GeoJSON và SQLite DB."""

from detect import run_detection

if __name__ == "__main__":
    run_detection()
