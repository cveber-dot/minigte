"""
One table (pandas DataFrame) with the telemetry of a file: one row per time stamp.

Streams that were sampled at the same time share a row. This is the case for all
values recorded per image; motion sensors and GPS have time stamps of their own.
"""

from bisect import bisect_left
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
import logging

from ._clock import GPS5_INTERVAL, fit_clock, to_datetime
from ._gpmftree import INTERNAL, LIST_DATA, decode_blocks, read_blocks

logger = logging.getLogger("minigte")

# Column names by FourCC and number of columns, in file order. Streams that are not
# listed get numbered columns, or no suffix if they have a single one.
COLUMNS = {
    # The order is not stated in the file. It was found by comparison with ACCL.
    ('GRAV', 3): ('x', 'z', 'y'),
    ('WRGB', 3): ('red', 'green', 'blue'),
    ('AALP', 2): ('rms', 'peak'),
    ('WNDM', 2): ('active', 'level'),
    ('MWET', 3): ('wet', 'all_mics', 'confidence'),
    ('HUES', 2): ('hue', 'weight'),
    ('FACE', 5): ('id', 'x', 'y', 'width', 'height'),
    ('FACE', 9): ('version', 'confidence', 'id', 'x', 'y', 'width', 'height', 'smile', 'blink'),
}
AXES = {'ACCL', 'GYRO'}
DEFAULT_AXES = 'ZXY'  # HERO5, HERO6 and Fusion do not record ORIN
GPS_COLUMNS = ('time', 'latitude', 'longitude', 'elevation', 'speed', 'speed3d', 'fix', 'dop')

# Extra values that are not exported: they describe the axes and are applied to the data.
AXIS_DESCRIPTION = {'ORIN', 'ORIO', 'MTRX'}


def sample_times(blocks, image_times=()):
    """
    Return the time stamp of every sample of a stream in microseconds.

    The file has one time stamp per block, which belongs to its first sample. The
    others are spread evenly up to the next block. LIST_DATA come from the same image
    analysis as YAVG, which has a time stamp for every image: use these image_times,
    because the interval of a motion lapse varies.
    The time is None if it is unknown.
    """
    times = []
    step = None
    for i, block in enumerate(blocks):
        count = len(block.samples)
        start = block.stmp
        if start is None:
            times += [None] * count
            continue
        following = blocks[i + 1].stmp if i + 1 < len(blocks) else None
        if count and following is not None and following > start:
            step = (following - start) / count
        if block.fourcc in LIST_DATA:
            first = bisect_left(image_times, start)
            last = bisect_left(image_times, following) if following is not None else first + count
            images = image_times[first:last]
            if len(images) == count and images and images[0] == start:
                times += images
                continue
        times += [start if n == 0 else None if step is None else round(start + n * step) for n in range(count)]
    return times


def _names(fourcc, count):
    if count == 1:
        return ('',)
    return COLUMNS.get((fourcc, count)) or tuple(str(n + 1) for n in range(count))


def _axis_values(block):
    """Sort the axes to x, y, z. A lower-case letter in ORIN is an axis with inverted sign."""
    order = ''.join(row[0] for row in block.extras.get('ORIN', [])) or DEFAULT_AXES
    if sorted(order.upper()) != ['X', 'Y', 'Z']:
        return [dict(zip(('1', '2', '3'), s)) for s in block.samples]
    axes = [(axis, order.upper().index(axis.upper()), 1 if axis.upper() in order else -1) for axis in 'xyz']
    return [{axis: sign * s[i] for axis, i, sign in axes} for s in block.samples]


def _gps9_values(block):
    """The same columns and units as Track.to_dataframe()."""
    epoch = datetime(2000, 1, 1, tzinfo=timezone.utc)
    return [dict(zip(GPS_COLUMNS, (epoch + timedelta(days=s[5], seconds=s[6]) if s[5] else None,
                                   *s[:5], s[8], s[7]))) for s in block.samples]


