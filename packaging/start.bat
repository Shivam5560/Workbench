@echo off
rem Start Workbench from the wheel next to this file. Double-click it, or drag a project folder onto it.
rem The first start installs what is missing: uv, Python and Workbench itself. Later starts reuse them and download
rem nothing; a newer wheel next to this file is installed once, in place of the old one.
setlocal

set "WHEEL="
for %%f in ("%~dp0workbench-*.whl") do (
  set "WHEEL=%%~ff"
  set "WHEELNAME=%%~nf"
)
if not defined WHEEL (
  echo No workbench-*.whl file found next to this file. Unzip the whole release, then start this file again.
  goto fail
)
for /f "tokens=2 delims=-" %%v in ("%WHEELNAME%") do set "VERSION=%%v"

rem uv: on PATH, where its installer puts it, or installed now
set "UV="
for /f "delims=" %%u in ('where uv 2^>nul') do if not defined UV set "UV=%%u"
if not defined UV if exist "%USERPROFILE%\.local\bin\uv.exe" set "UV=%USERPROFILE%\.local\bin\uv.exe"
if not defined UV if exist "%USERPROFILE%\.cargo\bin\uv.exe" set "UV=%USERPROFILE%\.cargo\bin\uv.exe"
if defined UV goto have_uv
echo Installing uv (once)...
powershell -NoProfile -ExecutionPolicy ByPass -Command "irm https://astral.sh/uv/install.ps1 | iex"
if exist "%USERPROFILE%\.local\bin\uv.exe" set "UV=%USERPROFILE%\.local\bin\uv.exe"
if not defined UV (
  echo uv was installed, but it can't be found. Close this window and start this file again.
  goto fail
)
:have_uv

rem Workbench: installed once per version
set "LIST=%TEMP%\workbench-tools-%RANDOM%.txt"
"%UV%" tool list > "%LIST%" 2>nul
findstr /x /c:"workbench v%VERSION%" "%LIST%" >nul
set "SAME=%ERRORLEVEL%"
del "%LIST%" >nul 2>nul
if "%SAME%"=="0" goto installed
echo Installing Workbench %VERSION% (once; Python comes too if this computer has none)...
"%UV%" tool install --force --python 3.12 "%WHEEL%"
if errorlevel 1 goto fail
:installed

set "BINFILE=%TEMP%\workbench-bin-%RANDOM%.txt"
"%UV%" tool dir --bin > "%BINFILE%"
set /p BIN=<"%BINFILE%"
del "%BINFILE%" >nul 2>nul

echo Starting Workbench in your browser. Close this window to stop it.
if "%~1"=="" (
  "%BIN%\workbench.exe"
) else (
  "%BIN%\workbench.exe" "%~1"
)
if errorlevel 1 goto fail
exit /b 0

:fail
pause
exit /b 1
