#!/bin/bash
# Double-click this file on macOS to launch the DocOnline Appointments Exporter.
# A browser tab will open automatically at http://localhost:8765

DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$DIR"

# Check Python 3.10+
if ! command -v python3 &>/dev/null; then
  osascript -e 'display alert "Python 3 not found" message "Please install Python 3.10 or later from https://python.org" as critical'
  exit 1
fi

PY_VERSION=$(python3 -c "import sys; print(sys.version_info >= (3,10))")
if [ "$PY_VERSION" != "True" ]; then
  osascript -e 'display alert "Python too old" message "Python 3.10 or later is required. Please update Python." as critical'
  exit 1
fi

# Kill any previous instance on the same port
lsof -ti tcp:8765 | xargs kill -9 2>/dev/null

echo "Starting DocOnline Exporter at http://localhost:8765 ..."
python3 server.py
