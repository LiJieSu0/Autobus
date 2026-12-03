@echo off
rem limbus-auto GUI launcher (double-click). First time: run "uv sync" in this folder.
cd /d "%~dp0"
if exist ".venv\Scripts\pythonw.exe" (
  start "" ".venv\Scripts\pythonw.exe" -m limbus_auto.gui
) else (
  uv run python -m limbus_auto.gui
  pause
)
