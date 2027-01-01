"""Unit tests for the generic GPMF reader (minigte._gpmftree)."""

from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
import struct

import pytest

import minigte
from minigte import _gpmftree as gpmftree
from minigte._gpmftree import Node, decode, parse, read_blocks


SAMPLES = sorted(p.stem for p in (Path(__file__).parents[1] / 'samples').glob('*.bin'))


def blocks_of(samples_dir, sample):
    return read_blocks((samples_dir / f'{sample}.bin').read_bytes())


def walk(nodes):
    for node in nodes:
        yield node
        yield from walk(node.children)


@pytest.fixture
def stream(klv, container):
    """Factory: GPMF data with a single stream."""
    def build(*entries):
        return container('DEVC', klv('DVID', 'L', 4, 1, b'\0\0\0\1'), klv('DVNM', 'c', 1, 7, b'Camera1'),
                         container('STRM', *entries))
    return build


# --- parse ------------------------------------------------------------------------

def test_parse_keeps_the_hierarchy(klv, stream):
    device, = parse(stream(klv('STNM', 'c', 1, 5, b'Speed'), klv('ABCD', 's', 2, 3, struct.pack('>3h', 1, 2, 3))))
    assert (device.fourcc, device.type) == ('DEVC', '')
    assert [n.fourcc for n in device.children] == ['DVID', 'DVNM', 'STRM']
    assert [(n.fourcc, n.type, n.size, n.repeat) for n in device.children[2].children] == [
        ('STNM', 'c', 1, 5), ('ABCD', 's', 2, 3)]


def test_parse_empty_data_and_zero_padding(klv):
    assert parse(b'') == []
    assert len(parse(klv('ABCD', 'B', 1, 1, b'\1') + bytes(16))) == 1


def test_damaged_telemetry(klv):
    with pytest.raises(minigte.MinigteError, match="Damaged telemetry: 'ABCD' at offset 0"):
        parse(klv('ABCD', 'L', 4, 2, bytes(8))[:-4])


def test_damaged_telemetry_is_read_up_to_the_damage(klv, container):
    data = container('DEVC', klv('ABCD', 'B', 1, 4, b'1234'), klv('EFGH', 'L', 4, 2, bytes(8)))[:-4]
    device, = parse(data, strict=False)
    assert [(n.fourcc, n.raw) for n in device.children] == [('ABCD', b'1234')]


