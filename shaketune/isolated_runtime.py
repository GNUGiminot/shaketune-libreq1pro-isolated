# Среда анализатора отделена от Klipper; здесь только стандартная библиотека.
"""Standard-library helpers shared by the host and writer relay."""
import os
from pathlib import Path

def analysis_python(project):
    project = Path(project)
    candidate = project / ('.venv/Scripts/python.exe' if os.name == 'nt' else '.venv/bin/python')
    if not candidate.is_file():
        raise FileNotFoundError('Isolated Python missing; run offline install.sh')
    return candidate

def analysis_environment():
    env = dict(os.environ, PYTHONNOUSERSITE='1', MPLBACKEND='Agg')
    for key in ('PYTHONPATH', 'PYTHONHOME'):
        env.pop(key, None)
    return env
