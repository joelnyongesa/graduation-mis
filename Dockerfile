# syntax=docker/dockerfile:1
# Graduation MIS container image. Two stages keep build tools (uv, caches) out of the final image.

# ---------- Stage 1: install Python dependencies into /opt/venv ----------
FROM python:3.12-slim-trixie AS builder

# uv is copied from its official image, pinned to the same version used in CI.
COPY --from=ghcr.io/astral-sh/uv:0.11.6 /uv /uvx /bin/

# UV_COMPILE_BYTECODE: precompile .pyc files for faster start-up.
# UV_LINK_MODE=copy: the cache is a separate mount, so copy files instead of hard-linking.
# UV_PROJECT_ENVIRONMENT: put the venv outside /app so a dev bind-mount over /app does not hide it.
# UV_PYTHON_DOWNLOADS=never: use the image's Python 3.12, never download another one.
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_PYTHON_DOWNLOADS=never

WORKDIR /app

# Copy only the dependency files first, so this layer is cached until dependencies change.
COPY pyproject.toml uv.lock .python-version ./

# --frozen: install exactly what uv.lock says (fail if it is out of date).
# --no-dev: skip test/lint tools. --no-install-project: the source is not a package (package = false).
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project

# ---------- Optional stage: development tools (used by the `tools` Compose service) ----------
# Adds lint/type/test tools and make, for running `make check` in Linux when the host
# cannot run Python (e.g. locked-down Windows laptops). Never deployed: the runtime stage
# below is the default build target because it is last.
FROM builder AS devtools
RUN apt-get update \
    && apt-get install -y --no-install-recommends make git \
    && rm -rf /var/lib/apt/lists/*
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-install-project
ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_FROZEN=1

# ---------- Stage 2: the runtime image ----------
FROM python:3.12-slim-trixie AS runtime

# Git commit SHA, passed in by CI; reported by /healthz as "version".
ARG GIT_SHA=dev

# PATH: use the venv's python/gunicorn by default.
# PORT: gunicorn binds 0.0.0.0:$PORT automatically; Cloud Run overrides it (usually 8080).
ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DJANGO_SETTINGS_MODULE=config.settings.production \
    GIT_SHA=$GIT_SHA \
    PORT=8000

# Unprivileged system user; /app is created and owned by it so collectstatic can write staticfiles/.
RUN groupadd --system app \
    && useradd --system --gid app --home-dir /app --no-create-home app \
    && mkdir /app \
    && chown app:app /app

WORKDIR /app

# The venv is read-only at runtime, so it can stay owned by root.
COPY --from=builder /opt/venv /opt/venv

# Application source (.dockerignore excludes secrets, caches, tests and docs).
COPY --chown=app:app . .

USER app

# Collect static files into /app/staticfiles for whitenoise to serve.
# The variables below exist ONLY for this command: production settings require them to import,
# but collectstatic never uses the database or the secret. Real values are injected at runtime.
RUN DJANGO_SECRET_KEY=build-only-not-secret \
    DJANGO_ALLOWED_HOSTS=localhost \
    DATABASE_URL=sqlite:///:memory: \
    python manage.py collectstatic --noinput

# Export target for EXPORT_URI=file:///app/exports. Created here, owned by "app", so a Docker
# volume mounted on it starts with that owner and the export can write to it.
RUN mkdir -p /app/exports

EXPOSE 8000

# No HEALTHCHECK: production ALLOWED_HOSTS may not include localhost, and Cloud Run uses its own probes.
CMD ["gunicorn", "config.wsgi:application", "--workers", "2", "--threads", "4", "--timeout", "60", "--access-logfile", "-"]
