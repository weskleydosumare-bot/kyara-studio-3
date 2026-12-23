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
venv\Scripts\python.exe "%TESTE%" voz
if not errorlevel 1 goto fim
tasklist /FI "IMAGENAME eq Kyara-Studio-3.exe" /NH 2>nul | find /I "Kyara-Studio-3.exe" >nul
if not errorlevel 1 (
 echo Encerre a central antes de reparar os pacotes de voz.
 goto falha
)
venv\Scripts\python.exe -m pip install --only-binary=:all: --force-reinstall --no-deps ctranslate2==4.9.4 faster-whisper==1.2.1 || goto falha
venv\Scripts\python.exe -m pip check || goto falha
venv\Scripts\python.exe "%TESTE%" voz || goto falha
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
