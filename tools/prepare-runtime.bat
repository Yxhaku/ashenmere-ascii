@echo off
rem Called by launchers with SETLOCAL active.
for %%I in ("%~dp0..") do set "ASHEN_ROOT=%%~fI"
set "ASHEN_RUNTIME=%ASHEN_ROOT%\.runtime"
set "ASHEN_VENV=%ASHEN_RUNTIME%\%~1"
set "ASHEN_PYTHON=%ASHEN_VENV%\Scripts\python.exe"
set "PYTHONPATH=%ASHEN_ROOT%\src"
set "PYTHONPYCACHEPREFIX=%ASHEN_RUNTIME%\pycache"
set "PIP_CACHE_DIR=%ASHEN_RUNTIME%\pip-cache"
set "PIP_DISABLE_PIP_VERSION_CHECK=1"
set "PYINSTALLER_CONFIG_DIR=%ASHEN_RUNTIME%\pyinstaller\cache"
set "TEMP=%ASHEN_RUNTIME%\tmp"
set "TMP=%TEMP%"

if not exist "%TEMP%\." mkdir "%TEMP%" || exit /b 1
if not exist "%ASHEN_PYTHON%" (
  py -3.15 -m venv "%ASHEN_VENV%"
  if errorlevel 1 (
    echo Install Python 3.15 ^(64-bit^) with Tcl/Tk and the Python Launcher from python.org.
    exit /b 1
  )
)
"%ASHEN_PYTHON%" -m pip install --dry-run --no-index --only-binary=:all: -r "%~2" >nul 2>&1 && "%ASHEN_PYTHON%" -m pip check >nul 2>&1 && exit /b 0

"%ASHEN_PYTHON%" -m pip install --only-binary=:all: -r "%~2" || exit /b 1
"%ASHEN_PYTHON%" -m pip check || exit /b 1
exit /b 0
