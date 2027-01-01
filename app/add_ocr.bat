@echo off
rem Optional: lets FinAgent read scanned reports (pages that are pictures). About 80 MB.
setlocal EnableExtensions
title FinAgent - add reading of scanned pages
echo   Installing Tesseract OCR, a free tool that reads text in pictures ...
echo   Windows may ask for permission. This can take a few minutes.
winget --version >nul 2>&1
if errorlevel 1 goto :manual
winget install -e --id UB-Mannheim.TesseractOCR --accept-package-agreements --accept-source-agreements
if exist "%ProgramFiles%\Tesseract-OCR\tessdata" goto :ok

:manual
echo   It was not installed. Opening the download page: install the 64-bit version with the default choices.
start "" "https://github.com/UB-Mannheim/tesseract/wiki"
pause
exit /b 1

:ok
echo   Done. Scanned pages will now be read.
pause
exit /b 0
