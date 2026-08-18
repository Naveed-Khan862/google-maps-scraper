@echo off
title Google Maps Scraper
cd /d "%~dp0"
echo ============================================
echo   Google Maps Business Scraper
echo   PDF + CSV output in "output" folder
echo ============================================
echo.
python google_maps_scraper.py
echo.
pause
