#!/usr/bin/env bash
# pre-commit hook: run the unit tests of every Python service a commit touches.
#
#   scripts/precommit_tests.sh <staged files...>   (pre-commit passes them)
#
# Fast on purpose: no coverage, stop at the first failure, and the database tests skip when no
# Postgres is running (REQUIRE_DB is not set here; `make test` and CI set it and run them all).
set -euo pipefail
cd "$(dirname "$0")/.."

services=()
for f in "$@"; do
  case "$f" in
    src/deployment/pulumi/*) s=deployment/pulumi ;;
    src/*/*) s="${f#src/}"; s="${s%%/*}" ;;
    *) continue ;;
  esac
  [ -f "src/$s/pyproject.toml" ] || continue  # frontend, deployment scripts: no pytest
  [[ " ${services[*]-} " == *" $s "* ]] || services+=("$s")
done

for s in "${services[@]-}"; do
  [ -n "$s" ] || continue
  echo "== unit tests: $s"
  uv run --directory "src/$s" --frozen pytest -q -x --no-cov -p no:cacheprovider
done
