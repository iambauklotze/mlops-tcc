#!/usr/bin/env bash
# Retraining cycle (P-18 section 9): run on the notebook, where MLflow lives.
#
# 1. pull the latest raw data from the server (read-only, checksums verified);
# 2. rebuild the treated layer;
# 3. retrain with walk-forward; champion/challenger decides per port whether a new
#    method replaces the served one (scripts/planb_train.py);
# 4. with --deploy, copy the new champion to the server. The hourly job picks it up
#    on its next run; the API and the collector are not restarted.
#
# Usage: scripts/retrain.sh [--deploy] [ssh_host]
set -euo pipefail

DEPLOY=0
if [ "${1:-}" = "--deploy" ]; then DEPLOY=1; shift; fi
HOST="${1:-mlops-tcc}"
cd "$(dirname "$0")/.."

scripts/sync_data.sh "$HOST"
uv run python -m ingest.normalize
uv run python -m scripts.planb_train

if [ "$DEPLOY" -eq 1 ]; then
  rsync -a --delete data/models/champion/ "$HOST:mlops-tcc/data/models/champion/"
  echo "champion deployed to $HOST; next hourly run uses it"
else
  echo "dry run: champion updated locally only (use --deploy to publish)"
fi
