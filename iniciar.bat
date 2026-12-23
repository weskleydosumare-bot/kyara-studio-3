@echo off
setlocal
cd /d "%~dp0" || exit /b 1
if not exist "%~dp0Kyara-Studio-3.exe" goto falta
tasklist /FI "IMAGENAME eq obs64.exe" /NH 2>nul | find /I "obs64.exe" >nul
if errorlevel 1 if exist "%ProgramFiles%\obs-studio\bin\64bit\obs64.exe" start "" /D "%ProgramFiles%\obs-studio\bin\64bit" "%ProgramFiles%\obs-studio\bin\64bit\obs64.exe"
start "" "%~dp0Kyara-Studio-3.exe"
exit /b 0
:falta
echo Abra o iniciar.bat que esta ao lado de Kyara-Studio-3.exe.
pause
exit /b 1
