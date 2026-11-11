# synthetic-generator: CLI that generates, validates and labels synthetic datasets.
# Not part of `make run`; started with `docker compose --profile generate run ...`, and in
# Milestone 3 as the first step of the Vertex AI pipeline.
# Build context is ./src so the shared package (src/common) can be installed.
FROM python:3.12-slim-bookworm@sha256:935c3c5b12357a7e10caa9c1e6ca5692344d97cf229832ef584be2cec9fc03df

COPY --from=ghcr.io/astral-sh/uv:0.13.4@sha256:9f130421e930bfbdc563c00740466603f8723158e90297d07957c2294640262b /uv /uvx /bin/

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH" \
    PYTHONUNBUFFERED=1

COPY common /app/common
WORKDIR /app/synthetic-generator
COPY synthetic-generator/pyproject.toml synthetic-generator/uv.lock synthetic-generator/README.md ./
RUN uv sync --frozen --no-dev --no-install-project

# The near-duplicate check embeds text locally; download the model at build time.
ENV FASTEMBED_CACHE_PATH=/opt/fastembed
ARG EMBEDDING_MODEL=BAAI/bge-small-en-v1.5
RUN python -c "from fastembed import TextEmbedding; TextEmbedding('${EMBEDDING_MODEL}', cache_dir='/opt/fastembed')" \
    && chmod -R a+rX /opt/fastembed

COPY synthetic-generator/generator ./generator
RUN uv sync --frozen --no-dev

RUN useradd --create-home --uid 1000 app
USER app

ENTRYPOINT ["generator"]
CMD ["--help"]
