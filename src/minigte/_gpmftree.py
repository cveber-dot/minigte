"""
Generic GPMF reader: decodes any FourCC from the description in the telemetry itself.

GPMF is a tree. Every device (DEVC) has streams (STRM), and every stream holds one
kind of measurement data, preceded by the entries that describe it:

    DEVC
      DVID, DVNM         device id and name
      STRM
        STMP, TSMP       time stamp (us) of the first sample, number of samples so far
        STNM             name of the stream
        SIUN or UNIT     unit, for all columns or one per column
        SCAL             divisor, for all columns or one per column
        TYPE             column types, if the type of the data is "?"
        TMPC, GPSU, ...  extra values, once per stream entry
        ACCL, GPS9, ...  the measurement data, always last

Format description: https://github.com/gopro/gpmf-parser
"""

from dataclasses import dataclass, field
import logging
import re
import struct

from ._errors import InvalidTelemetryError

logger = logging.getLogger("minigte")

# GPMF type -> struct format; text ("c"), compound ("?") and containers are handled separately
FORMATS = {
    'b': 'b', 'B': 'B', 's': 'h', 'S': 'H', 'l': 'i', 'L': 'I', 'j': 'q', 'J': 'Q',
    'f': 'f', 'd': 'd',
    'q': 'i', 'Q': 'q',                # fixed point, see FIXED_POINT
    'F': '4s', 'G': '16s', 'U': '16s', # FourCC, UUID, UTC time as text
}
FIXED_POINT = {'q': 2**16, 'Q': 2**32}

# Entries that describe a stream. A stream that ends with one of them has no data.
DESCRIPTION = {'STMP', 'TSMP', 'STNM', 'SIUN', 'UNIT', 'SCAL', 'TYPE', 'EMPT', 'TICK', 'TOCK', 'TIMO', 'RMRK'}

# Every entry of these is a list of elements (scene classes, hues, faces) at one point in time.
LIST_DATA = {'SCEN', 'HUES', 'FACE'}

# Diagnostic data of the camera in an unknown format. Every entry is one sample: its raw bytes.
INTERNAL = {'LOGS', 'GPDP', 'GPDH'}


@dataclass
class Node:
    """One GPMF entry; type is "" for containers, which have children instead of raw data."""
    fourcc: str
    type: str
    size: int
    repeat: int
    raw: bytes = b''
    children: list["Node"] = field(default_factory=list)


@dataclass
class Block:
    """
    The data of one STRM: a piece of a stream, with the samples of about one second
    of video, or of one frame of a time lapse.

    samples: one item per point in time, scaled. An item is a tuple with one value
             per column, or for LIST_DATA a list of such tuples (which may be empty).
    units:   one per column, "" if there is none
    extras:  the other values of the STRM by FourCC, as unscaled rows
    stmp:    time stamp of the first sample in microseconds, None on older cameras
    tsmp:    number of samples of the stream so far, including this block, or None
    """
    device_id: int | str | None
    device: str
    fourcc: str
    name: str
    units: tuple[str, ...]
    samples: list
    extras: dict[str, list[tuple]]
    stmp: int | None
    tsmp: int | None


def parse(data, pos=0, end=None, strict=True):
    """
    Parse GPMF data (bytes) into a list of Nodes.

    Entries that are longer than the data around them raise InvalidTelemetryError. With
    strict=False, everything up to the damage is returned instead.
    """
    end = len(data) if end is None else end
    nodes = []
    while pos + 8 <= end:
        fourcc, type_code, size, repeat = struct.unpack_from('>4sBBH', data, pos)
        if fourcc == b'\0\0\0\0':
            break  # padding
        start = pos + 8
        length = size * repeat
        if start + length > end:
            if not strict:
                if type_code == 0:
                    nodes.append(Node(fourcc.decode('latin-1'), '', size, repeat,
                                      children=parse(data, start, end, strict)))
                break
            raise InvalidTelemetryError("Damaged telemetry: %r at offset %d is longer than the data around it"
                                        % (fourcc.decode('latin-1'), pos))
        node = Node(fourcc.decode('latin-1'), chr(type_code) if type_code else '', size, repeat)
        if type_code == 0:
            node.children = parse(data, start, start + length, strict)
        else:
            node.raw = data[start:start + length]
        nodes.append(node)
        pos = start + (length + 3) // 4 * 4  # entries are aligned to 32 bits
    return nodes


def _text(raw):
    return raw.rstrip(b'\0').decode('latin-1')


