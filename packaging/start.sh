#!/usr/bin/env sh
# Start Workbench from the wheel next to this file.
# Usage: ./start.sh [project-folder]
set -e
here=$(cd "$(dirname "$0")" && pwd)

if ! command -v uv >/dev/null 2>&1; then
  echo "Workbench needs uv, which is not installed."
  echo "Install it, then run this file again:"
  echo "  curl -LsSf https://astral.sh/uv/install.sh | sh"
  exit 1
fi

wheel=$(ls "$here"/workbench-*.whl 2>/dev/null | tail -n 1)
if [ -z "$wheel" ]; then
  echo "No workbench-*.whl file found next to this file."
  exit 1
fi

echo "Starting Workbench in your browser. Press Ctrl+C to stop it."
exec uvx --from "$wheel" workbench "$@"
