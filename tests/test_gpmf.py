"""Unit tests for GPMF stream parsing and telemetry reading (minigte.gpmf)."""

from datetime import datetime
import logging
import struct

import pytest

from minigte import _gpmf as gpmf


# --- parseStream ------------------------------------------------------------

def test_parse_empty_stream():
    assert gpmf.parseStream(b'') == []


def test_parse_flat_records(klv):
    data = klv('DVNM', 'c', 1, 5, b'Hero7') + klv('TSMP', 'L', 4, 1, struct.pack('>L', 7))
    records = gpmf.parseStream(data)
    assert [(r.fourCC, r.data) for r in records] == [('DVNM', 'Hero7'), ('TSMP', 7)]


def test_parse_walks_into_containers(klv, container):
    data = container('DEVC',
                     klv('DVNM', 'c', 1, 5, b'Hero7'),
                     container('STRM',
                               klv('GPSF', 'L', 4, 1, struct.pack('>L', 3)),
                               klv('GPSU', 'U', 16, 1, b'190218123456.789')))
    records = gpmf.parseStream(data)

    assert [r.fourCC for r in records] == ['DEVC', 'DVNM', 'STRM', 'GPSF', 'GPSU']
    assert records[3].data == 3
    assert records[4].data == datetime(2019, 2, 18, 12, 34, 56, 789000)


def test_parse_logs_records_at_trace_level(klv, caplog):
    caplog.set_level(logging.DEBUG, logger='minigte')
    gpmf.parseStream(klv('DVNM', 'c', 1, 5, b'Hero7'))
    assert 'fourCC=DVNM' not in caplog.text
    caplog.set_level(gpmf.TRACE, logger='minigte')
    gpmf.parseStream(klv('DVNM', 'c', 1, 5, b'Hero7'))
    assert 'fourCC=DVNM' in caplog.text


def test_unknown_labels_reported_once(klv, container, caplog):
    data = container('DEVC', klv('ZZZZ', 'c', 1, 4, b'abcd'), klv('DVNM', 'c', 1, 5, b'Hero7'),
                     klv('ZZZZ', 'c', 1, 4, b'efgh'), klv('YYYY', 'L', 4, 1, b'\0\0\0\1'))
    records = gpmf.parseStream(data)
    assert [r.fourCC for r in records] == ['DEVC', 'ZZZZ', 'DVNM', 'ZZZZ', 'YYYY']
    assert [r.levelname for r in caplog.records] == ['WARNING']
    err = caplog.text
    assert 'unknown telemetry labels ignored: YYYY, ZZZZ' in err
    assert gpmf.ISSUE_URL in err


def test_known_labels_give_no_warning(klv, caplog):
    gpmf.parseStream(klv('DVNM', 'c', 1, 5, b'Hero7'))
    assert caplog.records == []


def test_parse_sample_file(samples_dir):
    records = gpmf.parseStream((samples_dir / 'hero06.bin').read_bytes())
    fourccs = {r.fourCC for r in records}
    assert {'DEVC', 'DVNM', 'GPS5', 'GPSU', 'SCAL'} <= fourccs
    assert next(r.data for r in records if r.fourCC == 'DVNM') == 'Hero6 Black'


# --- GpmfFileReader ---------------------------------------------------------

VIDEO = (b'avc1', [b'v' * 50, b'v' * 60], 'GoPro AVC')


def gpmd_video(mp4_file, *gpmf_samples):
    return mp4_file([VIDEO, (b'tmcd', [b'tc'], 'GoPro TCD'), (b'gpmd', list(gpmf_samples), 'GoPro MET')])


def test_read_binary(tmp_path):
    path = tmp_path / 'dump.bin'
    path.write_bytes(b'\x01\x02\x03')
    assert gpmf.GpmfFileReader().readRawTelemetryFromBinary(str(path)) == b'\x01\x02\x03'


def test_read_binary_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        gpmf.GpmfFileReader().readRawTelemetryFromBinary(str(tmp_path / 'missing.bin'))


def test_read_mp4_extracts_metadata_track(tmp_path, mp4_file, caplog):
    caplog.set_level(logging.DEBUG, logger='minigte')
    video = tmp_path / 'GX010001.MP4'
    video.write_bytes(gpmd_video(mp4_file, b'GPMF-1', b'GPMF-2'))

    assert gpmf.GpmfFileReader().readRawTelemetryFromMP4(str(video)) == b'GPMF-1GPMF-2'
    assert 'track 2 (id 3, GoPro MET, 2 samples)' in caplog.text


def test_read_mp4_without_metadata_track(tmp_path, mp4_file):
    video = tmp_path / 'GX010001.MP4'
    video.write_bytes(mp4_file([VIDEO]))
    with pytest.raises(gpmf.NoTelemetryError, match="has no GoPro telemetry"):
        gpmf.GpmfFileReader().readRawTelemetryFromMP4(str(video))


def test_read_mp4_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        gpmf.GpmfFileReader().readRawTelemetryFromMP4(str(tmp_path / 'missing.MP4'))
