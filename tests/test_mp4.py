"""Unit tests for the pure-Python MP4 reader (minigte.mp4). Uses synthetic MP4 files."""

import io
import shutil
import struct

import pytest

from conftest import mp4_box
from minigte import _cli as cli, _mp4 as mp4

VIDEO = (b'avc1', [b'V' * 40, b'W' * 41, b'X' * 42, b'Y' * 43, b'Z' * 44], 'GoPro AVC')
AUDIO = (b'mp4a', [b'a' * 7, b'b' * 7, b'c' * 7], 'GoPro AAC')
TMCD = (b'tmcd', [b'\0\0\0\1'], 'GoPro TCD')
SAMPLES = [b'DEVC-one', b'DEVC-two!', b'DEVC-three', b'DEVC-4', b'DEVC-fifth']
GPMD = (b'gpmd', SAMPLES, 'GoPro MET')


def write(tmp_path, data, name='GX010001.MP4'):
    path = tmp_path / name
    path.write_bytes(data)
    return str(path)


# --- extraction -----------------------------------------------------------------------

@pytest.mark.parametrize("options", [
    {},
    {'moov_first': True},
    {'co64': True},
    {'largesize_mdat': True},
    {'samples_per_chunk': 2},          # 2+2+1 samples: two stsc entries
    {'samples_per_chunk': 5},
    {'sizes_box': 'stz2-8'},
    {'sizes_box': 'stz2-16'},
    {'moov_first': True, 'co64': True, 'samples_per_chunk': 3, 'sizes_box': 'stz2-16'},
])
def test_extract_gpmd(tmp_path, mp4_file, options):
    path = write(tmp_path, mp4_file([VIDEO, AUDIO, TMCD, GPMD], **options))
    assert mp4.extract_gpmd(path) == b''.join(SAMPLES)


def test_constant_sample_size(tmp_path, mp4_file):
    samples = [b'%04d' % i for i in range(7)]
    path = write(tmp_path, mp4_file([(b'avc1', [b'v' * 9] * 3, ''), (b'gpmd', samples, '')], sizes_box='stsz-constant'))
    assert mp4.extract_gpmd(path) == b''.join(samples)


def test_stz2_4_bit_sizes(tmp_path, mp4_file):
    samples = [b'x' * n for n in (1, 15, 3)]          # odd count: last nibble is padding
    path = write(tmp_path, mp4_file([(b'gpmd', samples, '')], sizes_box='stz2-4'))
    assert mp4.extract_gpmd(path) == b''.join(samples)


def test_track_info(tmp_path, mp4_file):
    path = write(tmp_path, mp4_file([VIDEO, AUDIO, TMCD, GPMD]))
    track = mp4.get_gpmd_track(path)
    assert (track.index, track.track_id, track.handler_name) == (3, 4, 'GoPro MET')
    assert track.sample_sizes == [len(s) for s in SAMPLES]


def test_first_gpmd_track_is_used(tmp_path, mp4_file):
    path = write(tmp_path, mp4_file([VIDEO, (b'gpmd', [b'first'], 'A'), (b'gpmd', [b'second'], 'B')]))
    assert mp4.extract_gpmd(path) == b'first'
    assert mp4.get_gpmd_track(path).index == 1


def test_no_gpmd_track(tmp_path, mp4_file):
    path = write(tmp_path, mp4_file([VIDEO, AUDIO]))
    assert mp4.get_gpmd_track(path) is None
    assert mp4.extract_gpmd(path) == b''


def test_empty_gpmd_track(tmp_path, mp4_file):
    path = write(tmp_path, mp4_file([VIDEO, (b'gpmd', [], 'GoPro MET')]))
    assert mp4.extract_gpmd(path) == b''


# --- low-level helpers ----------------------------------------------------------------

def test_sample_offsets_across_stsc_entries():
    sizes = [1, 2, 3, 4, 5, 6]
    chunks = [100, 200, 300, 400]
    stsc = [(1, 2, 1), (3, 1, 1)]          # chunks 1-2: 2 samples, chunks 3-4: 1 sample
    assert mp4.sample_offsets(sizes, chunks, stsc) == [100, 101, 200, 203, 300, 400]


def test_sample_offsets_more_samples_than_chunks():
    with pytest.raises(mp4.MP4Error, match='describes 3 samples'):
        mp4.sample_offsets([1, 1, 1], [0], [(1, 2, 1)])


def test_box_extending_to_end_of_file():
    data = mp4_box(b'ftyp', b'mp41') + struct.pack('>L4s', 0, b'mdat') + b'payload'
    boxes = list(mp4.iter_boxes(lambda pos, n: data[pos:pos + n], 0, len(data)))
    assert [(b.type, b.end) for b in boxes] == [(b'ftyp', 12), (b'mdat', len(data))]


# --- invalid files ----------------------------------------------------------------------

def test_not_an_mp4_file(tmp_path):
    with pytest.raises(mp4.MP4Error):
        mp4.get_gpmd_track(write(tmp_path, b'this is not a video file at all'))


def test_file_without_moov(tmp_path):
    with pytest.raises(mp4.MP4Error, match='no moov box'):
        mp4.get_gpmd_track(write(tmp_path, mp4_box(b'ftyp', b'mp41') + mp4_box(b'mdat', b'x' * 20)))


def test_box_size_beyond_end_of_file(tmp_path):
    with pytest.raises(mp4.MP4Error, match='invalid size'):
        mp4.get_gpmd_track(write(tmp_path, struct.pack('>L4s', 1000, b'ftyp') + b'mp41'))


def test_truncated_sample_data(tmp_path, mp4_file):
    data = mp4_file([GPMD], moov_first=True)
    path = write(tmp_path, data[:-5])          # cut into the last sample (the mdat comes last)
    track = mp4.Track(0, 1, '', [len(data) - 10], [10])
    with pytest.raises(mp4.MP4Error, match='truncated'):
        mp4.extract_gpmd(path, track)


def test_read_samples_from_file_object():
    f = io.BytesIO(b'..AB...CDE')
    assert mp4.read_samples(f, [2, 7], [2, 3]) == b'ABCDE'


# --- end to end ------------------------------------------------------------------------

def test_cli_on_mp4_matches_binary_sample(tmp_path, samples_dir, mp4_file):
    """A real telemetry dump, split into samples and packed into an MP4, gives the reference GPX."""
    raw = (samples_dir / 'hero06.bin').read_bytes()
    # split at 1000-byte boundaries: sample borders don't need to match the KLV structure
    samples = [raw[i:i + 1000] for i in range(0, len(raw), 1000)]
    video = tmp_path / 'hero06.MP4'
    video.write_bytes(mp4_file([VIDEO, AUDIO, (b'gpmd', samples, 'GoPro MET')], samples_per_chunk=3))

    cli.main(['--gpx', str(video)])

    reference = tmp_path / 'reference.bin'
    shutil.copyfile(samples_dir / 'hero06.bin', reference)
    cli.main(['--gpx', '-b', str(reference)])
    assert video.with_suffix('.gpx').read_text(encoding='utf-8') == \
        reference.with_suffix('.gpx').read_text(encoding='utf-8')


def test_cli_dump_mp4(tmp_path, mp4_file):
    video = tmp_path / 'GX010001.MP4'
    video.write_bytes(mp4_file([VIDEO, GPMD]))
    cli.main(['-d', str(video)])
    assert (tmp_path / 'GX010001.bin').read_bytes() == b''.join(SAMPLES)
