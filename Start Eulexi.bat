@echo off
cd /d "%~dp0"

rem First run only: build this app's own private Python and install its parts.
if not exist ".venv\setup_done.txt" (
    echo First run: setting things up. This takes a few minutes.
    echo.
    if not exist ".venv\Scripts\python.exe" (
        py -3.12 -m venv .venv
        if errorlevel 1 (
            echo.
            echo Could not find Python 3.12. Install it by pasting this into PowerShell:
            echo     winget install Python.Python.3.12
            echo Then close PowerShell and double-click this file again.
            pause
            exit /b 1
        )
    )
    ".venv\Scripts\python.exe" -m pip install --upgrade pip
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    if errorlevel 1 (
        echo.
        echo Something went wrong installing. Copy the red text above and send it to Claude.
        pause
        exit /b 1
    )
    rem These are for NVIDIA cards. If they fail, the app still runs on the CPU.
    ".venv\Scripts\python.exe" -m pip install nvidia-cublas-cu12 "nvidia-cudnn-cu12==9.*"
    echo done > ".venv\setup_done.txt"
    echo.
    echo Setup finished.
    echo.
)

".venv\Scripts\python.exe" eulexi.py
pause
