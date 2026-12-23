#!/usr/bin/env bash
set -euo pipefail

APP_DIR="$(cd "$(dirname "$0")" && pwd)"
VENV_PY="$APP_DIR/.venv/bin/python"

if [ ! -x "$VENV_PY" ]; then
  echo "Setting up virtual environment..."
  python3 -m venv "$APP_DIR/.venv"
  "$VENV_PY" -m pip install -r "$APP_DIR/requirements.txt"
fi

PORT="$("$VENV_PY" -c "
import socket
for p in range(5050, 5150):
    s = socket.socket()
    try:
        s.bind(('127.0.0.1', p))
        print(p)
        break
    except OSError:
        pass
    finally:
        s.close()
")"

echo "Starting keyboard-first Lab attendance (Flask) at http://127.0.0.1:$PORT"
PORT="$PORT" exec "$VENV_PY" "$APP_DIR/web.py"
