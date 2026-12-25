#!/usr/bin/env bash
set -euo pipefail

APP_DIR="$(cd "$(dirname "$0")" && pwd)"
VENV_PY="$APP_DIR/.venv/bin/python"

if [ ! -x "$VENV_PY" ]; then
  echo "Setting up virtual environment..."
  python3 -m venv "$APP_DIR/.venv"
  "$VENV_PY" -m pip install -r "$APP_DIR/requirements.txt"
fi

PHONE_MODE=0
if [ "${1:-}" = "--phone" ]; then
  PHONE_MODE=1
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

if [ "$PHONE_MODE" = "1" ]; then
  echo "Starting Tickline at http://127.0.0.1:$PORT (phone upload enabled via private token link)"
else
  echo "Starting Tickline at http://127.0.0.1:$PORT (local only)"
fi
PHONE_MODE="$PHONE_MODE" PORT="$PORT" exec "$VENV_PY" "$APP_DIR/web.py"
