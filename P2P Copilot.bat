@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Falta instalar. Sigue "Run it" en README.md / Setup is missing: follow "Run it" in README.md
  pause
  exit /b 1
)
".venv\Scripts\python.exe" scripts\launch.py
