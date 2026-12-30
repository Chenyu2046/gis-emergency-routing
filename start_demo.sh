#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then python3 -m venv .venv; fi
PY=.venv/bin/python
if ! "$PY" -c "import fastapi,uvicorn,geopandas,rasterio,scipy,shapely,pyproj,networkx"; then
  echo "First setup uses the network to install Python dependencies."
  "$PY" -m pip install -r requirements-lock.txt
fi
if [ ! -f data/processed/emergency_data.gpkg ]; then "$PY" -m pipeline.build_data; fi
if [ ! -f frontend/dist/index.html ]; then (cd frontend && npm ci && npm run build); fi
echo 'Open http://127.0.0.1:8000 after startup.'
exec "$PY" -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
