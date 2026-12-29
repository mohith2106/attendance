# Hosting Tickline Online

By default, Tickline runs **100% locally** on `127.0.0.1` with zero logins needed.
Use this Docker pack when hosting Tickline online (Render, Railway, Fly.io, or your own VPS).

> **Note:** Vercel serverless is **not** compatible (4.5 MB body limit, no Tesseract binary, ephemeral storage, and heavy OpenCV/PDF bundle).

## Required Environment Variables

| Variable | Purpose |
| --- | --- |
| `APP_PASSWORD_HASH` *(recommended)* or `APP_PASSWORD` | Enables `/login` (5-attempt / 5-min IP lockout) and isolates saved state per browser session (`runs/active_state/<hash>/`). |
| `FLASK_SECRET_KEY` | Random secret signing key: `python3 -c "import secrets; print(secrets.token_hex(32))"` |
| `ADMIN_PASSWORD_HASH` *(recommended)* or `ADMIN_PASSWORD` | Protects `/admin` usage metrics and log pruning. |
| `TRUST_PROXY` | Set to `1` behind Render / Railway / Fly.io HTTPS reverse proxies (enables `ProxyFix`, `Secure` cookies, and `HSTS`). |
| `HTTPS` | Set to `1` to enforce `Secure` session cookies and `Strict-Transport-Security`. |
| `PHONE_MODE` | Keep **unset / `0`** online — phones simply open the HTTPS URL directly after signing in. |

Generate a hashed password (no plaintext stored in host settings):
```bash
python3 -c "from werkzeug.security import generate_password_hash; print(generate_password_hash('your-strong-password'))"
```

## Pre-Launch Checklist
1. **Use synthetic demo data** until your department approves storing real student records online.
2. **Mount a persistent disk at `/app/runs`** if you want saved sessions, history, and `/admin` counters to survive redeploys (free tiers reset ephemeral disk).
3. Note: `History` (`runs/`) is shared across users who share the same workspace password; active edits/auto-saves are isolated per browser session.

## Quick Deploy Options

### 1. Render (Blueprint)
1. Push this repo to GitHub.
2. In Render, choose **New → Blueprint** and select the repo (`render.yaml` is preconfigured).
3. Fill in `APP_PASSWORD` (or `APP_PASSWORD_HASH`) and `ADMIN_PASSWORD` (or `ADMIN_PASSWORD_HASH`).

### 2. Railway
1. Create a new project from GitHub — Railway auto-detects `Dockerfile`.
2. Add the environment variables above (`PORT` is set automatically).
3. Optional: add a persistent volume mounted at `/app/runs`.

### 3. Fly.io
```bash
fly launch --copy-config --no-deploy
fly secrets set APP_PASSWORD_HASH="scrypt:..." ADMIN_PASSWORD_HASH="scrypt:..." FLASK_SECRET_KEY="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
fly deploy
```

### 4. Any Docker Host
```bash
docker build -t tickline .
docker run -d -p 8080:8080 \
  -e APP_PASSWORD="your-strong-password" \
  -e ADMIN_PASSWORD="your-admin-password" \
  -e FLASK_SECRET_KEY="replace-with-64-hex-chars" \
  -e TRUST_PROXY=0 -e HTTPS=0 \
  tickline
```
Health check endpoint: `GET /healthz` → `{"ok": true}` (HTTP 200).
