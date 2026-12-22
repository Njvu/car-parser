@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
    echo Run install.bat first.
    if "%~1"=="" pause
    exit /b 1
)
.venv\Scripts\python -m carbot.main %*
set CODE=%errorlevel%
rem Keep the window open to show the error, but only after a double click
if not %CODE%==0 if "%~1"=="" pause
exit /b %CODE%
