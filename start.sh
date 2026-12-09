#!/usr/bin/env bash
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PARENT="$(dirname "$DIR")"
PKG="$(basename "$DIR")"

install_pkg() {
  if command -v apt-get >/dev/null 2>&1; then
    sudo apt-get update && sudo apt-get install -y "$@"
  elif command -v dnf >/dev/null 2>&1; then
    sudo dnf install -y "$@"
  elif command -v pacman >/dev/null 2>&1; then
    sudo pacman -Sy --noconfirm "$@"
  elif command -v zypper >/dev/null 2>&1; then
    sudo zypper install -y "$@"
  elif command -v brew >/dev/null 2>&1; then
    brew install "$@"
  else
    echo "ERROR: No supported package manager found to install: $*" >&2
    exit 1
  fi
}

# 1. Ensure Python 3 (and venv module on Debian/Ubuntu) is installed
if ! command -v python3 >/dev/null 2>&1; then
  echo "Python 3 not found. Installing..."
  if command -v apt-get >/dev/null 2>&1; then
    install_pkg python3 python3-venv python3-pip
  else
    install_pkg python3
  fi
elif ! python3 -m venv --help >/dev/null 2>&1; then
  echo "python3-venv not found. Installing..."
  if command -v apt-get >/dev/null 2>&1; then
    install_pkg python3-venv
  fi
fi

# 2. Ensure FFmpeg is installed
if ! command -v ffmpeg >/dev/null 2>&1; then
  echo "FFmpeg not found. Installing..."
  install_pkg ffmpeg
fi

# 3. Create .venv and install dependencies on first run
if [ ! -x "$DIR/.venv/bin/python" ]; then
  echo "Creating virtual environment in .venv ..."
  python3 -m venv "$DIR/.venv"
fi

PY="$DIR/.venv/bin/python"
if [ ! -f "$DIR/.venv/.installed" ]; then
  echo "Installing dependencies (first run only)..."
  "$PY" -m pip install --upgrade pip
  "$PY" -m pip install -r "$DIR/requirements.txt"
  echo "ok" > "$DIR/.venv/.installed"
fi

cd "$PARENT"
exec "$PY" -m "$PKG" web "$@"
