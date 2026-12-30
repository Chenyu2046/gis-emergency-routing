@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  where py >nul 2>nul
  if not errorlevel 1 (
    py -3.12 -m venv .venv
  ) else (
    where python >nul 2>nul
    if errorlevel 1 goto :needpython
    python -c "import sys,struct;sys.exit(sys.version_info[:2]!=(3,12) or struct.calcsize('P')!=8)"
    if errorlevel 1 goto :needpython
    python -m venv .venv
  )
  if not exist ".venv\Scripts\python.exe" goto :needpython
)
set "PY=.venv\Scripts\python.exe"
"%PY%" -c "import sys,struct;sys.exit(sys.version_info[:2]!=(3,12) or struct.calcsize('P')!=8)"
if errorlevel 1 goto :needpython
set "LOCK=requirements-runtime-lock.txt"
if not exist "data\processed\emergency_data.gpkg" set "LOCK=requirements-lock.txt"
"%PY%" scripts\check_runtime_dependencies.py --lock "%LOCK%" >nul 2>nul
if errorlevel 1 (
  if exist "wheels\*.whl" (
    if exist "wheels\WHEEL_SHA256SUMS.txt" (
      "%PY%" scripts\verify_wheel_bundle.py wheels
      if errorlevel 1 goto :setupfail
    )
    echo Installing from local wheels, without the Internet.
    "%PY%" -m pip install --no-index --find-links=wheels --only-binary=:all: -r "%LOCK%"
  ) else (
    echo First setup requires Internet access for pinned Python packages.
    "%PY%" -m pip install --only-binary=:all: -r "%LOCK%"
  )
  if errorlevel 1 goto :setupfail
)
"%PY%" scripts\check_runtime_dependencies.py --lock "%LOCK%"
if errorlevel 1 goto :setupfail
if not exist "data\processed\emergency_data.gpkg" (
  "%PY%" -m pipeline.build_data
  if errorlevel 1 goto :setupfail
)
"%PY%" scripts\doctor.py
if errorlevel 1 goto :setupfail
echo Open http://127.0.0.1:8000 when the server has started.
"%PY%" -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
if errorlevel 1 goto :setupfail
exit /b 0
:needpython
echo Install 64-bit Python 3.12 first. If .venv exists, rename it before rebuilding.
pause
exit /b 1
:setupfail
echo Startup failed. Read the error above and consult README.md.
pause
exit /b 1
