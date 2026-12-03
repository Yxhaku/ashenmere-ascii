@echo off
setlocal
call "%~dp0prepare-runtime.bat" app "%~dp0..\requirements.txt"
if errorlevel 1 exit /b 1
"%ASHEN_PYTHON%" %*
exit /b %errorlevel%
