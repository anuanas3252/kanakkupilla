# Python process image (ARCHITECTURE 5 and 14). One Dockerfile builds every Python image. The
# build argument EXTRA names the pyproject extra the image installs, so the api image never
# contains LangChain, LangGraph, or Langfuse (they come only with the ai extra).
#
#   docker build -f infra/images/python-base/Dockerfile --build-arg EXTRA=api -t kanakku/api:dev .
#
# Build from the repository root, so .dockerignore applies. Base images are pinned by digest
# (SR-29). Digests were resolved on 2026-12-10 with `docker buildx imagetools inspect`. To move
# to a newer base, resolve the new digest, rebuild, run `make build`, and scan the image.

# Builder tool only. uv never reaches the runtime stage. Its version matches the uv_build range
# in backend/pyproject.toml (>=0.12.3,<0.13). The image holds one static binary.
FROM ghcr.io/astral-sh/uv:0.12.3@sha256:2d890623d310b57771ce840f0da5eed5fc6d657da05ffaa45d82797b53fa3abc AS uv

# --- Builder: resolve the locked dependencies and install the project ---
FROM python:3.14-slim@sha256:38252129834048ebaf378a26f982717f92dc6328708291e8638eb3d9c5940e58 AS builder

ARG EXTRA=api

# The builder and the runtime stage share a base image and the path /app, so the virtual
# environment's interpreter symlink and script shebangs stay valid after the copy.
ENV UV_PYTHON_DOWNLOADS=never \
    UV_PYTHON_PREFERENCE=only-system \
    UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1 \
    UV_NO_CACHE=1

COPY --from=uv /uv /usr/local/bin/uv

WORKDIR /app

# Dependencies first, so this layer is reused until the lockfile changes. --locked installs
# exactly what uv.lock pins (with its hashes), never re-resolves, and fails the build when
# uv.lock is out of date with pyproject.toml.
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --locked --no-dev --no-install-project --extra "$EXTRA"

# Then the project itself (an editable install that points at /app/src).
COPY backend/src ./src
COPY backend/alembic ./alembic
COPY backend/alembic.ini ./alembic.ini
RUN uv sync --locked --no-dev --extra "$EXTRA" \
    && python -m compileall -q ./src \
    && chmod -R a+rX,go-w ./src ./alembic ./alembic.ini

# --- Runtime ---
FROM python:3.14-slim@sha256:38252129834048ebaf378a26f982717f92dc6328708291e8638eb3d9c5940e58 AS runtime

# The code is owned by root and the user cannot write it. The compose file adds the read-only
# root filesystem, so nothing writes bytecode at run time.
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

# The runtime needs only the virtual environment copied below, which has no pip of its own
# (uv does not install it). The base image's pip is build tooling that the app never runs. It
# vendors setuptools, and `make scan` found a fixed HIGH advisory in that vendored pin, so remove
# pip, ensurepip (which would reinstall it), and setuptools and wheel if a base ever ships them.
# `make build` fails if the base interpreter can import any of them. The virtual environment is
# not copied yet, so `python` here is the base interpreter.
RUN site="$(python -c 'import sysconfig; print(sysconfig.get_path("purelib"))')" \
    && stdlib="$(python -c 'import sysconfig; print(sysconfig.get_path("stdlib"))')" \
    && test -d "$site" && test -d "$stdlib" \
    && rm -rf /usr/local/bin/pip /usr/local/bin/pip3 /usr/local/bin/pip3.* \
        "$site"/pip "$site"/pip-*.dist-info \
        "$site"/setuptools "$site"/setuptools-*.dist-info "$site"/pkg_resources \
        "$site"/wheel "$site"/wheel-*.dist-info \
        "$stdlib"/ensurepip

RUN groupadd --gid 10001 kanakku \
    && useradd --uid 10001 --gid 10001 --no-create-home --home-dir /nonexistent \
        --shell /usr/sbin/nologin kanakku

WORKDIR /app
COPY --from=builder /app/.venv /app/.venv
COPY --from=builder /app/src /app/src
COPY --from=builder /app/alembic /app/alembic
# The migrate container runs `alembic -c /app/alembic.ini upgrade head`.
COPY --from=builder /app/alembic.ini /app/alembic.ini
# uvicorn's built-in log setup installs handlers that bypass the JSON formatter. This file
# configures nothing, so uvicorn's records reach the JSON handler that the app installs.
COPY --chmod=0644 infra/images/python-base/uvicorn-log.json /app/uvicorn-log.json

USER 10001:10001
EXPOSE 8000

# The api image's default command. Other images (workers, dispatcher, CLI) set their own
# command in the compose file.
CMD ["uvicorn", "--factory", "kanakku.entrypoints.api:build_app", "--host", "0.0.0.0", "--port", "8000", "--log-config", "/app/uvicorn-log.json"]
