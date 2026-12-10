@echo off
rem Double-click to run. (Korean text in a batch file can break it, so the work is done in run_local.py.)
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
    echo Python not found. Install it from https://www.python.org and run this again.
    pause
    exit /b 1
)
python run_local.py %*
pause
