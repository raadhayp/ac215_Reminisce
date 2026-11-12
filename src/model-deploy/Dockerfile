# recall-service: serves the selected recall model (FastAPI).
# Build context is ./src: it needs the shared package and the trainer's model code. Only the
# model code is copied (not installed), so no training-only package is in this image.
FROM python:3.12-slim-bookworm@sha256:935c3c5b12357a7e10caa9c1e6ca5692344d97cf229832ef584be2cec9fc03df

COPY --from=ghcr.io/astral-sh/uv:0.13.4@sha256:9f130421e930bfbdc563c00740466603f8723158e90297d07957c2294640262b /uv /uvx /bin/

# LightGBM needs the OpenMP runtime.
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_NO_CACHE=1 \
    PATH="/opt/venv/bin:$PATH" \
    PYTHONPATH=/app/model-training \
    PYTHONUNBUFFERED=1

COPY common /app/common
COPY model-training/trainer/__init__.py model-training/trainer/io.py /app/model-training/trainer/
COPY model-training/trainer/models /app/model-training/trainer/models
WORKDIR /app/model-deploy
COPY model-deploy/pyproject.toml model-deploy/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY model-deploy/*.py ./

RUN useradd --create-home --uid 1000 app
USER app

CMD ["sh", "-c", "uvicorn main:app --host 0.0.0.0 --port ${RECALL_PORT}"]
