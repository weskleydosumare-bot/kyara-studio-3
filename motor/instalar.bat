@echo off
setlocal
cd /d "%~dp0" || exit /b 1
set "PYTHONUTF8=1"
set "PATH=%LOCALAPPDATA%\Microsoft\WinGet\Links;%ProgramFiles%\WinGet\Links;%USERPROFILE%\.deno\bin;%PATH%"
set "ETAPA=Python 3.11"
> "etapa.txt" echo Instalando %ETAPA%
call :localizar_python
if not defined PYTHON_EXE (
    winget install --id Python.Python.3.11 --exact --source winget --accept-package-agreements --accept-source-agreements
    call :localizar_python
)
if not defined PYTHON_EXE goto :erro_python

set "ETAPA=Microsoft Visual C++ x64"
> "etapa.txt" echo Instalando %ETAPA%
"%PYTHON_EXE%" %PYTHON_ARG% -c "import ctypes; ctypes.WinDLL('msvcp140.dll'); ctypes.WinDLL('vcruntime140_1.dll')" >nul 2>&1
if errorlevel 1 (
    winget install --id Microsoft.VCRedist.2015+.x64 --exact --source winget --silent --disable-interactivity --accept-package-agreements --accept-source-agreements
    if errorlevel 1 goto :erro
    "%PYTHON_EXE%" %PYTHON_ARG% -c "import ctypes; ctypes.WinDLL('msvcp140.dll'); ctypes.WinDLL('vcruntime140_1.dll')" >nul 2>&1
    if errorlevel 1 goto :erro
)

set "ETAPA=FFmpeg"
> "etapa.txt" echo Instalando %ETAPA%
where ffmpeg >nul 2>&1
if errorlevel 1 (
    winget install --id Gyan.FFmpeg --exact --source winget --accept-package-agreements --accept-source-agreements
    if errorlevel 1 goto :erro
)
set "ETAPA=Deno"
> "etapa.txt" echo Instalando %ETAPA%
where deno >nul 2>&1
if errorlevel 1 (
    winget install --id DenoLand.Deno --exact --source winget --accept-package-agreements --accept-source-agreements
    if errorlevel 1 goto :erro
)
set "ETAPA=ambiente Python"
> "etapa.txt" echo Instalando %ETAPA%
"%PYTHON_EXE%" %PYTHON_ARG% -m venv "venv" || goto :erro
set "ETAPA=dependencias Python"
> "etapa.txt" echo Instalando %ETAPA%
"venv\Scripts\python.exe" -m pip install --upgrade pip || goto :erro
"venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt || goto :erro
"venv\Scripts\python.exe" -m pip check || goto :erro
"venv\Scripts\python.exe" -c "from voice_runtime import preparar_voz; print('Voz pronta:', preparar_voz()[0])" || goto :erro
set "ETAPA=modelos de OCR e voz"
> "etapa.txt" echo Instalando %ETAPA%
"venv\Scripts\python.exe" main.py --preparar-modelos || goto :erro
where ffmpeg >nul 2>&1 || goto :erro
where deno >nul 2>&1 || goto :erro
> "pronto-3.0-look" echo OK
exit /b 0
:localizar_python
set "PYTHON_EXE="
set "PYTHON_ARG="
py -3.11 -c "import struct,sys; sys.exit(struct.calcsize('P') != 8)" >nul 2>&1
if not errorlevel 1 (
    set "PYTHON_EXE=py"
    set "PYTHON_ARG=-3.11"
    exit /b 0
)
for %%I in ("%LOCALAPPDATA%\Programs\Python\Python311\python.exe" "%ProgramW6432%\Python311\python.exe" "%ProgramFiles%\Python311\python.exe" "python.exe") do (
    if not defined PYTHON_EXE call :testar_python "%%~I"
)
exit /b 0

:testar_python
"%~1" -c "import struct,sys; sys.exit(sys.version_info[:2] != (3,11) or struct.calcsize('P') != 8)" >nul 2>&1
if not errorlevel 1 set "PYTHON_EXE=%~1"
exit /b 0

:erro_python
:erro
echo Falha na etapa %ETAPA%
exit /b 1
