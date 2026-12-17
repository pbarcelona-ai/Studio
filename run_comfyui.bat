@echo off
rem Start local ComfyUI server on 127.0.0.1:8188 for Pistachio's Studio (RTX 5090 CUDA)
setlocal
set "ROOT=%~dp0"
set "PY=%ROOT%.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=%ROOT%.local_ai\ComfyUI\.venv\Scripts\python.exe"
if not exist "%PY%" (
  echo Python environment not found for ComfyUI.
  pause
  exit /b 1
)
set "PYTHONPATH=%ROOT%.local_ai\ComfyUI\.venv\Lib\site-packages;%ROOT%.venv\Lib\site-packages"
rem where ComfyUI finds the models Studio downloads (Neon\models), written fresh each start
set "CFG="
for /f "usebackq delims=" %%P in (`call "%PY%" -X utf8 "%ROOT%scripts\local_runners\comfyui_lifecycle.py" --write-model-paths`) do set "CFG=%%P"
set "EXTRA="
if defined CFG set EXTRA=--extra-model-paths-config "%CFG%"
cd /d "%ROOT%.local_ai\ComfyUI"
start "Pistachio ComfyUI (RTX 5090)" "%PY%" -X utf8 main.py --listen 127.0.0.1 --port 8188 %EXTRA% %*
exit /b 0
