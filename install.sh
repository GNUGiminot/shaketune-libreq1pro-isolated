#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "$0")" && pwd)"
[ "$(uname -m)" = aarch64 ] || { echo 'Offline runtime targets Linux aarch64 / Python 3.13' >&2; exit 1; }
python3 -c 'import sys; assert sys.version_info[:2] == (3,13)'
python3 "$ROOT/verify_offline.py"
[ -x "$ROOT/.venv/bin/python" ] || python3 -m venv "$ROOT/.venv"
"$ROOT/.venv/bin/python" -m pip install --no-index --find-links "$ROOT/offline/linux-aarch64-cp313" -r "$ROOT/requirements-frozen.txt"
"$ROOT/.venv/bin/python" -m pip check
# Do not link/activate modules, edit existing configs or restart services while printing.
echo 'Offline isolated environment ready. No system or Klipper environment was changed.'
echo 'After printing, follow README activation steps; no calibration was started.'
