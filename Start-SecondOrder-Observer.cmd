@echo off
setlocal
cd /d "%~dp0"
set "CSL_RUNTIME=%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python"
if exist "%CSL_RUNTIME%\pythonw.exe" (
  start "" "%CSL_RUNTIME%\pythonw.exe" "%~dp0run_gui.py" --active-config "%~dp0configs\active-second-order-observer.json" %*
  exit /b
)
where pyw >nul 2>nul
if not errorlevel 1 (
  start "" pyw -3 "%~dp0run_gui.py" --active-config "%~dp0configs\active-second-order-observer.json" %*
  exit /b
)
where pythonw >nul 2>nul
if not errorlevel 1 (
  start "" pythonw "%~dp0run_gui.py" --active-config "%~dp0configs\active-second-order-observer.json" %*
  exit /b
)
echo Python 3.10+ with GUI dependencies is required. See docs/COMPENSATION_RESULTS.md.
pause
