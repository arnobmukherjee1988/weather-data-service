# ─────────────────────────────────────────────────────────────────────────────
# Weather Data Service
# ─────────────────────────────────────────────────────────────────────────────
# Multi-stage build:
#   builder  — installs Python deps
#   runtime  — lean final image with only what's needed to run
# ─────────────────────────────────────────────────────────────────────────────

# ── Stage 1: builder ──────────────────────────────────────────────────────────
FROM python:3.12-slim AS builder

WORKDIR /build

COPY requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt


# ── Stage 2: runtime ──────────────────────────────────────────────────────────
FROM python:3.12-slim AS runtime

LABEL org.opencontainers.image.title="Weather Data Service" \
      org.opencontainers.image.description="Harmonised weather data pipeline for Nordic and European locations" \
      org.opencontainers.image.version="1.0.0"

# Copy installed Python packages from builder stage
COPY --from=builder /install /usr/local

WORKDIR /app

# Copy application source
COPY src/           ./src/
COPY main.py        .
COPY api.py         .
COPY weather_service.py .
COPY visualizations.py  .

# Create output directory (override with a volume mount at runtime)
RUN mkdir -p /app/data

# Non-root user for security
RUN useradd --create-home --shell /bin/bash appuser \
    && chown -R appuser:appuser /app
USER appuser

ENV CONFIG_PATH=config/config.yaml

CMD ["sh", "-c", "python main.py ${CONFIG_PATH}"]
