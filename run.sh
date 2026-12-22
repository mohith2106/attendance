#!/usr/bin/env bash
set -euo pipefail

APP_DIR="$(cd "$(dirname "$0")" && pwd)"
VENV_PY="$APP_DIR/.venv/bin/python"
STREAMLIT="$APP_DIR/.venv/bin/streamlit"

if [ ! -x "$STREAMLIT" ]; then
  echo "Setting up virtual environment..."
  python3 -m venv "$APP_DIR/.venv"
  "$APP_DIR/.venv/bin/pip" install -r "$APP_DIR/requirements.txt"
fi

PORT="$("$VENV_PY" -c "
import socket
for p in range(8501, 8600):
    s = socket.socket()
    try:
        s.bind(('0.0.0.0', p))
        print(p)
        break
    except OSError:
        pass
    finally:
        s.close()
")"

echo "Starting Tick-box Attendance at http://localhost:$PORT"
exec "$STREAMLIT" run "$APP_DIR/app.py" --server.port "$PORT"
