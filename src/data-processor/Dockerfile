# data-processor: batch on startup, then a small FastAPI service.
# Build context is ./src so the shared package is available.
FROM python:3.12-slim-bookworm

COPY --from=ghcr.io/astral-sh/uv:0.13.4 /uv /uvx /bin/

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    FASTEMBED_CACHE_PATH=/opt/fastembed

COPY common /app/common
WORKDIR /app/data-processor
COPY data-processor/pyproject.toml data-processor/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

# Download the embedding model at build time so the container needs no network at runtime.
ARG EMBEDDING_MODEL=BAAI/bge-small-en-v1.5
RUN python -c "from fastembed import TextEmbedding; TextEmbedding('${EMBEDDING_MODEL}', cache_dir='/opt/fastembed')"

COPY data-processor/*.py ./
COPY data-processor/steps ./steps

RUN useradd --create-home --uid 1000 app && chmod -R a+rX /opt/fastembed
USER app

CMD ["sh", "-c", "uvicorn main:app --host 0.0.0.0 --port ${PROCESSOR_PORT}"]
