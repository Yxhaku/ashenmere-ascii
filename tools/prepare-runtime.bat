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
  call :create_venv
  if errorlevel 1 exit /b 1
)
"%ASHEN_PYTHON%" -m pip --version >nul 2>&1 || (
  echo Python environment is unavailable. Rename .runtime\%~1 and retry.
  exit /b 1
)
"%ASHEN_PYTHON%" -m pip install --dry-run --no-index --only-binary=:all: -r "%~2" >nul 2>&1 && "%ASHEN_PYTHON%" -m pip check >nul 2>&1 && exit /b 0

"%ASHEN_PYTHON%" -m pip install --only-binary=:all: -r "%~2" || exit /b 1
"%ASHEN_PYTHON%" -m pip check || exit /b 1
exit /b 0

:create_venv
setlocal
set "PYTHON_MANAGER_AUTOMATIC_INSTALL=false"
set "PYLAUNCHER_ALLOW_INSTALL="
for %%V in (3.15 3.14 3.13 3.12) do (
  py -V:%%V -c "import ensurepip, sys, sysconfig, tkinter; sys.exit(not (sysconfig.get_platform() == 'win-amd64' and not sysconfig.get_config_var('Py_GIL_DISABLED')))" >nul 2>&1
  if not errorlevel 1 (
    py -V:%%V -m venv "%ASHEN_VENV%" || exit /b 1
    exit /b 0
  )
)
echo Install standard x64 CPython 3.12, 3.13, 3.14, or 3.15 with pip, Tcl/Tk, and the py command from python.org.
exit /b 1
