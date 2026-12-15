# Reminisce: one-command entry points. Run `make help` for the list.

SHELL := /bin/bash
SERVICES := common data-collector data-processor api-service synthetic-generator session-simulator model-training model-deploy ml-workflow
RUFF := uvx ruff@0.17.1
DVC := uvx --from 'dvc[gs]==3.67.1' dvc
GIT_COMMIT ?= $(shell git rev-parse --short HEAD 2>/dev/null || echo unknown)
export GIT_COMMIT

# Host ports for tests and scripts: the value in .env, else the default (keep in sync with
# .env.example).
env_or = $(or $(shell grep -E '^$(1)=' .env 2>/dev/null | cut -d= -f2),$(2))
PG_HOST_PORT := $(call env_or,POSTGRES_HOST_PORT,5433)
API_HOST_PORT := $(call env_or,API_PORT,8000)
PROC_HOST_PORT := $(call env_or,PROCESSOR_PORT,8100)
FRONT_HOST_PORT := $(call env_or,FRONTEND_PORT,3000)

# Synthetic generator: CONFIG picks the dataset; its `dataset:` name picks the folders.
CONFIG ?= configs/synthetic/v2.yaml
DATASET = $(shell awk '/^dataset:/ {print $$2}' $(CONFIG))
GEN := uv run --project src/synthetic-generator --frozen generator
GEN_PATHS = --config $(CONFIG) --out data/synthetic/generated/$(DATASET) \
  --truth-out data/ground_truth/generated/$(DATASET) --cache-dir data/cache/generated/generator
GENERATED_DIRS := data/synthetic/generated data/ground_truth/generated data/cache/generated

# Recipe prefixes: export .env into the shell; stop DVC targets cleanly without credentials.
LOAD_ENV := set -a; [ -f .env ] && source .env; set +a
# The generator runs on the host: defaults from .env.example, overridden by .env.
LOAD_GEN_ENV := set -a; source .env.example; [ -f .env ] && source .env; set +a
REQUIRE_GCS := $(LOAD_ENV); if [ -z "$$GCS_BUCKET" ] || [ ! -f "$$GOOGLE_APPLICATION_CREDENTIALS" ]; then \
  echo "skipping: set GCS_BUCKET and GOOGLE_APPLICATION_CREDENTIALS (a key file outside the repo) in .env"; \
  exit 0; fi

.PHONY: help setup run down clean logs test lint lock demo demo-reset export-sample warm-cache \
	test-frontend test-e2e test-system cicd-setup synth-estimate e3-vertex \
        synthetic-media synth synth-validate synth-push e2e-generated repro-check calibrate \
        intake data-pull data-push simulate simulate-to-db feature-parity train experiments \
        experiments-report gcp-bootstrap gcp-db deploy smoke-cloud cloud-pause cloud-resume \
        cloud-teardown train-iam train-image train-vertex pipeline-compile pipeline-run \
        pipeline-local gcp-monitoring demo-warm demo-cold hooks qr k8s-setup k8s-preview k8s-up k8s-status \
        k8s-scale-demo k8s-smoke k8s-down

help:  ## Show available targets
	@grep -E '^[a-z0-9-]+:.*##' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-16s %s\n", $$1, $$2}'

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

test:  ## Run pytest for every Python service and the Pulumi program (models mocked; Postgres in Docker)
	docker compose up -d --wait postgres
	@set -e; for s in $(SERVICES) deployment/pulumi; do \
	  echo "=== $$s ==="; \
	  REQUIRE_DB=1 POSTGRES_PORT=$(PG_HOST_PORT) uv run --directory src/$$s --frozen pytest; \
	done


test-frontend:  ## Frontend unit tests (Vitest + Testing Library) with coverage
	cd src/frontend && { [ -d node_modules ] || npm ci; } && npx vitest run --coverage

test-e2e:  ## Browser tests (Playwright: desktop + phone, axe) against the running app (make run first)
	cd src/frontend && { [ -d node_modules ] || npm ci; } && npx playwright install chromium && \
	  E2E_BASE_URL=http://localhost:$(FRONT_HOST_PORT) npx playwright test

