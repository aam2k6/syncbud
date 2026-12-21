# syntax=docker/dockerfile:1.7
# Python services: api, worker, kernels. Build context: repository root.
# Targets: `api`, `worker`, `kernels`. Multi-arch: linux/amd64 and linux/arm64.

ARG PYTHON_IMAGE=python:3.12-slim-trixie@sha256:d348349087e79cfc52b4a3eda389c62ff9cee8f71f01cafb9e0f4e3e7eb70c14
ARG DEBIAN_IMAGE=debian:trixie-slim@sha256:353279db7fe205451ab3aaf24621c31ce51c344b72fc8a1e9e8003dc03833747
ARG UV_IMAGE=ghcr.io/astral-sh/uv:0.13.17@sha256:8378047194bd6f361220fb1a9af9cebb3f348ae967f2c7d5997d47fc3dd64fe9
ARG NSJAIL_REF=3.6

FROM ${UV_IMAGE} AS uv

# ---- dependency builder: one virtualenv per service ----
FROM ${PYTHON_IMAGE} AS builder
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never UV_FROZEN=1
WORKDIR /app
COPY pyproject.toml uv.lock ./
COPY packages/schemas/pyproject.toml packages/schemas/pyproject.toml
COPY services/core/pyproject.toml services/core/pyproject.toml
COPY services/api/pyproject.toml services/api/pyproject.toml
COPY services/worker/pyproject.toml services/worker/pyproject.toml
COPY services/kernels/pyproject.toml services/kernels/pyproject.toml
ARG SERVICE
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --no-dev --no-install-workspace --package "syncbud-${SERVICE}"
COPY packages/schemas packages/schemas
COPY services services
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --no-dev --no-editable --package "syncbud-${SERVICE}"

# ---- common runtime ----
FROM ${PYTHON_IMAGE} AS runtime
RUN groupadd --system --gid 10001 app && useradd --system --uid 10001 --gid app --no-create-home app
ENV PATH=/app/.venv/bin:$PATH PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

FROM runtime AS api
COPY --from=builder --chown=app:app /app/.venv /app/.venv
COPY --chown=app:app services/api/alembic.ini /app/alembic.ini
USER app
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --start-period=20s --retries=5 \
  CMD ["python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=2).status == 200 else 1)"]
CMD ["sh", "-c", "alembic -c /app/alembic.ini upgrade head && exec uvicorn --factory syncbud_api.main:app --host 0.0.0.0 --port 8000 --proxy-headers --no-access-log"]

# ---- embedding and reranker models, baked in so workers never download at runtime ----
FROM builder AS models
ENV FASTEMBED_CACHE_PATH=/opt/models
RUN /app/.venv/bin/python -c "from fastembed import TextEmbedding; \
from fastembed.rerank.cross_encoder import TextCrossEncoder; \
TextEmbedding('BAAI/bge-small-en-v1.5', cache_dir='/opt/models'); \
TextCrossEncoder('Xenova/ms-marco-MiniLM-L-6-v2', cache_dir='/opt/models')"

FROM runtime AS worker
COPY --from=builder --chown=app:app /app/.venv /app/.venv
COPY --from=models --chown=app:app /opt/models /opt/models
# Models are local; LiteLLM must not fetch its price map (D-010).
ENV FASTEMBED_CACHE_PATH=/opt/models HF_HUB_OFFLINE=1 LITELLM_LOCAL_MODEL_COST_MAP=True
# Aim seeds pre-compiled nightly into the shared cache (ADR-009).
COPY --chown=app:app data/seeds /app/data/seeds
ENV SYNCBUD_AIM_SEEDS=/app/data/seeds/aim_seeds.yaml
USER app
HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=5 \
  CMD ["arq", "--check", "syncbud_worker.main.WorkerSettings"]
CMD ["arq", "syncbud_worker.main.WorkerSettings"]

# ---- nsjail, built from source at a pinned tag ----
FROM ${DEBIAN_IMAGE} AS nsjail-build
ARG NSJAIL_REF
RUN apt-get update && apt-get install -y --no-install-recommends \
      autoconf bison flex gcc g++ git ca-certificates libprotobuf-dev libnl-route-3-dev \
      libtool make pkg-config protobuf-compiler \
    && rm -rf /var/lib/apt/lists/*
RUN git clone --depth 1 --branch "${NSJAIL_REF}" https://github.com/google/nsjail.git /src/nsjail \
    && make -C /src/nsjail -j"$(nproc)" \
    && strip /src/nsjail/nsjail

FROM runtime AS kernels
RUN apt-get update && apt-get install -y --no-install-recommends libprotobuf32t64 libnl-route-3-200 \
    && rm -rf /var/lib/apt/lists/*
COPY --from=nsjail-build /src/nsjail/nsjail /usr/local/bin/nsjail
COPY --from=builder --chown=app:app /app/.venv /app/.venv
USER app
EXPOSE 8001
HEALTHCHECK --interval=10s --timeout=3s --start-period=10s --retries=5 \
  CMD ["python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8001/healthz', timeout=2).status == 200 else 1)"]
CMD ["uvicorn", "--factory", "syncbud_kernels.main:app", "--host", "0.0.0.0", "--port", "8001", "--no-access-log"]
