@echo off
setlocal
cd /d "%~dp0"
powershell.exe -NoProfile -Command "try { if ((Invoke-RestMethod -Uri 'http://127.0.0.1:8765/health' -TimeoutSec 2).app -eq 'handwriting-ocr') { exit 0 } } catch {} exit 1"
if not errorlevel 1 (
    start "" http://127.0.0.1:8765/
    exit /b 0
)
if not exist .venv\Scripts\python.exe (
    python -m venv .venv || goto error
)
.venv\Scripts\python.exe -c "import rapidocr, onnxruntime, PIL" 2>nul
if errorlevel 1 (
    .venv\Scripts\python.exe -m pip install --only-binary=:all: -r requirements.txt || goto error
)
.venv\Scripts\python.exe math_assets.py || goto error
.venv\Scripts\python.exe build_tablet.py || goto error
.venv\Scripts\python.exe app.py --open || goto error
exit /b 0
:error
pause
exit /b 1