test-system:  ## HTTP system tests against the running API (make run first)
	SYSTEM_BASE_URL=http://localhost:$(API_HOST_PORT) uv run --project src/api-service --frozen \
	  pytest -o addopts= tests/system

lint:  ## Ruff for Python, ESLint for the frontend, relative links in the docs
	$(RUFF) check .
	$(RUFF) format --check .
	python3 scripts/check_links.py
	@if [ -d src/frontend/node_modules ]; then cd src/frontend && npm run lint; \
	else echo "skipping ESLint (run 'cd src/frontend && npm ci' first)"; fi

hooks:  ## Install the git pre-commit hooks (ruff, ESLint, unit tests of touched services)
	uvx pre-commit@4.7.0 install

lock:  ## Re-resolve every uv.lock after editing a pyproject.toml
	@for s in $(SERVICES) deployment/pulumi; do (cd src/$$s && uv lock) || exit 1; done

demo:  ## Run one retrieval query per family against the running API
	API_URL=http://localhost:$(API_HOST_PORT) uv run --script scripts/retrieval_demo.py

# One transaction around scripts/demo_reset.sql: ROLLBACK (dry run) unless CONFIRM=1. Then the
# collector (seed set only, no real data) and one processor batch re-ingest the seed families.
demo-reset:  ## Reset seed families to a fresh ingest, drop test accounts [FAMILY=fam-okafor] (dry run; CONFIRM=1 applies)
	@[[ "$(FAMILY)" =~ ^[a-z0-9,-]*$$ ]] || { echo "FAMILY takes family ids, e.g. fam-okafor or fam-okafor,fam-russo"; exit 1; }
	@{ echo "BEGIN; SET LOCAL demo_reset.families = '$(FAMILY)';"; cat scripts/demo_reset.sql; \
	  echo "$(if $(CONFIRM),COMMIT,ROLLBACK);"; } | docker compose exec -T postgres \
	  sh -c 'psql -X -q -v ON_ERROR_STOP=1 -U "$$POSTGRES_USER" -d "$$POSTGRES_DB"'
	@$(if $(CONFIRM),,echo "Dry run: nothing changed. Run again with CONFIRM=1 to apply."; exit 0;) \
	docker compose run --rm --no-deps -e SYNTHETIC_SETS=seed -e REAL_DIR=/nonexistent data-collector && \
	docker compose run --rm --no-deps -e PROCESSOR_MODE=batch data-processor && \
	echo "Done: seed families re-ingested. Reload the browser."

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

synthetic-media:  ## Missing photos + voice notes for the 3 seed families (real models need MOCK_MODELS=false)
	@$(LOAD_GEN_ENV); $(GEN) media --out data/synthetic --config configs/synthetic/v2.yaml $(if $(YES),--yes)

synth:  ## Generate a dataset: make synth CONFIG=configs/synthetic/ci.yaml [YES=1 to spend above the limit]
	@$(LOAD_GEN_ENV); $(GEN) run $(GEN_PATHS) $(if $(YES),--yes)

synth-validate:  ## Re-run every check on a generated dataset and rewrite its report
	@$(LOAD_GEN_ENV); $(GEN) validate $(GEN_PATHS)

synth-push:  ## dvc add + dvc push the generated data, then print the git commands to record it
	@$(REQUIRE_GCS); mkdir -p $(GENERATED_DIRS) && \
	$(DVC) add $(GENERATED_DIRS) && $(DVC) push && \
	UPLOAD_ONLY=1 bash src/ml-workflow/run_vertex.sh && \
	echo "" && echo "Now record the pointers in git (on main this starts the retrain workflow):" && \
	echo "  git add $(addsuffix .dvc,$(GENERATED_DIRS))   # the folders are already in .gitignore" && \
	echo "  git commit -m 'Add generated dataset $(DATASET)'" && \
	echo "  git tag data-vN   # next free number; data-vN.M if only reports/logs changed"

e2e-generated:  ## Generate the ci dataset, ingest it with the seed set, check the API serves it
	$(MAKE) synth CONFIG=configs/synthetic/ci.yaml
	SYNTHETIC_SETS=seed,generated docker compose up --build -d --wait api-service
	API_URL=http://localhost:$(API_HOST_PORT) uv run --script scripts/check_generated_ingest.py
	$(MAKE) feature-parity

