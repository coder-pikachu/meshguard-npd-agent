# syntax=docker/dockerfile:1
# ==============================================================================
# Stage 1: Dependency & Wheel Builder (Astral uv + Python 3.11 Bookworm Slim)
# ==============================================================================
FROM ghcr.io/astral-sh/uv:python3.11-bookworm-slim AS builder

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    MPLBACKEND=Agg

WORKDIR /app

COPY pyproject.toml README.md uv.lock* ./
COPY src/ ./src/
COPY data/ ./data/
COPY scripts/ ./scripts/

RUN uv sync --no-dev --no-editable

# ==============================================================================
# Stage 2: Hardened Non-Root Runtime (Unified Google ADK + MeshGuard 3D Studio)
# ==============================================================================
FROM python:3.11-slim-bookworm AS runtime

ENV MESHGUARD_REPO_ROOT=/app \
    MPLBACKEND=Agg \
    MPLCONFIGDIR=/tmp/matplotlib \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PORT=8080 \
    PYTHONPATH="/app/src" \
    PATH="/app/.venv/bin:$PATH"

RUN groupadd --gid 10001 meshguard && \
    useradd --uid 10001 --gid 10001 --create-home --shell /usr/sbin/nologin meshguard

WORKDIR /app

COPY --from=builder --chown=meshguard:meshguard /app/.venv /app/.venv
COPY --chown=meshguard:meshguard pyproject.toml README.md ./
COPY --chown=meshguard:meshguard data/ ./data/
COPY --chown=meshguard:meshguard skills/ ./skills/
COPY --chown=meshguard:meshguard src/ ./src/
COPY --chown=meshguard:meshguard scripts/ ./scripts/
COPY --chown=meshguard:meshguard assets/ ./assets/

# Ensure governed `/app/assets`, `/app/outputs`, and `/tmp/meshguard_outputs`
# exist and are writable by non-root `meshguard` (UID 10001) on Cloud Run Gen2
RUN mkdir -p /app/assets /app/outputs /tmp/meshguard_outputs /tmp/matplotlib && \
    chown -R meshguard:meshguard /app/assets /app/outputs /tmp/meshguard_outputs /tmp/matplotlib && \
    chmod 775 /app/assets /app/outputs /tmp/meshguard_outputs /tmp/matplotlib

USER meshguard

# Ensure synthetic flawed bracket STL + 4-view PNG exist even on fresh git clones
RUN if [ ! -f /app/assets/bracket_rev_a.stl ]; then \
        python scripts/generate_demo_stl.py; \
    fi

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/list-apps', timeout=3)" || exit 1

CMD ["sh", "-c", "exec uvicorn meshguard.server:app --host 0.0.0.0 --port ${PORT:-8080}"]