def column_types(node, compound=None):
    """
    Return the types of the columns of a node as a string with one character per column.

    compound is the content of the TYPE entry, e.g. "lllllllSS" or "f[3]L".
    Returns None if the layout is unknown.
    """
    if node.type == 'c':
        return 'c'
    if node.type == '?':
        types = re.sub(r'(.)\[(\d+)\]', lambda m: m[1] * int(m[2]), compound or '')
    elif node.type in FORMATS:
        types = node.type * (node.size // struct.calcsize('>' + FORMATS[node.type]))
    else:
        return None
    if not types or any(t not in FORMATS for t in types):
        return None
    if node.repeat and struct.calcsize('>' + ''.join(FORMATS[t] for t in types)) != node.size:
        return None
    return types


def decode(node, compound=None):
    """
    Return the unscaled values of a node as a list of tuples, one per repetition.

    Text is a single value, unless it is stored in fields of a fixed length (UNIT).
    Returns None if the layout is unknown.
    """
    types = column_types(node, compound)
    if types is None:
        return None
    if not node.raw:
        return []
    if types == 'c':
        length = node.size if node.size > 1 else len(node.raw)
        return [(_text(node.raw[i:i + length]),) for i in range(0, len(node.raw), length)]

    def value(v, t):
        if isinstance(v, bytes):
            return v.hex() if t == 'G' else _text(v)
        return v / FIXED_POINT[t] if t in FIXED_POINT else v

    row_format = struct.Struct('>' + ''.join(FORMATS[t] for t in types))
    return [tuple(map(value, row, types)) for row in row_format.iter_unpack(node.raw)]


def _first_value(nodes, fourcc, default=None):
    """Return the first value of the last node with this FourCC."""
    for node in reversed(nodes):
        if node.fourcc == fourcc:
            rows = decode(node)
            return rows[0][0] if rows else default
    return default


def _per_column(nodes, fourccs, count, default):
    """Return the values of SCAL, SIUN or UNIT, one per column; None if their number does not match."""
    for node in nodes:
        if node.fourcc in fourccs:
            values = [v for row in decode(node) or [] for v in row]
            if len(values) == 1:
                values *= count
            return tuple(values) if len(values) == count else None
    return (default,) * count


def _read_stream(nodes):
    """Decode the children of a STRM; returns (units, samples), or None if that is not possible."""
    fourcc = nodes[-1].fourcc
    compound = _first_value(nodes, 'TYPE')
    # The data may be split into several entries: use all of them, not only the last one.
    entries = [n for n in nodes if n.fourcc == fourcc]
    if fourcc in INTERNAL:
        return ('',), [(entry.raw,) for entry in entries]
    types = column_types(entries[0], compound)
    if types is None:
        return None
    divisors = _per_column(nodes, {'SCAL'}, len(types), 1)
    if divisors is None or 0 in divisors:
        return None
    # A wrong number of units is no reason to drop the values.
    units = _per_column(nodes, {'SIUN', 'UNIT'}, len(types), '') or ('',) * len(types)

    samples = []
    for entry in entries:
        rows = decode(entry, compound)
        if rows is None or any(len(row) != len(types) for row in rows):
            return None
        if any(d != 1 for d in divisors):
            rows = [tuple(v if d == 1 or isinstance(v, str) else v / d for v, d in zip(row, divisors)) for row in rows]
        if fourcc in LIST_DATA:
            samples.append(rows)
        else:
            samples.extend(rows)
    return units, samples


def read_blocks(data, tags=None):
    """Like decode_blocks(), but for GPMF data (bytes)."""
    return decode_blocks(parse(data), tags)


def decode_blocks(nodes, tags=None):
    """
    Decode all streams of parsed GPMF data and return them as a list of Blocks, in file order.

    tags limits the result to streams with these FourCCs.
    Streams without data are left out. Streams that cannot be decoded are left out
    too, and reported in a single warning.
    """
    blocks = []
    undecoded = set()
    for device in nodes:
        if device.fourcc != 'DEVC':
            continue
        device_id = _first_value(device.children, 'DVID')
        device_name = _first_value(device.children, 'DVNM', 'Unknown')
        for stream in device.children:
            nodes = stream.children
            if stream.fourcc != 'STRM' or not nodes or nodes[-1].fourcc in DESCRIPTION:
                continue
            fourcc = nodes[-1].fourcc
            if tags is not None and fourcc not in tags:
                continue
            result = _read_stream(nodes)
            if result is None:
                undecoded.add(fourcc)
                continue
            units, samples = result
            extras = {n.fourcc: decode(n) for n in nodes if n.fourcc != fourcc and n.fourcc not in DESCRIPTION}
            blocks.append(Block(
                device_id, device_name, fourcc, _first_value(nodes, 'STNM', ''), units, samples,
                {k: rows for k, rows in extras.items() if rows is not None},
                _first_value(nodes, 'STMP'), _first_value(nodes, 'TSMP')))
    if undecoded:
        logger.warning("Warning: telemetry with an unknown layout ignored: %s", ', '.join(sorted(undecoded)))
    return blocks
