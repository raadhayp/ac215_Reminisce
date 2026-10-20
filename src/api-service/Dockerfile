# api-service: FastAPI gateway for the frontend.
# Build context is ./src so the shared package (src/common) can be installed.
FROM python:3.12-slim-bookworm

COPY --from=ghcr.io/astral-sh/uv:0.13.4 /uv /uvx /bin/

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH" \
    PYTHONUNBUFFERED=1

COPY common /app/common
WORKDIR /app/api-service
COPY api-service/pyproject.toml api-service/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

# Download the embedding model at build time so the container needs no network at runtime.
ENV FASTEMBED_CACHE_PATH=/opt/fastembed
ARG EMBEDDING_MODEL=BAAI/bge-small-en-v1.5
RUN python -c "from fastembed import TextEmbedding; TextEmbedding('${EMBEDDING_MODEL}', cache_dir='/opt/fastembed')" \
    && chmod -R a+rX /opt/fastembed

COPY api-service/*.py ./

RUN useradd --create-home --uid 1000 app
USER app

CMD ["sh", "-c", "uvicorn main:app --host 0.0.0.0 --port ${API_PORT}"]
