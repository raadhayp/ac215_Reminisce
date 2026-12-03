#!/usr/bin/env bash
# `make pipeline-local`: the pipeline's five steps as plain local commands. No GCP, no key,
# W&B offline. Same trainer subcommands the Vertex steps run.
#
# Simulator inputs: the repo's data/ folder when the DVC-tracked generated set (v2) is present.
# Without it (a grader with no bucket access), the 3 seed families are too few to split by
# family, so 24 more are generated from templates in mock mode (no API calls, no cost) into
# the output folder. LOCAL_INPUTS=mock forces this path.
set -euo pipefail
OUT="${PIPELINE_LOCAL_DIR:-data/simulated/pipeline-local}"
export WANDB_MODE=offline
TR=(uv run --project src/model-training --frozen python -m trainer)

INPUTS=data
GENERATED=v2
if [ "${LOCAL_INPUTS:-auto}" = mock ] || [ ! -d data/synthetic/generated/v2/families ]; then
  INPUTS="$OUT/inputs"
  GENERATED=local
  mkdir -p "$INPUTS/synthetic" "$INPUTS/ground_truth"
  rsync -a --include='*/' --include='family.json' --exclude='*' data/synthetic/families/ \
    "$INPUTS/synthetic/families/"
  cp data/ground_truth/fam-*.json "$INPUTS/ground_truth/"
  # Generator settings from .env.example only, then force mock mode (never the team's .env).
  (set -a; source .env.example; set +a; export MOCK_MODELS=true
   for step in plan write truth; do
     uv run --project src/synthetic-generator --frozen generator "$step" \
       --config configs/synthetic/local.yaml --out "$INPUTS/synthetic/generated/local" \
       --truth-out "$INPUTS/ground_truth/generated/local" --cache-dir "$OUT/generator-cache"
   done)
fi

echo "== simulate";  "${TR[@]}" simulate --inputs "$INPUTS" --out "$OUT/dataset" --generated "$GENERATED"
echo "== featurize"; "${TR[@]}" featurize --data "$OUT/dataset" --out "$OUT/features"
echo "== train";     "${TR[@]}" train --data "$OUT/features" --config src/model-training/configs/recall.yaml \
                       --out "$OUT/model" --alias candidate | tail -3
echo "== evaluate";  "${TR[@]}" evaluate --data "$OUT/features" --model "$OUT/model" --out "$OUT/evaluation" \
                       --models-root "$OUT/registry"
echo "== register";  "${TR[@]}" register --model "$OUT/model" --evaluation "$OUT/evaluation" \
                       --models-root "$OUT/registry"
echo "registry: $OUT/registry (production.json exists only if the gate passed)"
