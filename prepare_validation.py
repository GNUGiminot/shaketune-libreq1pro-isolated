#!/usr/bin/env python3
"""Create the Linux test venv entirely from shipped wheels; no ensurepip needed."""
import os,platform,subprocess,sys,venv
from pathlib import Path
from verify_offline import verify
root=Path(__file__).resolve().parent
if sys.version_info[:2] != (3,12) or sys.platform != 'linux' or platform.machine() != 'x86_64':
    raise SystemExit('Validation environment requires Linux x86_64 / CPython 3.12')
verify(root)
target=root/'.venv-validation-linux'
if not (target/'bin/python').is_file():venv.EnvBuilder(with_pip=False).create(target)
python=target/'bin/python';wheel=next((root/'offline/bootstrap').glob('pip-*.whl'))
cmd=[str(python),'-c',"import runpy,sys;sys.path.insert(0,sys.argv.pop(1));runpy.run_module('pip',run_name='__main__')",str(wheel)]
subprocess.run(cmd+['install','--no-index','--find-links',str(root/'offline/linux-x86_64-cp312-validation'),'-r',str(root/'requirements-frozen.txt')],check=True)
subprocess.run(cmd+['check'],check=True)
print('Offline validation environment ready:',python)
