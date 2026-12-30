@echo off
setlocal
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
  echo Install Python 3.11 or 3.12 first, then run this file.
  pause
  exit /b 1
)
if not exist .venv\Scripts\python.exe (
  python -m venv .venv
  if errorlevel 1 exit /b 1
)
.venv\Scripts\python.exe -c "import fastapi,uvicorn,geopandas,rasterio,scipy,pyproj,shapely,networkx" >nul 2>nul
if errorlevel 1 (
  echo First setup requires network to install Python dependencies.
  .venv\Scripts\python.exe -m pip install -r requirements-lock.txt
  if errorlevel 1 exit /b 1
)
if not exist data\processed\emergency_data.gpkg (
  .venv\Scripts\python.exe -m pipeline.build_data
  if errorlevel 1 exit /b 1
)
if not exist frontend\dist\index.html (
  echo Frontend is not built. Run npm ci and npm run build inside frontend first.
  pause
  exit /b 1
)
echo Open http://127.0.0.1:8000 after the server is ready.
.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
