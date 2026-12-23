@echo off
setlocal
cd /d "%~dp0" || exit /b 1
if not exist "%~dp0Kyara-Studio-3.exe" (
  echo Abra o instalar.bat que esta ao lado de Kyara-Studio-3.exe.
  pause
  exit /b 1
)
echo Acompanhe a instalacao em Leitor da live na central.
start "" "%~dp0Kyara-Studio-3.exe"
