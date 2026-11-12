# Milestone 3 decisions

One line each: decision; alternatives; why.

- Recall label = hint-0 cues only (`unaided` -> 1); alternatives: all cues, ordinal level; a cue that starts at hint 2 says nothing about unaided recall.
- A `recall_attempts.hint_level` row stores the level the cue *ended* at; alternative: start level; it matches the API's existing baseline logging. The simulator also keeps `start_hint_level` (parquet only).
- Never-cued memories use delta = 30 days; alternatives: time since upload, a separate model; the true last-review time is unknown to the system, a constant is honest and simple.
- Verified fact count = verified date, place and person facts; alternative: all verified facts; LLM-checked "detail" facts cannot be rebuilt from dataset files, so train/serve parity would break.
- Name resolution moved from the processor into `reminisce_common/names.py`; alternative: duplicate it; the feature builder must resolve "Ben" -> "Benjamin Marsh" exactly like the graph does.
- Simulated life period uses a fixed reference date (2026-01-01); alternative: today; keeps the dataset and its version ID reproducible.
- Simulator: one uniform draw per cue decides the recall level; alternative: independent draws per level; independent draws made misses unrealistically rare (1%).
- Simulator: each failed attempt lowers resonance (errorless learning); alternative: no effect; without it, starting at a higher hint can never help, which is not how the idea works in care practice.
- Policy evaluation adds `adaptive_select` (adaptive memory choice, always hint 0); alternative: report only the spec's policy; the spec's credit scale caps credit at the start level, so the ablation separates "which memory" from "which start level".
- Policy evaluation uses validation + test families (14 held-out people), seeds 101-110; alternative: test only (7 people); the model never trained on either, and 7 people give very wide CIs.
- Bootstrap over (family, seed) units, percentile CI, 2,000 resamples; alternative: cluster bootstrap by family; simpler to explain. Units from the same family are not independent, so CIs are somewhat optimistic (stated in the limits).
- E3 uses grid sweeps (<= 12 runs per family), as W&B sweeps when online; alternative: Bayesian; grids are reproducible and small enough to run fully.
- E2 also runs logistic regression next to HLR; alternative: HLR only; it answers the TF's connectivity question for the model we may actually deploy.
- Evaluation code lives in `src/model-training/trainer/evaluate.py` (not a top-level `evaluate.py`); it is part of the trainer package so the pipeline image can import it.
- recall-service loads models through the trainer's own `load_model` (model-deploy depends on model-training as a path dependency); alternatives: copy the load code into model-deploy or `reminisce_common`; one copy of every family's save/load format, at the cost of a larger image (1.66 GB with LightGBM, scipy, pandas, wandb).
- The API's adaptive start level is set by `ADAPTIVE_START_LEVELS=spec|zero`, default `spec` (start level from p, as the spec says); alternative: default `zero`; E-results show `spec` loses on the session score while `zero` (the `adaptive_select` ablation) wins slightly, so both are one setting apart and the default follows the spec.
- A small release copy of the selected model is committed at `models/release/recall/` and is recall-service's default `MODEL_URI`; alternative: require `make train` first; a fresh clone (the grader) then runs adaptive sessions with no W&B, GCP or training step. W&B and the bucket remain the record of every trained model.
- When recall-service is down, slow (> `RECALL_TIMEOUT_S`, 2 s) or errors, the adaptive next-cue answers 200 from the baseline with `policy: baseline_fallback`; `/recall-predictions` returns 503; alternatives: 503 for both; a session in progress should not stop because the model is unavailable.
- api-service starts after recall-service has started but does not wait for it to be healthy; alternative: `service_healthy`; the fallback makes it optional, so a broken model never takes the app down.
- `PUBLIC_DEMO=true` refuses only uploads and duplicate decisions (403); alternative: block sessions too; the adaptive demo needs sessions, and they only touch synthetic families in the cloud.
- Request logs carry only the path, never query strings or bodies; alternative: full URL; search queries and notes are personal text.
- One image (`src/model-training/Dockerfile`) for the Vertex custom job and every pipeline step, simulator included; alternatives: one image per step, a separate simulator image; model-training already depends on the simulator, so one image is smaller to build, push and explain.
- Pipeline steps are container steps that each run one `trainer` subcommand; alternatives: KFP Python-function components, google-cloud-pipeline-components; no ML code lives in the pipeline, and `make pipeline-local` runs the exact same commands.
- Step outputs are passed as file paths (Vertex mounts the bucket at /gcs/); alternative: gs:// URIs between steps; the trainer stays plain-file code and needs no pipeline-specific I/O.
- The pipeline's image and W&B settings are fixed when it is compiled; the committed `pipeline.yaml` is compiled without GCP settings (W&B offline); alternatives: pipeline parameters; KFP cannot set env vars from parameters, and a deterministic committed spec lets CI check it is current.
- The W&B key reaches Vertex as a Secret Manager resource name (`WANDB_API_KEY_SECRET`); the trainer reads the secret itself at startup; alternative: plain env var in job.yaml; the key never appears in a committed file, the job spec or the console.
- Model registry = W&B model artifact aliases (`candidate`, `production`) plus `gs://<bucket>/models/recall/<version>/` and a `production.json` pointer for recall-service; alternatives: Vertex AI Model Registry only; our model format is served by our own service, and `gcloud ai models upload` is documented if the TF meant Vertex.
- The register step promotes to `production` only if the model beats the per-memory baseline on validation AUC and has validation ECE <= 0.05 (the selection rule's gate); otherwise `candidate` with the reason.
- `make pipeline-local` without the DVC-tracked v2 set generates 24 template families in mock mode (`configs/synthetic/local.yaml`) into its own output folder; alternative: seed families only; the 3 seed families (one per forgetting rule) cannot be split into train/val/test by family.
- CPU only (e2-standard-4 for the job; 4 CPU / 16 GB per pipeline step); multi-GPU is not applicable: logistic regression on ~40,000 rows x 17 features trains in seconds, and no model family uses a GPU.
