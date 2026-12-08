#!/usr/bin/env sh
# Start Workbench from the wheel next to this file.
# The first start installs what is missing: uv, Python and Workbench itself. Later starts reuse them and download
# nothing; a newer wheel next to this file is installed once, in place of the old one.
# Usage: sh start.sh [project-folder]
set -e
here=$(cd "$(dirname "$0")" && pwd)

wheel=$(ls "$here"/workbench-*.whl 2>/dev/null | tail -n 1)
if [ -z "$wheel" ]; then
  echo "No workbench-*.whl file found next to this file. Unzip the whole release, then run this file again."
  exit 1
fi
version=$(basename "$wheel" | sed 's/^workbench-\([^-]*\)-.*/\1/')

find_uv() {
  for c in "$(command -v uv 2>/dev/null)" "${XDG_BIN_HOME:-}/uv" "$HOME/.local/bin/uv" "$HOME/.cargo/bin/uv"; do
    if [ -n "$c" ] && [ -x "$c" ]; then echo "$c"; return 0; fi
  done
  return 1
}

uv=$(find_uv || true)
if [ -z "$uv" ]; then
  echo "Installing uv (once)..."
  if command -v curl >/dev/null 2>&1; then
    curl -LsSf https://astral.sh/uv/install.sh | sh
  elif command -v wget >/dev/null 2>&1; then
    wget -qO- https://astral.sh/uv/install.sh | sh
  else
    echo "Workbench needs uv, and neither curl nor wget is here to fetch it. See https://docs.astral.sh/uv/"
    exit 1
  fi
  uv=$(find_uv || true)
  if [ -z "$uv" ]; then
    echo "uv was installed, but it can't be found. Open a new terminal and run this file again."
    exit 1
  fi
fi

if [ "$("$uv" tool list 2>/dev/null | sed -n 's/^workbench v//p')" != "$version" ]; then
  echo "Installing Workbench $version (once; Python comes too if this computer has none)..."
  "$uv" tool install --force --python 3.12 "$wheel"
fi

echo "Starting Workbench in your browser. Press Ctrl+C to stop it."
exec "$("$uv" tool dir --bin)/workbench" "$@"
