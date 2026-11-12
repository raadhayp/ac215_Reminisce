# data-processor: runs the startup batch, then serves POST /process/{id}.
# Build context is ./src so the shared package (src/common) can be installed.
FROM python:3.12-slim-bookworm@sha256:935c3c5b12357a7e10caa9c1e6ca5692344d97cf229832ef584be2cec9fc03df

COPY --from=ghcr.io/astral-sh/uv:0.13.4@sha256:9f130421e930bfbdc563c00740466603f8723158e90297d07957c2294640262b /uv /uvx /bin/

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_NO_CACHE=1 \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH" \
    PYTHONUNBUFFERED=1

COPY common /app/common
WORKDIR /app/data-processor
COPY data-processor/pyproject.toml data-processor/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

# Download the embedding model at build time so the container needs no network at runtime.
ENV FASTEMBED_CACHE_PATH=/opt/fastembed
ARG EMBEDDING_MODEL=BAAI/bge-small-en-v1.5
RUN python -c "from fastembed import TextEmbedding; TextEmbedding('${EMBEDDING_MODEL}', cache_dir='/opt/fastembed')" \
    && chmod -R a+rX /opt/fastembed

COPY data-processor/*.py ./
COPY data-processor/steps ./steps

RUN useradd --create-home --uid 1000 app
USER app

# PROCESSOR_MODE=batch (the Cloud Run Job) processes pending items and exits; the default
# ("serve") runs the same batch at startup and then serves POST /process/{id}.
CMD ["sh", "-c", "if [ \"${PROCESSOR_MODE:-serve}\" = batch ]; then exec python batch.py; else exec uvicorn main:app --host 0.0.0.0 --port ${PROCESSOR_PORT}; fi"]
