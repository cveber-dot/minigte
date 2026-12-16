from pathlib import Path
import struct

import pytest

SAMPLES_DIR = (Path(__file__).parent / '..' / 'samples').resolve()


def build_klv(fourcc, type_char, size, repeat, payload=b''):
    """Encode one GPMF KLV record: 8-byte header + payload padded to 32 bits.

    type_char is the GPMF type letter ('l', 'c', 'J', ...), or None for a
    nested container (type 0). For containers, pass the children's bytes as
    payload; size/repeat are then informational only (the parser walks into
    the container instead of skipping it).
    """
    if isinstance(fourcc, str):
        fourcc = fourcc.encode('ascii')
    type_byte = 0 if type_char is None else ord(type_char)
    header = struct.pack('>4sBBH', fourcc, type_byte, size, repeat)
    padding = b'\0' * (-len(payload) % 4)
    return header + payload + padding


def build_container(fourcc, *children):
    """Encode a nested container (e.g. DEVC, STRM) holding the given child records."""
    body = b''.join(children)
    return build_klv(fourcc, None, 1, len(body), body)


@pytest.fixture
def klv():
    """Builder for raw KLV records: klv(fourcc, type_char, size, repeat, payload)."""
    return build_klv


@pytest.fixture
def container():
    """Builder for nested KLV containers: container(fourcc, *children_bytes)."""
    return build_container


@pytest.fixture
def samples_dir():
    """Directory holding the reference .bin/.gpx/.kml/.csv sample files."""
    return SAMPLES_DIR


# --- synthetic MP4 files ----------------------------------------------------------

def mp4_box(box_type, *payload, largesize=False):
    """Encode an MP4 box: 32-bit size + type, or size 1 + 64-bit largesize."""
    body = b''.join(payload)
    if largesize:
        return struct.pack('>L4sQ', 1, box_type, 16 + len(body)) + body
    return struct.pack('>L4s', 8 + len(body), box_type) + body


def mp4_full_box(box_type, version, *payload):
    return mp4_box(box_type, struct.pack('>B3s', version, b'\0\0\0'), *payload)


def _stsc_entries(chunk_sample_counts):
    """Run-length encode the samples-per-chunk list into stsc entries."""
    entries = []
    for chunk, count in enumerate(chunk_sample_counts, start=1):
        if not entries or entries[-1][1] != count:
            entries.append((chunk, count, 1))
    return entries


def _sizes_box(sizes, sizes_box):
    if sizes_box == 'stsz':
        return mp4_full_box(b'stsz', 0, struct.pack('>LL', 0, len(sizes)), *(struct.pack('>L', n) for n in sizes))
    if sizes_box == 'stsz-constant':
        assert len(set(sizes)) == 1
        return mp4_full_box(b'stsz', 0, struct.pack('>LL', sizes[0], len(sizes)))
    field_size = int(sizes_box[len('stz2-'):])
    if field_size == 4:
        nibbles = list(sizes) + [0] * (len(sizes) % 2)
        table = bytes((hi << 4) | lo for hi, lo in zip(nibbles[::2], nibbles[1::2]))
    else:
        table = b''.join(struct.pack('>B' if field_size == 8 else '>H', n) for n in sizes)
    return mp4_full_box(b'stz2', 0, struct.pack('>3sBL', b'\0\0\0', field_size, len(sizes)), table)


def _trak(track_id, entry_type, handler_name, sizes, chunk_counts, offsets, co64, sizes_box):
    sample_entry = mp4_box(entry_type, b'\0' * 6, struct.pack('>H', 1))
    if co64:
        chunk_box = mp4_full_box(b'co64', 0, struct.pack('>L', len(offsets)), *(struct.pack('>Q', o) for o in offsets))
    else:
        chunk_box = mp4_full_box(b'stco', 0, struct.pack('>L', len(offsets)), *(struct.pack('>L', o) for o in offsets))
    stsc = _stsc_entries(chunk_counts)
    stbl = mp4_box(b'stbl',
                   mp4_full_box(b'stsd', 0, struct.pack('>L', 1), sample_entry),
                   mp4_full_box(b'stts', 0, struct.pack('>LLL', 1, len(sizes), 1000)),
                   mp4_full_box(b'stsc', 0, struct.pack('>L', len(stsc)), *(struct.pack('>LLL', *e) for e in stsc)),
                   _sizes_box(sizes, sizes_box),
                   chunk_box)
    hdlr = mp4_full_box(b'hdlr', 0, struct.pack('>L4s12s', 0, b'meta', b''), handler_name.encode() + b'\0')
    tkhd = mp4_full_box(b'tkhd', 0, struct.pack('>LLL', 0, 0, track_id), b'\0' * 72)
    return mp4_box(b'trak', tkhd, mp4_box(b'mdia', hdlr, mp4_box(b'minf', stbl)))


def build_mp4(tracks, samples_per_chunk=1, moov_first=False, co64=False, sizes_box='stsz', largesize_mdat=False):
    """Build a minimal MP4 file.

    tracks: list of (sample_entry_type, [sample bytes, ...], handler_name).
    Chunks of ``samples_per_chunk`` samples are interleaved track by track in
    the mdat box, as cameras do with video, audio and telemetry.
    """
    chunked = []                    # per track: list of chunks (lists of samples)
    for _, samples, _ in tracks:
        chunked.append([samples[i:i + samples_per_chunk] for i in range(0, len(samples), samples_per_chunk)])

    def layout(mdat_data_start):
        """Return (mdat payload, chunk offsets per track)."""
        payload = b''
        offsets = [[] for _ in tracks]
        for chunk_index in range(max((len(c) for c in chunked), default=0)):
            for t, chunks in enumerate(chunked):
                if chunk_index < len(chunks):
                    offsets[t].append(mdat_data_start + len(payload))
                    payload += b''.join(chunks[chunk_index])
            payload += b'\xee' * 3     # unrelated data between chunks
        return payload, offsets

    def moov(offsets):
        traks = [_trak(t + 1, entry, name, [len(s) for s in samples], [len(c) for c in chunked[t]],
                       offsets[t], co64, sizes_box)
                 for t, (entry, samples, name) in enumerate(tracks)]
        return mp4_box(b'moov', mp4_full_box(b'mvhd', 0, b'\0' * 96), *traks)

    ftyp = mp4_box(b'ftyp', b'mp41', struct.pack('>L', 0), b'mp41')
    mdat_header = 16 if largesize_mdat else 8
    if moov_first:
        # offsets have a fixed width, so the moov size does not depend on their values
        moov_size = len(moov(layout(0)[1]))
        payload, offsets = layout(len(ftyp) + moov_size + mdat_header)
        return ftyp + moov(offsets) + mp4_box(b'mdat', payload, largesize=largesize_mdat)
    payload, offsets = layout(len(ftyp) + mdat_header)
    return ftyp + mp4_box(b'mdat', payload, largesize=largesize_mdat) + moov(offsets)


@pytest.fixture
def mp4_file():
    """Builder for MP4 files: mp4_file(tracks, **options) -> bytes (see build_mp4)."""
    return build_mp4
