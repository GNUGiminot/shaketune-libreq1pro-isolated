# Перед расчётами проверяем весь набор; повреждённые записи не пропускаем молча.
"""Validate complete raw accelerometer records before scientific analysis."""
import math

def validate_measurement(measurement):
    if not isinstance(measurement, dict) or not isinstance(measurement.get('name'), str) or not measurement['name']:
        raise ValueError('Measurement must have a nonempty name')
    samples = measurement.get('samples')
    if not isinstance(samples, (list, tuple)) or len(samples) < 2:
        raise ValueError('Measurement requires at least two samples')
    last_time = None
    for row in samples:
        if not isinstance(row, (list, tuple)) or len(row) != 4:
            raise ValueError('Expected time, accel_x, accel_y, accel_z')
        if not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in row):
            raise ValueError('Measurement contains non-finite or nonnumeric data')
        if last_time is not None and row[0] <= last_time:
            raise ValueError('Measurement timestamps must increase strictly')
        last_time = row[0]
    return measurement

def verify_stdata_frames(filename):
    # stream_reader may accept a truncated frame; require actual end-of-frame.
    # Old recordings can contain a trailing empty frame, so support concatenation.
    from zstandard import ZstdDecompressor
    decoder = ZstdDecompressor().decompressobj()
    seen = False
    with open(filename, 'rb') as stream:
        while True:
            block = stream.read(65536)
            if not block:
                break
            seen = True
            while block:
                if decoder.eof:
                    decoder = ZstdDecompressor().decompressobj()
                decoder.decompress(block)
                block = decoder.unused_data
    if not seen or not decoder.eof:
        raise ValueError('Incomplete STDATA compressed frame; raw file preserved')

def load_measurement_files(manager, files):
    from .accelerometer import MeasurementsManager
    if not files:
        raise ValueError('No measurement files provided')
    combined = []
    for path in files:
        source = MeasurementsManager(2)
        if path.suffix == '.stdata':
            values = source.load_from_stdata(path, strict=True)
        elif path.suffix == '.csv':
            values = source.load_from_csvs([path])
        else:
            raise ValueError('Unsupported measurement file: ' + str(path))
        if not values:
            raise ValueError('No valid measurements in ' + str(path))
        for value in values:
            validate_measurement(value)
        combined.extend(values)
    # Commit only after every requested file has passed validation.
    manager.measurements = combined
    return combined

