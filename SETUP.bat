@echo off
rem Puts a private Python and 3 small packages inside this folder. Nothing else on the PC is changed.
rem   /auto   called by the start files: no questions, no pause at the end
rem   /quiet  for automatic tests: as /auto, and without the Desktop icon
setlocal EnableExtensions
chcp 65001 >nul
cd /d "%~dp0"
title FinAgent - setup
echo ==================================================================
echo   FinAgent setup.  One time, about 2 minutes, about 60 MB.
echo   Safe to run again at any time: it repairs, and keeps your files.
echo ==================================================================
if not exist app\web.py goto :notextracted
for %%D in (input output logs) do if not exist %%D mkdir %%D
if not exist config.ini copy /y config.example.ini config.ini >nul
set "LOG=%~dp0logs\setup.log"
echo ---------------- %date% %time% >> "%LOG%"

echo.
echo   [1/3] Python, kept inside this folder ...
set "VPY=%~dp0runtime\python\python.exe"
if not exist "%VPY%" goto :getpython
"%VPY%" -c "import sys" >nul 2>&1
if not errorlevel 1 goto :packages
rmdir /s /q runtime\python

:getpython
if not exist runtime mkdir runtime
if exist runtime\unpacked rmdir /s /q runtime\unpacked
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; [Net.ServicePointManager]::SecurityProtocol='Tls12'; $ProgressPreference='SilentlyContinue'; Invoke-WebRequest 'https://api.nuget.org/v3-flatcontainer/python/3.12.10/python.3.12.10.nupkg' -OutFile 'runtime\python.zip' -UseBasicParsing; if ((Get-FileHash 'runtime\python.zip' -Algorithm SHA256).Hash -ne '0EB85C2DFCCCCF1B17352DE4C397F69194035B7D37149EACC16F1147D93DE3B8') { throw 'checksum does not match' }; Expand-Archive 'runtime\python.zip' 'runtime\unpacked' -Force; Move-Item 'runtime\unpacked\tools' 'runtime\python'; Remove-Item 'runtime\python.zip','runtime\unpacked' -Recurse -Force" >> "%LOG%" 2>&1
if exist "%VPY%" goto :packages

echo         The download did not work. Looking for a Python already on this PC ...
set "PY="
for /f "delims=" %%i in ('py -3 -c "import sys;print(sys.executable)" 2^>nul') do set "PY=%%i"
if not defined PY for /f "delims=" %%i in ('python -c "import sys;print(sys.executable)" 2^>nul') do set "PY=%%i"
if not defined PY goto :nopython
"%PY%" -c "import sys; sys.exit(0 if sys.version_info>=(3,9) else 1)" >nul 2>&1
if errorlevel 1 goto :nopython
"%PY%" -m venv .venv >> "%LOG%" 2>&1
set "VPY=%~dp0.venv\Scripts\python.exe"
if not exist "%VPY%" goto :nopython

:packages
echo         OK
echo   [2/3] Three small packages ...
"%VPY%" -m pip --version >nul 2>&1
if errorlevel 1 "%VPY%" -m ensurepip >> "%LOG%" 2>&1
"%VPY%" -m pip install -r app\requirements.txt --quiet --no-warn-script-location --disable-pip-version-check >> "%LOG%" 2>&1
if errorlevel 1 "%VPY%" -m pip install -r app\requirements.txt --no-cache-dir --no-warn-script-location --disable-pip-version-check >> "%LOG%" 2>&1
"%VPY%" -c "import pymupdf, openpyxl, requests" >nul 2>&1
if errorlevel 1 goto :nopackages
echo         OK

echo   [3/3] Checking that everything works ...
"%VPY%" app\doctor.py check
set "RESULT=%errorlevel%"
if /i "%~1"=="/quiet" exit /b %RESULT%
powershell -NoProfile -ExecutionPolicy Bypass -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop')+'\FinAgent.lnk');$s.TargetPath=(Get-Location).Path+'\START.bat';$s.WorkingDirectory=(Get-Location).Path;$s.IconLocation=$env:SystemRoot+'\System32\imageres.dll,109';$s.Save()" >nul 2>&1
echo.
echo ==================================================================
echo   Setup is finished. Use the FinAgent icon on your Desktop,
echo   or double-click START.bat in this folder.
echo ==================================================================
if /i "%~1"=="/auto" exit /b 0
pause
exit /b 0

:notextracted
echo   [!] Please extract the zip first: right-click it, choose "Extract All", then run SETUP.bat from that folder.
if /i not "%~1"=="/quiet" pause
exit /b 1

:nopython
echo   [!] Python could not be downloaded. Check the internet and run SETUP.bat again.
echo       Office or college Wi-Fi often blocks it: a mobile hotspot for 2 minutes usually works.
echo       Details: logs\setup.log
if /i not "%~1"=="/quiet" pause
exit /b 1

:nopackages
echo   [!] The packages did not install. Office or college Wi-Fi often blocks it:
echo       a mobile hotspot for 2 minutes usually works. Then run SETUP.bat again.
echo       Details: logs\setup.log
if /i not "%~1"=="/quiet" pause
exit /b 1