def _gps5_values(block):
    """Time, fix and DOP (x100) are recorded once per block; the samples follow every 55 ms."""
    def extra(fourcc):
        rows = block.extras.get(fourcc)
        return rows[0][0] if rows else None

    try:
        start = datetime.strptime(extra('GPSU') or '', '%y%m%d%H%M%S.%f').replace(tzinfo=timezone.utc)
    except ValueError:
        start = None
    dop = extra('GPSP')
    if dop is not None:
        dop /= 100  # the file has no SCAL for GPSP
    return [dict(zip(GPS_COLUMNS, (start + timedelta(seconds=i * GPS5_INTERVAL) if start else None,
                                   *s, extra('GPSF'), dop))) for i, s in enumerate(block.samples)]


def _list_values(block):
    """Several elements per sample: one column per scene class, numbered columns for hues and faces."""
    if block.fourcc == 'SCEN':
        return [dict(elements) for elements in block.samples]
    result = []
    for elements in block.samples:
        values = {'count': len(elements)} if block.fourcc == 'FACE' else {}
        for n, element in enumerate(elements, 1):
            if block.fourcc == 'HUES' and len(element) == 2:
                # 0 to 255 is the full color circle. The file has no SCAL for it.
                element = (element[0] * 360 / 255, element[1])
            values.update((f'{n}_{name}' if name else f'{n}', v)
                          for name, v in zip(_names(block.fourcc, len(element)), element))
        result.append(values)
    return result


def _values(block):
    """Return one dict {column name: value} per sample of a block."""
    known_extras = set(AXIS_DESCRIPTION)
    if block.fourcc in AXES and len(block.units) == 3:
        values = _axis_values(block)
    elif block.fourcc == 'GPS9' and len(block.units) == 9:
        values = _gps9_values(block)
    elif block.fourcc == 'GPS5' and len(block.units) == 5:
        values = _gps5_values(block)
        known_extras |= {'GPSU', 'GPSF', 'GPSP'}
    elif block.fourcc in LIST_DATA:
        values = _list_values(block)
    else:
        names = _names(block.fourcc, len(block.units))
        if set(names) == set('xyz'):
            values = [dict(sorted(zip(names, s))) for s in block.samples]
        else:
            values = [dict(zip(names, s)) for s in block.samples]

    extras = {}
    for fourcc, rows in block.extras.items():
        if fourcc not in known_extras:
            flat = [v for row in rows for v in row]
            name = 'temperature' if fourcc == 'TMPC' else fourcc
            extras.update({name: flat[0]} if len(flat) == 1 else {f'{name}_{n}': v for n, v in enumerate(flat, 1)})
    if extras:
        for v in values:
            v.update(extras)
    return values


def _series(pd, values, index):
    """Build a column with a type that allows missing values."""
    kinds = {type(v) for v in values if v is not None}
    if kinds == {int}:
        return pd.Series(values, index, dtype="Int64" if max(v for v in values if v is not None) < 2**63 else "UInt64")
    if kinds == {datetime}:
        return pd.Series(pd.to_datetime(values, utc=True), index)
    if kinds == {str}:
        return pd.Series(values, index, dtype="str")
    return pd.Series(values, index, dtype="float64" if kinds <= {int, float} else "object")


def _stream_frame(pd, blocks, prefix, image_times):
    """Return the DataFrame of one stream, with (stmp, number) as index."""
    rows = [v for b in blocks for v in _values(b)]
    # The number distinguishes samples with the same time stamp.
    seen = Counter()
    index = []
    for time in sample_times(blocks, image_times):
        index.append((time, seen[time]))
        seen[time] += 1
    names = dict.fromkeys(name for row in rows for name in row)
    columns = {f'{prefix}_{name}' if name else prefix: _series(pd, [row.get(name) for row in rows], None)
               for name in names}
    frame = pd.DataFrame(columns, index=range(len(rows)))
    frame.insert(0, 'number', [n for _, n in index])
    frame.insert(0, 'STMP', pd.Series([t for t, _ in index], dtype="Int64"))
    return frame


