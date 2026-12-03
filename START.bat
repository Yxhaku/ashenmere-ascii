@echo off
setlocal
cd /d "%~dp0"
call "%~dp0tools\python.bat" -m ashenmere_ascii
if not errorlevel 1 exit /b 0
echo Ashenmere ASCII startup failed. See the error above.
pause
exit /b 1