repro-check:  ## Ingest the seed set twice; fail on drift (ARGS=--update-baseline after a template change)
	uv run --script scripts/repro_check.py $(ARGS)

calibrate:  ## Event-match threshold on a generated dataset's labeled pairs: make calibrate DATASET=v2
	uv run --project src/data-processor --frozen python scripts/calibrate_threshold.py \
	  --dataset data/synthetic/generated/$(DATASET)

intake:  ## Add real memories with consent: make intake ARGS="status" (see docs/real_data_protocol.md)
	@DVC_CMD="$(DVC)" uv run --project src/data-collector --frozen python src/data-collector/intake.py $(ARGS)

data-pull:  ## dvc pull every DVC-tracked dataset (real + generated) from GCS; skips without credentials
	@$(REQUIRE_GCS); $(DVC) pull

data-push:  ## dvc push every DVC-tracked dataset (real + generated) to GCS, record the training inputs
	@$(REQUIRE_GCS); $(DVC) push && UPLOAD_ONLY=1 bash src/ml-workflow/run_vertex.sh

# Simulated sessions and the recall model

SIM := uv run --project src/session-simulator --frozen simulator
SIM_DIR ?= data/simulated/current

synth-estimate:  ## Cost estimate for a generator config, no API calls: make synth-estimate CONFIG=configs/synthetic/v3.yaml
	@$(LOAD_GEN_ENV); $(GEN) estimate --config $(CONFIG) --out data/synthetic/generated/$(DATASET)

e3-vertex:  ## E3 tuning sweeps as parallel Vertex AI custom jobs (needs SIM_DIR and RESULTS_DIR on GCS)
	@$(LOAD_ENV); bash src/model-training/vertex/e3_vertex.sh

simulate:  ## Simulate sessions for every seed + generated family [GENERATED=v2,v3] (ground truth is read here only)
	$(SIM) dataset --out $(SIM_DIR) $(if $(GENERATED),--generated $(GENERATED))

simulate-to-db:  ## Baseline session history for the seed families in local Postgres (after make run)
	@$(LOAD_GEN_ENV); POSTGRES_HOST=localhost POSTGRES_PORT=$(PG_HOST_PORT) $(SIM) to-db

feature-parity:  ## Recall-model features from files vs. from the graph agree (needs the seed set ingested)
	uv run --project src/common --frozen python scripts/feature_parity.py

TRAINER := uv run --project src/model-training --frozen python -m trainer
MODEL ?= recall
MODEL_DIR ?= models/recall/local

train:  ## Train one model: make train [MODEL=recall|hlr|logistic] (W&B online if WANDB_API_KEY is set)
	@[ -f $(SIM_DIR)/manifest.json ] || $(MAKE) simulate
	@$(LOAD_ENV); $(TRAINER) train --data $(SIM_DIR) \
	  --config src/model-training/configs/$(MODEL).yaml --out $(MODEL_DIR)

experiments:  ## Run E1-E5, model selection, the one test evaluation and the policy comparison
	@[ -f $(SIM_DIR)/manifest.json ] || $(MAKE) simulate
	@$(LOAD_ENV); $(TRAINER) experiments --data $(SIM_DIR) --model-out models/recall/selected \
	  $(if $(STEPS),--steps $(STEPS)) \
	  $(if $(RESULTS),--results-dir $(RESULTS) --figures-dir docs/examples/figures/$(notdir $(RESULTS)))
	$(MAKE) experiments-report

experiments-report:  ## Regenerate docs/examples/experiments.md from the saved results
	$(TRAINER) report

# Google Cloud deployment (src/deployment/; settings in .env + src/deployment/config.env)
GCP_SCRIPTS := bash src/deployment/scripts

gcp-bootstrap:  ## One-time GCP setup: APIs, Artifact Registry, service accounts, secrets
	$(GCP_SCRIPTS)/bootstrap.sh

gcp-db:  ## Cloud SQL Postgres 17 + pgvector, then the schema (Cloud Run Job db-init)
	$(GCP_SCRIPTS)/db.sh

deploy:  ## Build, push, upload synthetic data, deploy Cloud Run services + jobs: [STEP=build|data|migrate|services|jobs|ingest]
	$(GCP_SCRIPTS)/deploy.sh $(or $(STEP),all)

