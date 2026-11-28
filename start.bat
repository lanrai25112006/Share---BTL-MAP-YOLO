@echo off
cd /d "%~dp0"

set "PROJ_LIB=%~dp0venv\Lib\site-packages\rasterio\proj_data"
set "PROJ_DATA=%~dp0venv\Lib\site-packages\rasterio\proj_data"

echo [1/2] Dang kiem tra va chuan hoa du lieu COG...
"venv\Scripts\python.exe" ingest.py

echo [2/2] Dang khoi dong WebGIS Server...
start "" cmd /c "timeout /t 3 >nul && start http://127.0.0.1:8000"
"venv\Scripts\python.exe" -m uvicorn server:app --host 127.0.0.1 --port 8000
pause
