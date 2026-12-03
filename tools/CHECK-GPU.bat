@echo off
setlocal
cd /d "%~dp0.."
if not exist ".runtime\logs\." mkdir ".runtime\logs" || goto fail
call "%~dp0python.bat" -m tools.check_gpu > ".runtime\logs\gpu-report.txt" 2>&1
if errorlevel 1 goto fail
type ".runtime\logs\gpu-report.txt"
set "choice="
set /p "choice=Set up the optional WebGPU environment and run pixel comparison? [y/N] "
setlocal EnableDelayedExpansion
if /i not "!choice!"=="y" goto end
endlocal
call "%~dp0prepare-runtime.bat" gpu tools\requirements-gpu.txt
if errorlevel 1 goto fail
"%ASHEN_PYTHON%" -m tools.check_gpu >> ".runtime\logs\gpu-report.txt" 2>&1
if errorlevel 1 goto fail
set "VRAM_MONITOR="
where nvidia-smi.exe >nul 2>&1 && set "VRAM_MONITOR=--gpu"
"%ASHEN_PYTHON%" -m tools.run_capped --gib 2 --seconds 90 %VRAM_MONITOR% -- "%ASHEN_PYTHON%" -m tools.gpu_trial >> ".runtime\logs\gpu-report.txt" 2>&1
if errorlevel 1 goto fail
type ".runtime\logs\gpu-report.txt"

:end
echo Report: .runtime\logs\gpu-report.txt
pause
exit /b 0

:fail
if exist ".runtime\logs\gpu-report.txt" type ".runtime\logs\gpu-report.txt"
echo GPU diagnostics failed. See the error above.
pause
exit /b 1
