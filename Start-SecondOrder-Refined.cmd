@echo off
setlocal
cd /d "%~dp0"
call "%~dp0Start-ControlStressLab.cmd" --active-config "%~dp0configs\active-second-order-improved.json"
