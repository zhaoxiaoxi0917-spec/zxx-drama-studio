# Multi-stage production Dockerfile for ZXX Drama Studio (Public Cloud Mode)
# Optimized for Render ($PORT), Hugging Face Spaces (port 7860, UID 1000),
# Google Cloud Run ($PORT), Railway, and Fly.io.

# ---------- Stage 1: Build React/Vite + Tailwind v4 Frontend (glibc for native oxide binaries) ----------
FROM node:22-slim AS frontend-builder
WORKDIR /build/frontend

COPY frontend/package.json ./
RUN npm install --no-audit --no-fund

COPY frontend/ ./
RUN npm run build

# ---------- Stage 2: Python 3.12 FastAPI + Static SPA Runtime ----------
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    ZXX_PUBLIC_MODE=1 \
    ZXX_STUDIO_ROOT=/app \
    ZXX_WORKSPACE_ROOT=/app/data/workspace \
    ZXX_PROJECTS_ROOT=/app/data/projects \
    ZXX_STATE_HOME_DIR=/app/data/state \
    ZXX_DESKTOP_HELPER_ROOT=/app/data/helper \
    ZXX_STUDIO_HOST=0.0.0.0 \
    PORT=10000

WORKDIR /app

# Create non-root UID 1000 user (best practice on Render / Cloud Run / HF Spaces)
RUN useradd -m -u 1000 studio \
    && mkdir -p /app/data/workspace /app/data/projects /app/data/state /app/data/helper \
    && chown -R studio:studio /app

COPY requirements.txt ./
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r requirements.txt

COPY --chown=studio:studio backend/ ./backend/
COPY --from=frontend-builder --chown=studio:studio /build/frontend/dist ./frontend/dist

USER studio
EXPOSE 10000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import os, urllib.request; p=os.environ.get('PORT','10000'); urllib.request.urlopen(f'http://127.0.0.1:{p}/api/health', timeout=3)" || exit 1

CMD ["sh", "-c", "uvicorn backend.main:app --host 0.0.0.0 --port ${PORT:-10000} --proxy-headers --forwarded-allow-ips='*'"]