def _gps_clock(streams):
    """Fit the clock of the camera to the GPS9 points, or GPS5 on older cameras."""
    for wanted in ('GPS9', 'GPS5'):
        points = []
        for (_, fourcc), blocks in streams.items():
            if fourcc == wanted:
                values = [v for b in blocks for v in _values(b)]
                points += [(None if stmp is None else stmp / 1e6, v.get('time'), v.get('fix'), v.get('dop'))
                           for stmp, v in zip(sample_times(blocks), values)]
        if points:
            return fit_clock(points)
    return None


def gps_time_stamps(nodes, fourcc):
    """
    Return the time stamps in seconds of all samples of GPS5 or GPS9 (fourcc) in parsed
    GPMF data, in file order and None if unknown, and the clock to convert them with to_datetime().
    """
    blocks = decode_blocks(nodes, {'GPS9', 'GPS5'})
    streams = defaultdict(list)
    for block in blocks:
        streams[block.device_id, block.fourcc].append(block)
    times = {device: iter(sample_times(b)) for (device, code), b in streams.items() if code == fourcc}
    stamps = [next(times[b.device_id]) for b in blocks if b.fourcc == fourcc for _ in b.samples]
    return [None if t is None else t / 1e6 for t in stamps], _gps_clock(streams)


def build_table(data, tags):
    """
    Return the streams of GPMF data (bytes) with the given FourCCs as one DataFrame.

    tags is a list of FourCCs, or "all" for everything except INTERNAL.
    The first columns are STMP, the time stamp in seconds, and datetime, the time in UTC
    calculated from it with the GPS points of the file.
    """
    # Imported here because it is slow, and the command line does not need it.
    import pandas as pd

    if tags == 'all':
        wanted = None
    else:
        tags = [tags] if isinstance(tags, str) else list(tags)
        # GPS: for the date and time. YAVG: for the image times.
        wanted = set(tags) | {'GPS9', 'GPS5'} | ({'YAVG'} if LIST_DATA & set(tags) else set())

    streams = defaultdict(list)
    for block in read_blocks(data, wanted):
        streams[block.device_id, block.fourcc].append(block)
    image_times = {device: [t for t in sample_times(blocks) if t is not None]
                   for (device, fourcc), blocks in streams.items() if fourcc == 'YAVG'}
    clock = _gps_clock(streams)
    streams = {key: blocks for key, blocks in streams.items()
               if (key[1] not in INTERNAL if tags == 'all' else key[1] in tags)}

    if tags != 'all':
        missing = [t for t in dict.fromkeys(tags) if t not in {fourcc for _, fourcc in streams}]
        if missing:
            logger.warning("Warning: no telemetry stream with this name: %s", ', '.join(missing))

    devices = Counter(fourcc for _, fourcc in streams)
    timed, untimed = [], []
    for (device, fourcc), blocks in streams.items():
        # Name the device only if several of them record the same data.
        prefix = fourcc if devices[fourcc] == 1 else f'{fourcc}_{device}'
        frame = _stream_frame(pd, blocks, prefix, image_times.get(device, []))
        known = frame['STMP'].notna()
        if known.any():
            timed.append(frame[known].set_index(['STMP', 'number']))
        if not known.all():
            untimed.append(frame[~known].drop(columns='number'))

    parts = []
    if timed:
        parts.append(pd.concat(timed, axis=1, join='outer').sort_index().reset_index().drop(columns='number'))
    parts += untimed
    if not parts:
        parts = [pd.DataFrame({'STMP': pd.Series([], dtype="Int64")})]
    table = parts[0] if len(parts) == 1 else pd.concat(parts, ignore_index=True)
    # Seconds, like all other values in SI units. Converted last: rows are matched by whole microseconds.
    table['STMP'] = table['STMP'].to_numpy(dtype="float64", na_value=float('nan')) / 1e6
    table.insert(1, 'datetime', to_datetime(clock, table['STMP']))
    return table
