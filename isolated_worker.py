# Анализ и сжатие запускаются только отдельным интерпретатором проекта.
# Штатный NumPy и конфиги принтера этот файл не изменяет.
#!/usr/bin/env python3
# Runs exclusively in this project's .venv; never imported by Klipper.
import json
import os
import sys
from pathlib import Path
os.environ['MPLBACKEND'] = 'Agg'
for key in ('OPENBLAS_NUM_THREADS', 'OMP_NUM_THREADS', 'MKL_NUM_THREADS'):
    os.environ[key] = '1'
os.environ.setdefault('MPLCONFIGDIR', str(Path(__file__).resolve().parent / '.cache/matplotlib'))
os.environ['SHAKETUNE_IN_CLI'] = '1'
try:
    os.nice(10)
except (AttributeError, OSError):
    pass


def decode(v):
    if isinstance(v, list):
        return [decode(x) for x in v]
    if isinstance(v, dict):
        if '__path__' in v:
            return Path(v['__path__'])
        if '__motor__' in v:
            from shaketune.helpers.motors_config_parser import Motor
            m = Motor(v['__motor__'])
            m._registers, m._config = decode(v['registers']), decode(v['config'])
            return m
        if '__testparams__' in v:
            from shaketune.helpers.resonance_test import testParams
            return testParams(**decode(v['__testparams__']))
        return {k: decode(x) for k, x in v.items()}
    return v


def writer(path):
    from zstandard import ZstdCompressor, FLUSH_FRAME
    with open(path, 'wb') as f:
        with ZstdCompressor(level=11).stream_writer(f, closefd=False) as compressed:
            for line in sys.stdin.buffer:
                json.loads(line)  # validate each complete measurement before storage
                compressed.write(line)
            compressed.flush(FLUSH_FRAME)
        f.flush()
        os.fsync(f.fileno())


def analyze(request):
    from shaketune.graph_creators import GraphCreatorFactory
    from shaketune.helpers.accelerometer import MeasurementsManager
    from shaketune.shaketune_config import ShakeTuneConfig
    data = json.loads(Path(request).read_text())
    c = decode(data['config'])
    conf = ShakeTuneConfig(c['_result_folder'], c['keep_n_results'], c['keep_raw_data'], c['chunk_size'], c['max_freq'], c['dpi'])
    conf.klipper_folder, conf.klipper_log_folder = c['klipper_folder'], c['klipper_log_folder']
    if data['kind'] in ('input shaper', 'belts comparison', 'vibrations profile'):
        from importlib import import_module
        sys.path.insert(0, str(conf.klipper_folder / 'klippy'))
        sys.modules['shaper_calibrate'] = import_module('.shaper_calibrate', 'extras')
        sys.modules['shaper_defs'] = import_module('.shaper_defs', 'extras')
    creator = GraphCreatorFactory.create_graph_creator(data['kind'], conf)
    creator.configure(*decode(data['args']), **decode(data['kwargs']))
    creator.define_output_target(Path(data['output']))
    measurements = MeasurementsManager(conf.chunk_size)
    files = [Path(p) for p in data['files']]
    if files[0].suffix == '.stdata':
        measurements.load_from_stdata(files[0])
    else:
        measurements.load_from_csvs(files)
    if not measurements.get_measurements():
        raise ValueError('No valid measurements')
    creator.create_graph(measurements)
    output = Path(data['output']).with_suffix('.png')
    if not output.is_file() or not output.stat().st_size:
        raise RuntimeError('No graph produced')
    creator.clean_old_files(conf.keep_n_results)
    print('Graph saved: ' + str(output))


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == '--writer':
        writer(sys.argv[2])
    elif len(sys.argv) == 2:
        analyze(sys.argv[1])
    else:
        raise SystemExit('Usage: isolated_worker.py request.json | --writer output.stdata')
