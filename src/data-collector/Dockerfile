# data-collector: one-shot job that validates and registers family data.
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
WORKDIR /app/data-collector
COPY data-collector/pyproject.toml data-collector/uv.lock ./
RUN uv sync --frozen --no-default-groups --no-install-project

COPY data-collector/main.py data-collector/loaders.py data-collector/register.py \
     data-collector/versioning.py ./

RUN useradd --create-home --uid 1000 app
USER app

CMD ["python", "main.py"]