@pytest.mark.parametrize("sample", SAMPLES)
def test_parse_finds_all_entries(samples_dir, sample):
    """Compare with a flat walk through the file, which ignores the length of the containers."""
    data = (samples_dir / f'{sample}.bin').read_bytes()
    expected = []
    pos = 0
    while pos < len(data):
        fourcc, type_code, size, repeat = struct.unpack_from('>4sBBH', data, pos)
        expected.append(fourcc.decode('latin-1'))
        pos += 8 + (-(-size * repeat // 4) * 4 if type_code else 0)
    assert [n.fourcc for n in walk(parse(data))] == expected


# --- decode -----------------------------------------------------------------------

@pytest.mark.parametrize("type_char, size, raw, expected", [
    ('b', 1, b'\xff', [(-1,)]),
    ('B', 1, b'\xff', [(255,)]),
    ('s', 2, b'\xff\xfe', [(-2,)]),
    ('S', 2, b'\xff\xfe', [(65534,)]),
    ('l', 4, b'\xff\xff\xff\xff', [(-1,)]),
    ('L', 4, b'\xff\xff\xff\xff', [(2**32 - 1,)]),
    ('j', 8, b'\xff' * 8, [(-1,)]),
    ('J', 8, b'\xff' * 8, [(2**64 - 1,)]),
    ('f', 4, struct.pack('>f', 1.5), [(1.5,)]),
    ('d', 8, struct.pack('>d', 0.1), [(0.1,)]),
    ('q', 4, b'\0\1\x80\0', [(1.5,)]),
    ('Q', 8, b'\0\0\0\1\x80\0\0\0', [(1.5,)]),
    ('F', 4, b'SNOW', [('SNOW',)]),
    ('U', 16, b'190218123456.789', [('190218123456.789',)]),
    ('G', 16, bytes(range(16)), [('000102030405060708090a0b0c0d0e0f',)]),
    ('s', 6, struct.pack('>6h', 1, 2, 3, 4, 5, 6), [(1, 2, 3), (4, 5, 6)]),
    ('c', 1, b'Hero7\0\0', [('Hero7',)]),
    ('c', 4, b'm/s\xb2', [('m/s\u00b2',)]),
    ('c', 3, b'degm\0\0m/s\0\0\0', [('deg',), ('m',), ('m/s',), ('',)]),
])
def test_decode(type_char, size, raw, expected):
    assert decode(Node('ABCD', type_char, size, len(raw) // size, raw)) == expected


@pytest.mark.parametrize("compound, size, raw, expected", [
    ('Ff', 8, b'SNOW' + struct.pack('>f', 0.5), [('SNOW', 0.5)]),
    ('B[3]S', 5, b'\1\2\3\0\4', [(1, 2, 3, 4)]),
])
def test_decode_compound(compound, size, raw, expected):
    assert decode(Node('ABCD', '?', size, 1, raw), compound) == expected


@pytest.mark.parametrize("node, compound", [
    (Node('ABCD', '?', 4, 1, bytes(4)), None),     # no TYPE
    (Node('ABCD', '?', 4, 1, bytes(4)), 'LL'),     # TYPE does not match the size
    (Node('ABCD', '?', 4, 1, bytes(4)), 'x'),      # unknown type in TYPE
    (Node('ABCD', 'x', 4, 1, bytes(4)), None),     # unknown type
    (Node('ABCD', 'L', 6, 1, bytes(6)), None),     # size is not a multiple of the type
])
def test_decode_unknown_layout(node, compound):
    assert decode(node, compound) is None


# --- read_blocks ------------------------------------------------------------------

def test_block(klv, stream):
    block, = read_blocks(stream(
        klv('STMP', 'J', 8, 1, struct.pack('>Q', 1500)), klv('TSMP', 'L', 4, 1, struct.pack('>L', 12)),
        klv('STNM', 'c', 1, 5, b'Speed'), klv('SIUN', 'c', 3, 1, b'm/s'), klv('SCAL', 's', 2, 1, struct.pack('>h', 10)),
        klv('TMPC', 'f', 4, 1, struct.pack('>f', 21.5)), klv('ABCD', 's', 4, 2, struct.pack('>4h', 1, 2, 3, 4))))
    assert (block.device_id, block.device, block.fourcc, block.name) == (1, 'Camera1', 'ABCD', 'Speed')
    assert block.samples == [(0.1, 0.2), (0.3, 0.4)]
    assert block.units == ('m/s', 'm/s')
    assert block.extras == {'TMPC': [(21.5,)]}
    assert (block.stmp, block.tsmp) == (1500, 12)


def test_scale_and_unit_per_column(klv, stream):
    block, = read_blocks(stream(klv('UNIT', 'c', 3, 2, b'degm\0\0'), klv('SCAL', 'l', 4, 2, struct.pack('>2l', 100, 1)),
                                klv('ABCD', 'l', 8, 1, struct.pack('>2l', 250, 7))))
    assert block.samples == [(2.5, 7)]
    assert block.units == ('deg', 'm')


def test_description_of_a_stream_does_not_affect_the_next(klv, container):
    value = klv('ABCD', 'l', 4, 1, struct.pack('>l', 5))
    data = container('DEVC', container('STRM', klv('STMP', 'J', 8, 1, bytes(8)), klv('SCAL', 's', 2, 1, b'\0\2'), value),
                     container('STRM', value))
    first, second = read_blocks(data)
    assert (first.samples, first.stmp) == ([(2.5,)], 0)
    assert (second.samples, second.stmp, second.tsmp, second.device) == ([(5,)], None, None, 'Unknown')


def test_repeated_entries_are_all_read(klv, stream):
    block, = read_blocks(stream(klv('ABCD', 'B', 1, 2, b'\1\2'), klv('ABCD', 'B', 1, 1, b'\3')))
    assert block.samples == [(1,), (2,), (3,)]


def test_list_data_has_one_sample_per_entry(klv, stream):
    block, = read_blocks(stream(klv('TYPE', 'c', 1, 2, b'BB'), klv('HUES', '?', 2, 2, b'\1\2\3\4'), klv('HUES', '?', 0, 0)))
    assert block.samples == [[(1, 2), (3, 4)], []]


def test_streams_without_data_are_left_out(klv, stream, container, caplog):
    assert read_blocks(stream(klv('STMP', 'J', 8, 1, bytes(8)), klv('STNM', 'c', 1, 5, b'Speed'))) == []
    assert read_blocks(container('DEVC', container('STRM'))) == []
    assert caplog.records == []


@pytest.mark.parametrize("scal", [(2, 3, 4), (0,)])
def test_undecodable_streams_are_reported_once(klv, container, caplog, scal):
    bad = container('STRM', klv('SCAL', 'l', 4, len(scal), struct.pack(f'>{len(scal)}l', *scal)), klv('ABCD', 'l', 8, 1, bytes(8)))
    good = container('STRM', klv('EFGH', 'B', 1, 1, b'\1'))
    assert [b.fourcc for b in read_blocks(container('DEVC', bad, bad, good))] == ['EFGH']
    assert [r.getMessage() for r in caplog.records] == ['Warning: telemetry with an unknown layout ignored: ABCD']


# --- sample files -----------------------------------------------------------------

@pytest.mark.parametrize("sample", SAMPLES)
def test_all_sample_streams_are_decoded(samples_dir, caplog, sample):
    blocks = blocks_of(samples_dir, sample)
    data = (samples_dir / f'{sample}.bin').read_bytes()
    expected = Counter(s.children[-1].fourcc for s in walk(parse(data)) if s.fourcc == 'STRM' and s.children)
    for fourcc in gpmftree.DESCRIPTION:
        del expected[fourcc]
    assert Counter(b.fourcc for b in blocks) == expected
    assert caplog.records == []


@pytest.mark.parametrize("sample", SAMPLES)
def test_sample_count_matches_tsmp(samples_dir, sample):
    count = Counter()
    for block in blocks_of(samples_dir, sample):
        if block.fourcc not in gpmftree.INTERNAL and block.tsmp is not None:
            key = (block.device_id, block.fourcc)
            count[key] += len(block.samples)
            assert block.tsmp == count[key], key
    assert count


@pytest.mark.parametrize("sample", ['hero11', 'hero13', 'Mission1Pro_motionlapse', 'Mission1Pro_stationarylapse'])
def test_gps9_matches_read_dataframe(samples_dir, sample):
    rows = [s for b in blocks_of(samples_dir, sample) if b.fourcc == 'GPS9' for s in b.samples]
    df = minigte.read_dataframe(samples_dir / f'{sample}.bin', binary=True)
    assert [r[:5] for r in rows] == list(df.iloc[:, 3:8].itertuples(index=False, name=None))
    assert [(r[8], r[7]) for r in rows] == list(df[['GPS9_fix', 'GPS9_dop']].itertuples(index=False, name=None))
    epoch = datetime(2000, 1, 1, tzinfo=timezone.utc)
    assert [epoch + timedelta(days=r[5], seconds=r[6]) for r in rows] == df['GPS9_time'].tolist()


@pytest.mark.parametrize("sample", ['fusion', 'hero05', 'hero06', 'hero06+ble', 'hero07'])
def test_gps5_matches_read_dataframe(samples_dir, sample):
    rows = [s for b in blocks_of(samples_dir, sample) if b.fourcc == 'GPS5' for s in b.samples]
    df = minigte.read_dataframe(samples_dir / f'{sample}.bin', binary=True)
    assert rows == list(df.iloc[:, 3:8].itertuples(index=False, name=None))


def test_units_of_gps9(samples_dir):
    block = next(b for b in blocks_of(samples_dir, 'hero13') if b.fourcc == 'GPS9')
    assert block.units == ('deg', 'deg', 'm', 'm/s', 'm/s', '', 's', '', '')


def test_accelerometer_of_a_resting_camera_measures_gravity(samples_dir):
    """All samples of a block are decoded, and scaled to m/s2."""
    blocks = [b for b in blocks_of(samples_dir, 'hero07') if b.fourcc == 'ACCL']
    assert [len(b.samples) for b in blocks[:3]] == [234, 207, 198]
    assert blocks[0].units == ('m/s\u00b2',) * 3
    norms = sorted(sum(v * v for v in s) ** 0.5 for b in blocks for s in b.samples)
    assert norms[len(norms) // 2] == pytest.approx(9.81, abs=1)


def test_bluetooth_sensor_is_a_device_of_its_own(samples_dir):
    devices = {b.fourcc: b.device for b in blocks_of(samples_dir, 'hero06+ble')}
    assert devices['acc1'] == 'SENSORB6'
    assert devices['ACCL'] == 'Hero6 Black'
