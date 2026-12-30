@echo off
setlocal
cd /d "%~dp0"
if exist "%~dp0outputs\log-replay-01\lab.html" (
  start "" "%~dp0outputs\log-replay-01\lab.html"
) else (
  start "" "%~dp0examples\log-replay.html"
)
exit /b
