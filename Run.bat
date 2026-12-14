@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (
    python app.py --serve --open
) else (
    py -3 app.py --serve --open
)
pause
