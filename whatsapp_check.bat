@echo off
title WhatsApp Checker
cd /d "%~dp0"
echo ============================================
echo   WhatsApp Availability Checker
echo   Pehli baar QR scan hoga (ek hi baar)
echo ============================================
echo.
python whatsapp_checker.py
echo.
pause
