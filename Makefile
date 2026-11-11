# Reminisce: one-command entry points. Run `make help` for the list.

SHELL := /bin/bash
SERVICES := common data-collector data-processor api-service
RUFF := uvx ruff@0.17.1
DVC := uvx --from 'dvc[gs]==3.67.1' dvc
GIT_COMMIT ?= $(shell git rev-parse --short HEAD 2>/dev/null || echo unknown)
export GIT_COMMIT

# Host ports for tests and scripts: the value in .env, else the .env.example default.
env_or = $(or $(shell grep -E '^$(1)=' .env 2>/dev/null | cut -d= -f2),$(2))
PG_HOST_PORT := $(call env_or,POSTGRES_HOST_PORT,5433)
API_HOST_PORT := $(call env_or,API_PORT,8000)
PROC_HOST_PORT := $(call env_or,PROCESSOR_PORT,8100)

# Recipe prefixes: export .env into the shell; stop DVC targets cleanly without credentials.
LOAD_ENV := set -a; [ -f .env ] && source .env; set +a
REQUIRE_GCS := $(LOAD_ENV); if [ -z "$$GCS_BUCKET" ] || [ ! -f "$$GOOGLE_APPLICATION_CREDENTIALS" ]; then \
  echo "skipping: set GCS_BUCKET and GOOGLE_APPLICATION_CREDENTIALS (a key file outside the repo) in .env"; \
  exit 0; fi

.PHONY: help setup run down clean logs test lint lock demo export-sample warm-cache \
        synthetic-media data-pull data-push

help:  ## Show available targets
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-16s %s\n", $$1, $$2}'

setup:  ## Create .env from .env.example, check tools, configure the DVC remote
	@[ -f .env ] && echo ".env already exists (left unchanged)" || (cp .env.example .env && echo "created .env from .env.example")
	@for t in docker uv git; do command -v $$t >/dev/null && echo "ok: $$t" || echo "MISSING: $$t (required)"; done
	@command -v node >/dev/null && echo "ok: node (only needed for frontend dev outside Docker)" || echo "note: node not found (only needed for frontend dev outside Docker)"
	@docker compose version >/dev/null 2>&1 && echo "ok: docker compose" || echo "MISSING: docker compose v2"
	@$(LOAD_ENV); \
	if [ -n "$$GCS_BUCKET" ]; then \
	  $(DVC) remote add --local --default --force gcs "gs://$$GCS_BUCKET/dvc" && \
	  { [ -z "$$GCP_PROJECT" ] || $(DVC) remote modify --local gcs projectname "$$GCP_PROJECT"; } && \
	  echo "DVC remote (in .dvc/config.local, not committed) -> gs://$$GCS_BUCKET/dvc"; \
	else echo "note: GCS_BUCKET is empty, DVC remote not configured (fine for the synthetic-only run)"; fi

run:  ## Build and start everything (ingest synthetic data, then serve the app on :3000)
	docker compose up --build

down:  ## Stop all services
	docker compose down

clean:  ## Stop all services and delete the database volume
	docker compose down -v --remove-orphans

logs:  ## Follow logs from all services
	docker compose logs -f

test:  ## Run pytest for every Python service (models mocked; starts Postgres in Docker)
	docker compose up -d --wait postgres
	@set -e; for s in $(SERVICES); do \
	  echo "=== $$s ==="; \
	  REQUIRE_DB=1 POSTGRES_PORT=$(PG_HOST_PORT) uv run --directory src/$$s --frozen pytest; \
	done

lint:  ## Ruff for Python, ESLint for the frontend
	$(RUFF) check .
	$(RUFF) format --check .
	@if [ -d src/frontend/node_modules ]; then cd src/frontend && npm run lint; \
	else echo "skipping ESLint (run 'cd src/frontend && npm ci' first)"; fi

lock:  ## Re-resolve every uv.lock after editing a pyproject.toml
	@for s in $(SERVICES); do (cd src/$$s && uv lock) || exit 1; done

demo:  ## Run one retrieval query per family against the running API
	API_URL=http://localhost:$(API_HOST_PORT) uv run --script scripts/retrieval_demo.py

export-sample:  ## Export one processed photo + voice note to docs/examples/sample_ingestion/
	uv run --script scripts/export_sample.py

warm-cache:  ## Re-ingest with real models (needs OPENAI_API_KEY) to record responses for mock mode
	@[ -n "$${OPENAI_API_KEY:-}" ] || { $(LOAD_ENV); [ -n "$${OPENAI_API_KEY:-}" ]; } || \
	  { echo "OPENAI_API_KEY is not set (in .env or your shell); nothing to do."; exit 1; }
	docker compose down -v --remove-orphans
	MOCK_MODELS=false docker compose up --build -d data-processor
	PROCESSOR_URL=http://localhost:$(PROC_HOST_PORT) uv run --script scripts/wait_for_batch.py
	docker compose down
	@echo "Recorded responses are in data/cache/. 'make clean && make run' now replays them in mock mode."

synthetic-media:  ## Generate synthetic photos + voice notes with OpenAI (needs OPENAI_API_KEY)
	uv run --script scripts/generate_synthetic_media.py

data-pull:  ## dvc pull every DVC-tracked dataset (real + generated) from GCS; skips without credentials
	@$(REQUIRE_GCS); $(DVC) pull

data-push:  ## dvc push every DVC-tracked dataset (real + generated) to GCS; skips without credentials
	@$(REQUIRE_GCS); $(DVC) push
