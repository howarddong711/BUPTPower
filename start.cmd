@echo off
setlocal
cd /d "%~dp0"
set UV_CACHE_DIR=%CD%\.cache\uv
set npm_config_cache=%CD%\.cache\npm
set PYTHONUTF8=1
where uv >nul 2>&1
if errorlevel 1 (
 echo Install uv first: https://docs.astral.sh/uv/
 pause
 exit /b 1
)
uv sync --frozen --python 3.13 --system-certs
if errorlevel 1 goto failed
if not exist web\dist\index.html (
 call npm --prefix web ci --no-audit --no-fund
 if errorlevel 1 goto failed
 set "PATH=%CD%\.venv\Scripts;%PATH%"
 call npm --prefix web run build
 if errorlevel 1 goto failed
)
.venv\Scripts\python.exe tools\start.py
if errorlevel 1 goto failed
exit /b 0
:failed
echo BUPTPower could not start. See details above.
pause
exit /b 1