smoke-cloud:  ## curl the deployed recall-service and api-service and print the responses
	$(GCP_SCRIPTS)/smoke.sh

cloud-pause:  ## Stop Cloud SQL (Cloud Run already scales to zero)
	$(GCP_SCRIPTS)/pause.sh pause

cloud-resume:  ## Start Cloud SQL again
	$(GCP_SCRIPTS)/pause.sh resume

cloud-teardown:  ## Delete every cloud resource except the bucket (asks first)
	$(GCP_SCRIPTS)/teardown.sh

# Vertex AI: training job and pipeline (src/model-training/vertex, src/ml-workflow)

train-iam:  ## One-time: Artifact Registry repo, reminisce-train service account, wandb-api-key secret
	@$(LOAD_ENV); bash src/deployment/iam_train.sh

train-image:  ## Build the model-training image (linux/amd64) and push it to Artifact Registry
	@$(LOAD_ENV); bash src/model-training/vertex/push_image.sh

train-vertex:  ## Vertex AI custom training job (CPU, W&B online via Secret Manager)
	@$(LOAD_ENV); bash src/model-training/vertex/train_vertex.sh

pipeline-compile:  ## Compile the Vertex AI pipeline to src/ml-workflow/pipeline.yaml (no GCP settings)
	env -u GCP_PROJECT -u TRAINER_IMAGE -u WANDB_ENTITY -u WANDB_BASE_URL \
	  uv run --project src/ml-workflow --frozen python src/ml-workflow/run.py compile

pipeline-run:  ## Submit simulate -> featurize -> train -> evaluate -> register to Vertex AI Pipelines
	@$(LOAD_ENV); bash src/ml-workflow/run_vertex.sh

pipeline-local:  ## The same five pipeline steps locally: no GCP, no key, W&B offline
	bash src/ml-workflow/run_local.sh

# Cloud Run monitoring and the demo's warm/cold switch (src/deployment/scripts)

gcp-monitoring:  ## Log-based metrics, the Cloud Monitoring dashboard and the 5xx alert
	$(GCP_SCRIPTS)/monitoring.sh

demo-warm:  ## Keep 1 instance of frontend, api-service, recall-service running (~$1.40/day)
	$(GCP_SCRIPTS)/demo.sh warm

demo-cold:  ## Let those services scale back to zero
	$(GCP_SCRIPTS)/demo.sh cold

cicd-setup:  ## One-time: Workload Identity Federation + reminisce-deploy SA for CD [ARGS=--set-gh-vars]
	$(GCP_SCRIPTS)/cicd.sh $(ARGS)

k8s-setup:  ## One-time GKE setup: APIs, node service account, Pulumi passphrase, CD roles
	$(GCP_SCRIPTS)/gke_setup.sh

k8s-preview:  ## pulumi preview: what k8s-up would change
	$(GCP_SCRIPTS)/k8s.sh preview

k8s-up:  ## pulumi up: GKE cluster, node pool and workloads at IMAGE_TAG (default: HEAD's images)
	$(GCP_SCRIPTS)/k8s.sh up

k8s-status:  ## Nodes, pods, services and the public URL on GKE
	$(GCP_SCRIPTS)/k8s.sh status

k8s-scale-demo:  ## Scale api-service up (autoscaler adds nodes) and back; log to docs/examples/ [REPLICAS=6]
	$(GCP_SCRIPTS)/k8s.sh scale-demo

k8s-smoke:  ## curl the GKE deployment through its public URL
	$(GCP_SCRIPTS)/k8s.sh smoke

qr:  ## QR code for the app (showcase) -> docs/screenshots/m5_qr.png [URL=..., default: the GKE HTTPS URL]
	@url="$${URL:-$$(bash src/deployment/scripts/k8s.sh url)}"; \
	uvx --from 'qrcode[pil]==8.2' qr "$$url" > docs/screenshots/m5_qr.png && echo "QR code for $$url -> docs/screenshots/m5_qr.png"

k8s-down:  ## pulumi destroy: delete the cluster and everything on it (asks first)
	$(GCP_SCRIPTS)/k8s.sh down
