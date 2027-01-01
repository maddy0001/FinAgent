@echo off
rem Shared by START.bat and the three version files: finds the private Python and opens the app.
setlocal EnableExtensions
chcp 65001 >nul
cd /d "%~dp0.."
if exist app\web.py goto :find
echo   [!] Files are missing. Right-click the zip, choose "Extract All", and start it from the extracted folder.
pause
exit /b 1

:find
set "VPY=%CD%\runtime\python\python.exe"
if not exist "%VPY%" set "VPY=%CD%\.venv\Scripts\python.exe"
if exist "%VPY%" goto :run
echo   First time on this PC. Running the setup once ...
call "%CD%\SETUP.bat" /auto
set "VPY=%CD%\runtime\python\python.exe"
if not exist "%VPY%" set "VPY=%CD%\.venv\Scripts\python.exe"
if not exist "%VPY%" exit /b 1

:run
"%VPY%" app\web.py %*
if not errorlevel 1 exit /b 0
echo.
echo   [!] FinAgent stopped because of a problem. Double-click FIX_PROBLEMS.bat.
pause
exit /b 1
