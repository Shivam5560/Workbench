#!/usr/bin/env sh
# Build a shareable release: dist/workbench-<version>/ and a .zip of it.
# Run from anywhere: sh packaging/release.sh
set -e
root=$(cd "$(dirname "$0")/.." && pwd)
cd "$root"

version=$(sed -n 's/^version = "\(.*\)"/\1/p' pyproject.toml)
out="dist/workbench-$version"

npm --prefix web ci
npm --prefix web run build
rm -rf "$out" "$out.zip" "dist/workbench-$version-py3-none-any.whl"
uv build --wheel --out-dir dist

mkdir -p "$out"
cp "dist/workbench-$version-py3-none-any.whl" packaging/start.bat packaging/start.sh packaging/README.txt "$out/"
chmod +x "$out/start.sh"
(cd dist && uv run --no-project python -m zipfile -c "workbench-$version.zip" "workbench-$version")
echo "Release ready: $out and $out.zip"
