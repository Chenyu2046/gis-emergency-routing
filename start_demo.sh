#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
  command -v python3.12 >/dev/null || { echo 'Please install CPython 3.12 first.'; exit 1; }
  python3.12 -m venv .venv
fi
PY=.venv/bin/python
"$PY" -c 'import sys;sys.exit(sys.version_info[:2]!=(3,12))' || { echo 'Rename the incompatible .venv and use CPython 3.12.'; exit 1; }
if ! "$PY" -c "import fastapi,uvicorn,geopandas,rasterio,scipy,pyproj,shapely,networkx,pyogrio"; then
  if compgen -G 'wheels/*.whl' >/dev/null; then
    "$PY" -m pip install --no-index --find-links=wheels --only-binary=:all: -r requirements-lock.txt
  else
    echo "First setup uses the network to install Python dependencies."
    "$PY" -m pip install --only-binary=:all: -r requirements-lock.txt
  fi
fi
if [ ! -f data/processed/emergency_data.gpkg ]; then "$PY" -m pipeline.build_data; fi
if [ ! -f frontend/dist/index.html ]; then (cd frontend && npm ci && npm run build); fi
"$PY" scripts/doctor.py
echo 'Open http://127.0.0.1:8000 after startup.'
exec "$PY" -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
