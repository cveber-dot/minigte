"""Unit tests for GPMF stream parsing and telemetry reading (minigte.gpmf)."""

from datetime import datetime
import struct

import pytest

from minigte import gpmf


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


def test_parse_verbose_prints_records(klv, capsys):
    gpmf.parseStream(klv('DVNM', 'c', 1, 5, b'Hero7'), verbose=3)
    assert 'fourCC=DVNM' in capsys.readouterr().out


def test_parse_sample_file(samples_dir):
    records = gpmf.parseStream((samples_dir / 'hero06.bin').read_bytes())
    fourccs = {r.fourCC for r in records}
    assert {'DEVC', 'DVNM', 'GPS5', 'GPSU', 'SCAL'} <= fourccs
    assert next(r.data for r in records if r.fourCC == 'DVNM') == 'Hero6 Black'


# --- GpmfFileReader ---------------------------------------------------------

class FakeFFMpegTools:
    def __init__(self, track=3, metadata=b'GPMF'):
        self.track = track
        self.metadata = metadata
        self.calls = []

    def getMetadataTrack(self, fname):
        self.calls.append(('getMetadataTrack', fname))
        return self.track, 'Stream %s' % self.track

    def getMetadata(self, track, fname):
        self.calls.append(('getMetadata', track, fname))
        return self.metadata


def test_read_binary(tmp_path):
    path = tmp_path / 'dump.bin'
    path.write_bytes(b'\x01\x02\x03')
    assert gpmf.GpmfFileReader(None).readRawTelemetryFromBinary(str(path)) == b'\x01\x02\x03'


def test_read_binary_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        gpmf.GpmfFileReader(None).readRawTelemetryFromBinary(str(tmp_path / 'missing.bin'))


def test_read_mp4_extracts_metadata_track(tmp_path):
    video = tmp_path / 'GX010001.MP4'
    video.write_bytes(b'')
    tools = FakeFFMpegTools(track=3, metadata=b'raw-gpmf')

    assert gpmf.GpmfFileReader(tools).readRawTelemetryFromMP4(str(video)) == b'raw-gpmf'
    assert tools.calls == [('getMetadataTrack', str(video)), ('getMetadata', 3, str(video))]


def test_read_mp4_without_metadata_track(tmp_path):
    video = tmp_path / 'GX010001.MP4'
    video.write_bytes(b'')
    with pytest.raises(Exception, match="doesn't have any metadata"):
        gpmf.GpmfFileReader(FakeFFMpegTools(track=None)).readRawTelemetryFromMP4(str(video))


def test_read_mp4_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        gpmf.GpmfFileReader(FakeFFMpegTools()).readRawTelemetryFromMP4(str(tmp_path / 'missing.MP4'))
