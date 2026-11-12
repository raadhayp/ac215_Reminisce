# model-training: the trainer CLI (and the session simulator it depends on), one image for the
# Vertex AI custom job and every Vertex AI pipeline step. CPU only.
# Build context is ./src so the shared package (src/common) and the simulator can be installed.
# No data and no ground truth are copied in: steps read them from GCS (or a local path).
FROM python:3.12-slim-bookworm@sha256:935c3c5b12357a7e10caa9c1e6ca5692344d97cf229832ef584be2cec9fc03df

COPY --from=ghcr.io/astral-sh/uv:0.13.4@sha256:9f130421e930bfbdc563c00740466603f8723158e90297d07957c2294640262b /uv /uvx /bin/

# LightGBM needs the OpenMP runtime.
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_NO_CACHE=1 \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    MPLCONFIGDIR=/tmp/matplotlib \
    WANDB_DIR=/tmp

COPY common /app/common
COPY session-simulator /app/session-simulator
WORKDIR /app/model-training
COPY model-training/pyproject.toml model-training/uv.lock model-training/README.md ./
RUN uv sync --frozen --no-dev --no-install-project
COPY model-training/trainer ./trainer
COPY model-training/configs ./configs
RUN uv sync --frozen --no-dev

ARG GIT_COMMIT=unknown
ENV GIT_COMMIT=${GIT_COMMIT}

RUN useradd --create-home --uid 1000 app
USER app

ENTRYPOINT ["python", "-m", "trainer"]
CMD ["--help"]
