@echo off
title Google Maps Scraper - Setup
cd /d "%~dp0"
echo ============================================
echo   One-time setup (sirf pehli baar chalao)
echo ============================================
echo.
python --version >nul 2>&1
if errorlevel 1 (
    echo [X] Python nahi mila!
    echo     Python 3.10+ install karo: https://www.python.org/downloads/
    echo     Install karte waqt "Add Python to PATH" checkbox tick karna.
    echo.
    pause
    exit /b 1
)
echo [i] Python mil gaya. Dependencies install ho rahi hain...
echo.
python -m pip install -r requirements.txt
if errorlevel 1 (
    echo.
    echo [X] Install mein error aaya. Internet check karo aur dobara try karo.
    pause
    exit /b 1
)
echo.
echo [OK] Setup complete! Ab run.bat chalao.
echo.
pause
