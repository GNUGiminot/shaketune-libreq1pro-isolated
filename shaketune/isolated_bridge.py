# Изоляция LibreQ1Pro: измерительные команды сохраняют исходную логику.
# Вместо загрузки графических библиотек в Klipper передаём JSON отдельному Python.
# Таймаут и остановка относятся только к дочернему анализатору, не к Klipper.
# LibreQ1Pro adaptation: stdlib-only bridge to the isolated analysis interpreter.
# Existing ShakeTune measurement commands and motion algorithms are retained.
import json
import os
import subprocess
import time
import uuid
from pathlib import Path
from .shaketune_config import ShakeTuneConfig
from .helpers.console_output import ConsoleOutput


def encode(value):
    if isinstance(value, Path):
        return {'__path__': str(value)}
    if hasattr(value, '_asdict'):
        return {'__testparams__': {k: encode(v) for k, v in value._asdict().items()}}
    if hasattr(value, '_registers') and hasattr(value, '_config') and hasattr(value, 'name'):
        return {'__motor__': value.name, 'registers': encode(value._registers), 'config': encode(value._config)}
    if isinstance(value, dict):
        return {str(k): encode(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [encode(v) for v in value]
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    raise TypeError('Unsupported analysis parameter: ' + type(value).__name__)


class GraphProxy:
    def __init__(self, kind, config):
        self.kind, self.config = kind, config
        self.args, self.kwargs, self.output = [], {}, None

    def get_type(self):
        return self.kind

    def get_folder(self):
        return self.config.get_results_folder(self.kind)

    def configure(self, *args, **kwargs):
        self.args, self.kwargs = args, kwargs

    def define_output_target(self, path):
        path = Path(path)
        self.output = path.with_suffix('') if path.suffix else path


class GraphCreatorFactory:
    @staticmethod
    def create_graph_creator(kind, config):
        return GraphProxy(kind, config)


class ShakeTuneProcess:
    def __init__(self, st_config, reactor, graph_creator, timeout=600):
        self._config, self._reactor, self.graph_creator = st_config, reactor, graph_creator
        self._timeout = timeout or 600
        self._process = None
        self._log = None
        self._request = None

    def get_graph_creator(self):
        return self.graph_creator

    def get_st_config(self):
        return self._config

    def run(self, filenames):
        if self._process is not None and self._process.poll() is None:
            raise RuntimeError('ShakeTune analysis is already running')
        files = [filenames] if isinstance(filenames, Path) else filenames
        files = [Path(f) if Path(f).suffix in ('.csv', '.stdata') else Path(f).with_suffix('.stdata') for f in files]
        if not files or not all(f.is_file() for f in files):
            raise FileNotFoundError('Missing completed measurements')
        if self.graph_creator.output is None:
            raise ValueError('Missing output target')
        jobs = self._config.get_results_folder() / '_isolated_jobs'
        jobs.mkdir(parents=True, exist_ok=True)
        token = time.strftime('%Y%m%d_%H%M%S_') + uuid.uuid4().hex[:8]
        self._request = jobs / (token + '.json')
        payload = {'kind': self.graph_creator.kind, 'config': encode(vars(self._config)),
                   'args': encode(self.graph_creator.args), 'kwargs': encode(self.graph_creator.kwargs),
                   'output': str(self.graph_creator.output), 'files': [str(f) for f in files]}
        with open(self._request, 'x', encoding='utf-8') as f:
            os.chmod(self._request, 0o600)
            json.dump(payload, f, allow_nan=False)
        project = Path(__file__).resolve().parents[1]
        python = project / '.venv/bin/python'
        if not python.is_file():
            raise FileNotFoundError('Isolated Python missing; run offline install.sh')
        self._log = open(jobs / (token + '.log'), 'wb')
        env = dict(os.environ, PYTHONNOUSERSITE='1', MPLBACKEND='Agg')
        env.pop('PYTHONPATH', None)
        self._process = subprocess.Popen([str(python), str(project/'isolated_worker.py'), str(self._request)],
            cwd=project, env=env, stdout=self._log, stderr=subprocess.STDOUT, start_new_session=True)

    def wait_for_completion(self):
        if self._process is None:
            return
        end = self._reactor.monotonic() + self._timeout
        while self._process.poll() is None:
            if self._reactor.monotonic() >= end:
                self._process.kill()
                self._process.wait(timeout=5)
                self._log.close()
                raise TimeoutError('Only isolated ShakeTune worker stopped: timeout; Klipper remains running')
            self._reactor.pause(self._reactor.monotonic() + .05)
        code = self._process.returncode
        self._log.close()
        if code:
            raise RuntimeError('Isolated ShakeTune failed (exit %d); see %s' % (code, self._request.with_suffix('.log')))
        ConsoleOutput.print('Isolated ShakeTune analysis completed: ' + str(self.graph_creator.output))
