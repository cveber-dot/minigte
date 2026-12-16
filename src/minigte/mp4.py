#
# Part of minigte (https://github.com/cveber-dot/minigte).
#
# Released under GNU GENERAL PUBLIC LICENSE v3. (Use at your own risk)
#
# Minimal pure-Python MP4 (ISO base media file format, ISO/IEC 14496-12)
# reader that locates the GoPro telemetry track ('gpmd' sample entry) and
# returns its samples concatenated, i.e. the same bytes as
#
#   ffmpeg -i video.mp4 -codec copy -map 0:<gpmd track> -f rawvideo -
#
# Only the box types needed for that are parsed:
#
#   moov
#     trak                       one per stream
#       tkhd                     track id (informational)
#       mdia
#         hdlr                   handler type / name (informational)
#         minf
#           stbl                 sample table
#             stsd               sample description -> 'gpmd'
#             stsz | stz2        sample sizes
#             stsc               sample-to-chunk mapping
#             stco | co64        chunk offsets
#
# Fragmented MP4 (moof) and edit lists are not handled; GoPro cameras write
# plain MP4 files with a single gpmd track and the telemetry is wanted in full.
#

import os
import struct
from collections import namedtuple

GPMD = b'gpmd'

# Header of a box: type (4 bytes), start of payload, end of box (absolute offsets)
Box = namedtuple('Box', ['type', 'start', 'end'])

# Information on the gpmd track found in the file
Track = namedtuple('Track', ['index', 'track_id', 'handler_name', 'sample_offsets', 'sample_sizes'])


class MP4Error(Exception):
    """The file is not a valid (or not a supported) MP4 file."""


# --- generic box walking ----------------------------------------------------------

def _read_box_header(read, pos, end):
    """Return the Box starting at ``pos``, or None at ``end``.

    ``read(pos, n)`` returns n bytes at absolute position pos (fewer at the end
    of the data).
    """
    if pos + 8 > end:
        return None
    size, box_type = struct.unpack('>L4s', read(pos, 8))
    header = 8
    if size == 1:                       # 64-bit 'largesize' follows the type
        largesize = read(pos + 8, 8)
        if len(largesize) < 8:
            raise MP4Error('truncated box header at offset %d' % pos)
        size = struct.unpack('>Q', largesize)[0]
        header = 16
    elif size == 0:                     # box extends to the end of the file/parent
        size = end - pos
    if size < header or pos + size > end:
        raise MP4Error('invalid size %d of box %r at offset %d' % (size, box_type, pos))
    return Box(box_type, pos + header, pos + size)


def iter_boxes(read, start, end):
    """Yield the boxes found one after another between ``start`` and ``end``."""
    pos = start
    while True:
        box = _read_box_header(read, pos, end)
        if box is None:
            return
        yield box
        pos = box.end


def _bytes_reader(data):
    return lambda pos, n: data[pos:pos + n]


def _find(data, box, box_type):
    """Return the first child of ``box`` (inside ``data``) of the given type, or None."""
    return next((b for b in iter_boxes(_bytes_reader(data), box.start, box.end) if b.type == box_type), None)


def _find_path(data, box, *path):
    for box_type in path:
        if box is None:
            return None
        box = _find(data, box, box_type)
    return box


# --- sample table parsing -----------------------------------------------------------

def _full_box_payload(data, box):
    """Payload of a 'full box' (after the 1-byte version and 3-byte flags)."""
    if box.end - box.start < 4:
        raise MP4Error('box %r too short' % box.type)
    return data[box.start], box.start + 4


def _table(data, pos, count, fmt):
    """Read ``count`` entries in big-endian struct format ``fmt`` at ``pos``."""
    size = struct.calcsize('>' + fmt)
    raw = data[pos:pos + count * size]
    if len(raw) != count * size:
        raise MP4Error('truncated sample table')
    if len(fmt) == 1:
        return struct.unpack('>%d%s' % (count, fmt), raw)
    return list(struct.iter_unpack('>' + fmt, raw))


def sample_entry_types(data, stsd):
    """Return the four-character codes of the sample entries in an 'stsd' box."""
    _, pos = _full_box_payload(data, stsd)
    entry_count = struct.unpack('>L', data[pos:pos + 4])[0]
    entries = list(iter_boxes(_bytes_reader(data), pos + 4, stsd.end))
    return [e.type for e in entries[:entry_count]]


