@echo off
setlocal
cd /d "%~dp0.."
if not exist ".runtime\logs\." mkdir ".runtime\logs" || goto setup_failed
call "%~dp0prepare-runtime.bat" app requirements.txt
if errorlevel 1 goto setup_failed
"%ASHEN_PYTHON%" -m tools.run_capped --seconds 60 -- -m tools.check_gpu > ".runtime\logs\gpu-report.txt" 2>&1
if errorlevel 1 goto fail
type ".runtime\logs\gpu-report.txt"
set "choice="
set /p "choice=Compare CPU and WebGPU output? [y/N] "
setlocal EnableDelayedExpansion
if /i not "!choice!"=="y" goto end
endlocal
call "%~dp0prepare-runtime.bat" gpu requirements.txt
if errorlevel 1 goto setup_failed
set "VRAM_MONITOR="
where nvidia-smi.exe >nul 2>&1 && set "VRAM_MONITOR=--gpu"
"%ASHEN_PYTHON%" -m tools.run_capped --seconds 90 %VRAM_MONITOR% -- -m tools.gpu_trial >> ".runtime\logs\gpu-report.txt" 2>&1
if errorlevel 1 goto fail
type ".runtime\logs\gpu-report.txt"

:end
echo Report: .runtime\logs\gpu-report.txt
pause
exit /b 0

:fail
if exist ".runtime\logs\gpu-report.txt" type ".runtime\logs\gpu-report.txt"
:setup_failed
echo GPU diagnostics failed.
pause
exit /b 1
