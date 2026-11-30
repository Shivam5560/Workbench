@echo off
rem Start Workbench from the wheel next to this file.
rem Double-click it, or drag a project folder onto it.
setlocal

where uv >nul 2>nul
if errorlevel 1 (
  echo Workbench needs uv, which is not installed.
  echo Install it by running this in PowerShell, then start this file again:
  echo   powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
  pause
  exit /b 1
)

set "WHEEL="
for %%f in ("%~dp0workbench-*.whl") do set "WHEEL=%%~ff"
if not defined WHEEL (
  echo No workbench-*.whl file found next to this file.
  pause
  exit /b 1
)

echo Starting Workbench in your browser. Close this window to stop it.
if "%~1"=="" (
  uvx --from "%WHEEL%" workbench
) else (
  uvx --from "%WHEEL%" workbench "%~1"
)
if errorlevel 1 pause
