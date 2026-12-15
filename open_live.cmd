@echo off
setlocal
cd /d "%~dp0"
python -B run_live.py report --judge real\raw\judge.answer.json
if errorlevel 1 (
  echo Report failed. Check the console output.
  pause
  exit /b 1
)
start "" "%~dp0reports\live\index.html"
exit /b 0
