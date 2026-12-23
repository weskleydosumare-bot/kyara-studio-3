@echo off
setlocal
set "PYTHONUTF8=1"
set "PYTHONNOUSERSITE=1"
set "BASE=%LOCALAPPDATA%\KyaraStudio3"
if not exist "%BASE%\motor\main.py" set "BASE=%LOCALAPPDATA%\SentinelX\workspace\Kyara-Studio-3"
set "TESTE=%~dp0codigo\checks\validar_windows.py"
if not exist "%TESTE%" set "TESTE=%~dp0checks\validar_windows.py"
if not exist "%BASE%\motor\venv\Scripts\python.exe" goto falta
cd /d "%BASE%\motor" || goto falta
venv\Scripts\python.exe "%TESTE%" monitor || goto falha
:fim
echo Verificacao concluida.
if /i not "%~1"=="--auto" pause
exit /b 0
:falta
echo Abra Kyara-Studio-3.exe e aguarde a instalacao.
:falha
echo Verifique Leitor da live e motor.log.
if /i not "%~1"=="--auto" pause
exit /b 1
