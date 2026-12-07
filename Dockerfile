# =============================================================================
# Stage 1: Build 3D Vinyl Room Frontend (React 19 + Three.js + Vite)
# =============================================================================
FROM node:22-alpine AS web-builder

WORKDIR /app/web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund

COPY web/ ./
RUN npm run build

# =============================================================================
# Stage 2: Production Runtime (FastAPI serving Gold DW API + web/dist)
# =============================================================================
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    LOG_FORMAT=json \
    LOG_LEVEL=INFO \
    PORT=8000

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

WORKDIR /app

# Install runtime + FastAPI dependencies only (excludes dev & dbt for a lean image)
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-default-groups --group web

# Copy backend source & built frontend assets
COPY src/ ./src/
COPY --from=web-builder /app/web/dist ./web/dist

# Run as non-root user
RUN useradd --create-home --shell /bin/bash appuser \
    && chown -R appuser:appuser /app
USER appuser

EXPOSE 8000

CMD ["sh", "-c", ".venv/bin/uvicorn src.api.app:app --host 0.0.0.0 --port ${PORT:-8000}"]
