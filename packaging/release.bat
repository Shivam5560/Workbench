@echo off
rem Build a shareable release: dist\workbench-<version>\ and a .zip of it.
rem Windows twin of release.sh. Run from anywhere: packaging\release.bat
setlocal
cd /d "%~dp0.."

for /f "tokens=3" %%v in ('findstr /b /c:"version = " pyproject.toml') do set "VERSION=%%~v"
if not defined VERSION (echo Could not read the version from pyproject.toml & exit /b 1)
set "OUT=dist\workbench-%VERSION%"

call npm --prefix web ci || exit /b 1
call npm --prefix web run build || exit /b 1
if exist "%OUT%" rmdir /s /q "%OUT%"
if exist "%OUT%.zip" del "%OUT%.zip"
uv build --wheel --out-dir dist || exit /b 1

mkdir "%OUT%"
copy /y "dist\workbench-%VERSION%-py3-none-any.whl" "%OUT%\" >nul
copy /y packaging\start.bat "%OUT%\" >nul
copy /y packaging\start.sh "%OUT%\" >nul
copy /y packaging\README.txt "%OUT%\" >nul
pushd dist
uv run --no-project python -m zipfile -c "workbench-%VERSION%.zip" "workbench-%VERSION%" || (popd & exit /b 1)
popd
echo Release ready: %OUT% and %OUT%.zip
