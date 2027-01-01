@echo off
rem Checks everything and repairs what it can. Writes logs\doctor_report.txt.
setlocal EnableExtensions
chcp 65001 >nul
cd /d "%~dp0"
title FinAgent - fix problems
color 0F
set "VPY=%~dp0runtime\python\python.exe"
if not exist "%VPY%" set "VPY=%~dp0.venv\Scripts\python.exe"
if not exist "%VPY%" goto :repair
"%VPY%" -c "import sys" >nul 2>&1
if errorlevel 1 goto :repair
"%VPY%" app\doctor.py check
echo.
echo   Still stuck? Send the file logs\doctor_report.txt to the person who helps you.
echo   It holds no figures from your reports and no keys.
pause
exit /b 0

:repair
echo   The private Python is missing or broken. Running the setup to repair it ...
call "%~dp0SETUP.bat"
exit /b
