@echo off
setlocal
cd /d "%~dp0"
python -B run_eval.py
if errorlevel 1 (
  echo Evaluation failed. Check the console output.
  pause
  exit /b 1
)
start "" "%~dp0reports\demo\index.html"
exit /b 0
