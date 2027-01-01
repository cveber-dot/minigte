"""Unit tests for GPMF stream parsing and telemetry reading (minigte.gpmf)."""

import logging

import pytest

from minigte import _gpmf as gpmf
from minigte._gpmftree import parse


# --- log_records ------------------------------------------------------------

def test_log_records_at_trace_level(klv, container, caplog):
    nodes = parse(container('DEVC', klv('DVNM', 'c', 1, 5, b'Hero7'), klv('SIUN', 'c', 4, 1, b'm/s\xb2')))
    caplog.set_level(logging.DEBUG, logger='minigte')
    gpmf.log_records(nodes)
    assert caplog.records == []
    caplog.set_level(gpmf.TRACE, logger='minigte')
    gpmf.log_records(nodes)
    assert [r.getMessage().split()[0] for r in caplog.records] == ['fourCC=DEVC', 'fourCC=DVNM', 'fourCC=SIUN']
    assert "data={[('Hero7',)]} raw=[48 65 72 6f 37]" in caplog.text
    assert caplog.text.isascii()


def test_log_records_reports_unknown_labels_once(klv, container, caplog):
    gpmf.log_records(parse(container('DEVC', klv('ZZZZ', 'c', 1, 4, b'abcd'), klv('ZZZZ', 'c', 1, 4, b'efgh'),
                                     klv('YYYY', 'L', 4, 1, b'\0\0\0\1'))))
    assert [r.levelname for r in caplog.records] == ['WARNING']
    assert 'unknown telemetry labels ignored: YYYY, ZZZZ' in caplog.text
    assert gpmf.ISSUE_URL in caplog.text


def test_log_records_accepts_labels_that_are_no_text(klv, caplog):
    gpmf.log_records(parse(klv(b'\xd8R\x11\x05', 'c', 1, 4, b'abcd')))
    assert caplog.records == []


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
