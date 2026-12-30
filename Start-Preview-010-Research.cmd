@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist "configs\research-preview-010.json" (
  echo 严格5%%目标尚未完成冻结验收，目前没有可推荐的研究预设。
  echo 阶段报告：outputs\preview-tenth-second-2026-11-03\checkpoint-2026-11-03\report.html
  pause
  exit /b 1
)
set "CSL_PREVIEW_PY=%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
if not exist "%CSL_PREVIEW_PY%" (
  echo 未找到本机研究Python运行时。请使用Python 3.10及以上运行 scripts\run_preview_010.py。
  pause
  exit /b 1
)
set "PYTHONUTF8=1"
set "OPENBLAS_NUM_THREADS=1"
set "OMP_NUM_THREADS=1"
set "PYTHONPATH=%CD%\src;%CD%\outputs\science-deps;%CD%\outputs\chart-deps;%CD%\outputs\qp-deps"
"%CSL_PREVIEW_PY%" scripts\run_preview_010.py --profile configs\research-preview-010.json
pause
