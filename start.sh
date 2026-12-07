#!/usr/bin/env bash
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PARENT="$(dirname "$DIR")"
PKG="$(basename "$DIR")"

if [ -x "$DIR/.venv/bin/python" ]; then
  PY="$DIR/.venv/bin/python"
else
  echo "Creating virtual environment in .venv ..."
  python3 -m venv "$DIR/.venv"
  "$DIR/.venv/bin/python" -m pip install -r "$DIR/requirements.txt"
  PY="$DIR/.venv/bin/python"
fi

cd "$PARENT"
exec "$PY" -m "$PKG" web "$@"
