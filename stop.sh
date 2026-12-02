#!/usr/bin/env bash
# Only stop this project's analysis subprocesses, not measurement compression or Klipper.
set -eu
ROOT="$(cd -- "$(dirname -- "$0")" && pwd)"
python3 - "$ROOT" <<'PY'
import os,pathlib,signal,sys
worker=str(pathlib.Path(sys.argv[1])/'isolated_worker.py')
for p in pathlib.Path('/proc').iterdir():
 if not p.name.isdigit():continue
 try:
  if p.stat().st_uid!=os.getuid():continue
  args=(p/'cmdline').read_bytes().split(bytes([0]))
  if worker.encode() in args and b'--writer' not in args:os.kill(int(p.name),signal.SIGTERM);print('Stopped own analysis worker',p.name)
 except (FileNotFoundError,PermissionError,ProcessLookupError):pass
PY
