#!/usr/bin/env bash
# Offline analysis CLI only. Does not start calibration motions.
set -eu
ROOT="$(cd -- "$(dirname -- "$0")" && pwd)"
export PYTHONNOUSERSITE=1 MPLBACKEND=Agg SHAKETUNE_IN_CLI=1
unset PYTHONPATH PYTHONHOME
cd "$ROOT"
exec "$ROOT/.venv/bin/python" -m shaketune.cli "$@"
