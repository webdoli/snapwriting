@echo off
rem Double-click once: Google sign-in, pick the blog, and register the daily check. (The work is done in drive_check.py.)
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Run run_local.bat once first. It installs what this needs.
    pause
    exit /b 1
)
".venv\Scripts\python.exe" drive_check.py --setup
pause
