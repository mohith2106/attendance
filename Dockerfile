FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=8080 \
    TRUST_PROXY=1 \
    HTTPS=1

# Tesseract for plain-table roll matching, DejaVu fonts for crisp PDF tables, minimal OpenCV/Pillow libs
RUN apt-get update && apt-get install -y --no-install-recommends \
    tesseract-ocr \
    fonts-dejavu-core \
    libglib2.0-0 \
    libgl1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt requirements-deploy.txt ./
RUN pip install -r requirements-deploy.txt

COPY web.py tick.py reports.py security.py qr_svg.py templates_export.py ./
COPY static ./static
COPY templates ./templates

RUN mkdir -p /app/runs && chmod 700 /app/runs

# Single worker with threads keeps in-memory STORE consistent across requests
# while allowing concurrent uploads and health checks.
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request, os; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\", \"8080\")}/healthz', timeout=3)"

CMD ["sh", "-c", "exec gunicorn --bind 0.0.0.0:${PORT:-8080} --workers 1 --threads 4 --timeout 120 web:app"]
