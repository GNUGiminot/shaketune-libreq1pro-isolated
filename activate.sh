#!/usr/bin/env bash
# Link only when idle; never edit printer.cfg or restart Klipper automatically.
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "$0")" && pwd)"
python3 - "$ROOT" <<'PY'
import json,pathlib,urllib.request,sys
r=pathlib.Path(sys.argv[1]).resolve();s=json.load(urllib.request.urlopen('http://127.0.0.1:7125/printer/objects/query?webhooks&print_stats&pause_resume'))['result']['status']
if s['webhooks']['state']!='ready' or s['print_stats']['state'] in ('printing','paused') or s['pause_resume']['is_paused']:raise SystemExit('Activation refused: finish/cancel the print first. Nothing changed.')
if not (r/'.venv/bin/python').is_file():raise SystemExit('Run install.sh first')
links={pathlib.Path.home()/'klipper/klippy/extras/shaketune':r/'shaketune',pathlib.Path.home()/'printer_data/config/shaketune-isolated.cfg':r/'shaketune-isolated.cfg'}
for dst,src in links.items():
 if dst.exists() or dst.is_symlink():
  if dst.is_symlink() and dst.resolve()==src.resolve():continue
  raise SystemExit('Existing foreign path preserved: '+str(dst))
for dst,src in links.items():
 if not dst.is_symlink():dst.symlink_to(src,target_is_directory=src.is_dir())
print('Links created. Add [include shaketune-isolated.cfg] to printer.cfg once, then RESTART while idle. No test was run.')
PY
