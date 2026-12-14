@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (
    python finish.py
) else (
    py -3 finish.py
)
pause