def sample_sizes(data, stbl):
    """List of sample sizes, from the 'stsz' or the compact 'stz2' box."""
    stsz = _find(data, stbl, b'stsz')
    if stsz is not None:
        _, pos = _full_box_payload(data, stsz)
        sample_size, sample_count = struct.unpack('>LL', data[pos:pos + 8])
        if sample_size:                 # all samples have the same size
            return [sample_size] * sample_count
        return list(_table(data, pos + 8, sample_count, 'L'))

    stz2 = _find(data, stbl, b'stz2')
    if stz2 is not None:
        _, pos = _full_box_payload(data, stz2)
        field_size = data[pos + 3]
        sample_count = struct.unpack('>L', data[pos + 4:pos + 8])[0]
        pos += 8
        if field_size == 8:
            return list(data[pos:pos + sample_count])
        if field_size == 16:
            return list(_table(data, pos, sample_count, 'H'))
        if field_size == 4:
            sizes = []
            for byte in data[pos:pos + (sample_count + 1) // 2]:
                sizes += [byte >> 4, byte & 0x0F]
            return sizes[:sample_count]
        raise MP4Error('invalid stz2 field size %d' % field_size)

    raise MP4Error('sample table without stsz/stz2 box')


def chunk_offsets(data, stbl):
    """List of chunk offsets, from the 'stco' or the 64-bit 'co64' box."""
    for box_type, fmt in ((b'stco', 'L'), (b'co64', 'Q')):
        box = _find(data, stbl, box_type)
        if box is not None:
            _, pos = _full_box_payload(data, box)
            count = struct.unpack('>L', data[pos:pos + 4])[0]
            return list(_table(data, pos + 4, count, fmt))
    raise MP4Error('sample table without stco/co64 box')


def sample_to_chunk(data, stbl):
    """List of (first_chunk, samples_per_chunk, sample_description_index) from 'stsc'."""
    stsc = _find(data, stbl, b'stsc')
    if stsc is None:
        raise MP4Error('sample table without stsc box')
    _, pos = _full_box_payload(data, stsc)
    count = struct.unpack('>L', data[pos:pos + 4])[0]
    return _table(data, pos + 4, count, 'LLL')


def sample_offsets(sizes, chunks, stsc):
    """Compute the absolute file offset of every sample.

    Samples are stored in chunks; ``stsc`` says how many samples each chunk
    holds (an entry applies from its first_chunk, 1-based, up to the next
    entry's first_chunk), and within a chunk the samples follow each other.
    """
    offsets = []
    sample = 0
    for i, (first_chunk, per_chunk, _) in enumerate(stsc):
        last_chunk = stsc[i + 1][0] - 1 if i + 1 < len(stsc) else len(chunks)
        for chunk in range(first_chunk - 1, min(last_chunk, len(chunks))):
            pos = chunks[chunk]
            for _ in range(per_chunk):
                if sample >= len(sizes):
                    return offsets
                offsets.append(pos)
                pos += sizes[sample]
                sample += 1
    if len(offsets) != len(sizes):
        raise MP4Error('sample table describes %d samples, chunk table only %d' % (len(sizes), len(offsets)))
    return offsets


# --- track lookup -------------------------------------------------------------------

def _handler_name(data, trak):
    """Name stored in the track's 'hdlr' box (e.g. 'GoPro MET'), or ''."""
    hdlr = _find_path(data, trak, b'mdia', b'hdlr')
    if hdlr is None:
        return ''
    # version/flags (4), pre_defined (4), handler_type (4), reserved (12), name
    raw = data[hdlr.start + 24:hdlr.end]
    if raw and raw[0] == len(raw) - 1:  # some writers use a Pascal string
        raw = raw[1:]
    return raw.split(b'\0', 1)[0].decode('utf-8', 'replace').strip()


def _track_id(data, trak):
    tkhd = _find(data, trak, b'tkhd')
    if tkhd is None:
        return None
    version, pos = _full_box_payload(data, tkhd)
    pos += 16 if version == 1 else 8    # creation and modification time
    return struct.unpack('>L', data[pos:pos + 4])[0]


def find_gpmd_track(moov_data):
    """Find the gpmd track in the content of a 'moov' box (header included).

    Returns a Track, or None if there is no gpmd track. Track.index is the
    0-based position of the track in the file, i.e. the stream number shown
    by ffprobe.
    """
    moov = Box(b'moov', 8, len(moov_data))
    traks = [b for b in iter_boxes(_bytes_reader(moov_data), moov.start, moov.end) if b.type == b'trak']
    for index, trak in enumerate(traks):
        stbl = _find_path(moov_data, trak, b'mdia', b'minf', b'stbl')
        stsd = _find(moov_data, stbl, b'stsd') if stbl else None
        if stsd is None or GPMD not in sample_entry_types(moov_data, stsd):
            continue
        sizes = sample_sizes(moov_data, stbl)
        offsets = sample_offsets(sizes, chunk_offsets(moov_data, stbl), sample_to_chunk(moov_data, stbl))
        return Track(index, _track_id(moov_data, trak), _handler_name(moov_data, trak), offsets, sizes)
    return None


def read_moov(f):
    """Return the complete 'moov' box (header included) of an open MP4 file.

    Only box headers are read while looking for it, so the (large) media
    data is skipped.
    """
    f.seek(0, os.SEEK_END)
    file_size = f.tell()

    def read(pos, n):
        f.seek(pos)
        return f.read(n)

    for box in iter_boxes(read, 0, file_size):
        if box.type == b'moov':
            # rebuild a plain 32-bit header so offsets inside are relative to 8
            payload = read(box.start, box.end - box.start)
            return struct.pack('>L4s', 8 + len(payload), b'moov') + payload
    raise MP4Error('no moov box found (not an MP4 file?)')


def read_samples(f, offsets, sizes):
    """Read the given samples from an open file and return them concatenated."""
    parts = []
    for pos, size in zip(offsets, sizes):
        f.seek(pos)
        sample = f.read(size)
        if len(sample) != size:
            raise MP4Error('sample at offset %d is truncated' % pos)
        parts.append(sample)
    return b''.join(parts)


def get_gpmd_track(filename):
    """Return the Track holding the GoPro telemetry of an MP4 file, or None."""
    with open(filename, 'rb') as f:
        return find_gpmd_track(read_moov(f))


def extract_gpmd(filename, track=None):
    """Return the raw GPMF telemetry of an MP4 file (b'' if it has none)."""
    with open(filename, 'rb') as f:
        if track is None:
            track = find_gpmd_track(read_moov(f))
            if track is None:
                return b''
        return read_samples(f, track.sample_offsets, track.sample_sizes)
