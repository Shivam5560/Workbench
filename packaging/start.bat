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
rem curl and tar come with Windows 10 and 11; no PowerShell script, which locked-down machines often block
echo Installing uv (once)...
set "UVDIR=%USERPROFILE%\.local\bin"
set "UVARCH=x86_64"
if /i "%PROCESSOR_ARCHITECTURE%"=="ARM64" set "UVARCH=aarch64"
if not exist "%UVDIR%" mkdir "%UVDIR%"
set "UVZIP=%TEMP%\uv-%RANDOM%.zip"
curl.exe -LsSf -o "%UVZIP%" "https://github.com/astral-sh/uv/releases/latest/download/uv-%UVARCH%-pc-windows-msvc.zip"
if errorlevel 1 goto no_uv
tar -xf "%UVZIP%" -C "%UVDIR%"
del "%UVZIP%" >nul 2>nul
if exist "%UVDIR%\uv.exe" set "UV=%UVDIR%\uv.exe"
if defined UV goto have_uv
:no_uv
echo Couldn't install uv. Check the internet connection and start this file again, or install uv: https://docs.astral.sh/uv/
goto fail
:have_uv

rem Workbench: installed once per version
set "LIST=%TEMP%\workbench-tools-%RANDOM%.txt"
"%UV%" tool list > "%LIST%" 2>nul
set "INSTALLED="
rem uv ends lines with LF only, which findstr /x doesn't match: read the version and compare it instead
for /f "tokens=2" %%v in ('findstr /b /c:"workbench v" "%LIST%"') do set "INSTALLED=%%v"
del "%LIST%" >nul 2>nul
if "%INSTALLED%"=="v%VERSION%" goto installed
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
