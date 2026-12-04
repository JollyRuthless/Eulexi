@echo off
cd /d "%~dp0"

rem Builds dist\Eulexi\Eulexi.exe. Uses the private Python that Start Eulexi.bat sets up.
if not exist ".venv\setup_done.txt" (
    echo Run Start Eulexi.bat once first, so everything is installed. Then run this again.
    pause
    exit /b 1
)

echo Installing the build tool...
".venv\Scripts\python.exe" -m pip install --upgrade pyinstaller
if errorlevel 1 goto failed

echo Building. This takes several minutes.
".venv\Scripts\python.exe" build_eulexi.py
if errorlevel 1 goto failed

pause
exit /b 0

:failed
echo.
echo The build stopped. Copy the text above and send it to Claude.
pause
exit /b 1
