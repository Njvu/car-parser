@echo off
cd /d "%~dp0"

set PYTHON=python
where py >nul 2>nul && set PYTHON=py -3
%PYTHON% -c "import sys; sys.exit(sys.version_info < (3, 11))" 2>nul
if errorlevel 1 (
    echo Python 3.11 or newer is needed: https://www.python.org/downloads/
    echo With the Python install manager type: py install default
    echo If the installer has the box "Add python.exe to PATH", tick it.
    echo Then run install.bat again.
    pause
    exit /b 1
)

%PYTHON% -m venv .venv || goto failed
.venv\Scripts\python -m pip install -r requirements.txt || goto failed
.venv\Scripts\python -m playwright install chromium || goto failed
if not exist .env copy .env.example .env >nul

echo.
echo Done. Start the parser with run.bat
pause
exit /b 0

:failed
echo.
echo Something went wrong, the reason is above.
pause
exit /b 1
