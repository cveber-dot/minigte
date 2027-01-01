"""Unit tests for BuildGPSPoints: GPMF data -> records -> GPS points."""

from datetime import datetime, timedelta, timezone
import logging
import struct
from types import SimpleNamespace

import pytest

from minigte import _cli as cli
from minigte._fourCC import GPSData, GPS9Data
from minigte._gpmftree import parse
from minigte._points import BuildGPSPoints, gps_records, select_gps

GPSU = datetime(2019, 2, 18, 12, 0, 0)
SCAL5 = (10000000, 10000000, 1000, 1000, 100)
SCAL9 = (10000000, 10000000, 1000, 1000, 100, 1, 1000, 100, 1)

GPS5_A = GPSData(404000000, -37000000, 650000, 5000, 600)
GPS5_B = GPSData(404000100, -37000100, 651000, 5100, 610)
EMPTY5 = GPSData(0, 0, 0, 0, 0)


def rec(fourcc, data):
    """Stand-in for a record from gps_records()."""
    return SimpleNamespace(fourCC=fourcc, data=data)


def gps9(dop=150, fix=3, secs=3600500):
    return GPS9Data(404000000, -37000000, 650000, 5000, 600, 8000, secs, dop, fix)


def gps5_stream(*items, fix=3, gpsp=None):
    records = [rec('DVNM', 'Hero7 Black'), rec('SCAL', SCAL5), rec('GPSU', GPSU)]
    if fix is not None:
        records.append(rec('GPSF', fix))
    if gpsp is not None:
        records.append(rec('GPSP', gpsp))
    records.append(rec('GPS5', list(items)))
    return records


def gps9_stream(*items):
    return [rec('DVNM', 'HERO11 Black'), rec('SCAL', SCAL9), rec('GPS9', list(items))]


def build(records, **kwargs):
    return BuildGPSPoints(records, **kwargs)


# --- records ----------------------------------------------------------------

def records_of(klv, container, *entries):
    other = container('STRM', klv('SCAL', 's', 2, 1, b'\0\7'), klv('ACCL', 's', 6, 1, bytes(6)))
    data = container('DEVC', klv('DVNM', 'c', 1, 6, b'Hero7\0'), other, container('STRM', *entries))
    return [tuple(r) for r in gps_records(select_gps(parse(data)))]


def test_records_of_a_gps5_stream(klv, container):
    assert records_of(klv, container, klv('TSMP', 'L', 4, 1, struct.pack('>L', 2)),
                      klv('GPSF', 'L', 4, 1, struct.pack('>L', 3)), klv('GPSU', 'U', 16, 1, b'190218120000.000'),
                      klv('GPSP', 'S', 2, 1, struct.pack('>H', 150)), klv('SCAL', 'l', 4, 5, struct.pack('>5l', *SCAL5)),
                      klv('GPS5', 'l', 20, 2, struct.pack('>10l', *GPS5_A, *GPS5_B))) == [
        ('DVNM', 'Hero7'), ('TSMP', 2), ('GPSF', 3), ('GPSU', GPSU), ('GPSP', 150), ('SCAL', SCAL5),
        ('GPS5', [GPS5_A, GPS5_B])]


@pytest.mark.parametrize("with_type", [True, False])
def test_records_of_a_gps9_stream(klv, container, with_type):
    compound = [klv('TYPE', 'c', 1, 9, b'lllllllSS')] if with_type else []
    assert records_of(klv, container, *compound, klv('GPS9', '?', 32, 1, struct.pack('>7l2H', *gps9()))) == [
        ('DVNM', 'Hero7'), ('GPS9', [gps9()])]


def test_gps_record_without_data_is_one_empty_point(klv, container):
    assert records_of(klv, container, klv('GPS5', 'l', 20, 0)) == [('DVNM', 'Hero7'), ('GPS5', [EMPTY5])]
    assert records_of(klv, container, klv('GPS9', '?', 32, 0)) == [('DVNM', 'Hero7'), ('GPS9', [GPS9Data(*[0] * 9)])]


# --- GPS5 -------------------------------------------------------------------

def test_gps5_points_are_scaled_and_timed():
    points, start_time, device, stats = build(gps5_stream(GPS5_A, GPS5_B))

    assert device == 'Hero7 Black'
    assert start_time == GPSU
    assert len(points) == 2
    p = points[0]
    assert (p.latitude, p.longitude, p.elevation, p.speed) == pytest.approx((40.4, -3.7, 650.0, 5.0))
    assert p.name == 'GPS5'
    assert (p.speed3d, p.fix, p.dop) == (6.0, 3, None)
    # GPS5 samples follow the GPSU timestamp every 55 ms
    assert points[0].time == GPSU
    assert points[1].time == GPSU + timedelta(milliseconds=55)
    assert stats == {'ok': 2, 'badfix': 0, 'badfixskip': 0, 'empty': 0, 'baddop': 0, 'baddopskip': 0}


def test_empty_point_does_not_shift_later_points():
    points, _, _, _ = build(gps5_stream(GPS5_A, EMPTY5, GPS5_B))
    assert [p.time - GPSU for p in points] == [timedelta(0), timedelta(milliseconds=110)]


def test_empty_points_are_dropped():
    points, _, _, stats = build(gps5_stream(EMPTY5, GPS5_A))
    assert len(points) == 1
    assert stats['empty'] == 1
    assert stats['ok'] == 1


def test_no_fix_points_are_kept_by_default():
    points, _, _, stats = build(gps5_stream(GPS5_A, fix=0))
    assert len(points) == 1
    assert (stats['badfix'], stats['badfixskip']) == (1, 0)


def test_no_fix_points_are_dropped_with_skip():
    points, _, _, stats = build(gps5_stream(GPS5_A, fix=0), skip=True)
    assert points == []
    assert (stats['badfix'], stats['badfixskip']) == (1, 1)


def test_missing_gpsf_counts_as_no_fix():
    _, _, _, stats = build(gps5_stream(GPS5_A, fix=None))
    assert stats['badfix'] == 1


def test_high_dop_points_are_kept_by_default():
    points, _, _, stats = build(gps5_stream(GPS5_A, gpsp=2500))
    assert len(points) == 1
    assert (stats['baddop'], stats['baddopskip']) == (1, 0)


def test_high_dop_points_are_dropped_with_skip_dop():
    points, _, _, stats = build(gps5_stream(GPS5_A, gpsp=2500), skipDop=True)
    assert points == []
    assert (stats['baddop'], stats['baddopskip']) == (1, 1)


def test_dop_limit_is_configurable():
    _, _, _, stats = build(gps5_stream(GPS5_A, gpsp=600), dopLimit=5)
    assert stats['baddop'] == 1


def test_device_defaults_to_unknown():
    _, _, device, _ = build([rec('SCAL', SCAL5), rec('GPSU', GPSU), rec('GPS5', [GPS5_A])])
    assert device == 'Unknown'


def test_device_is_the_one_with_the_gps_data():
    sensor = [rec('DVNM', 'SENSORB6')]
    for records in (gps5_stream(GPS5_A) + sensor, sensor + gps5_stream(GPS5_A)):
        assert build(records)[2] == 'Hero7 Black'


def test_device_without_gps_data_is_the_first_one():
    assert build([rec('DVNM', 'Hero7 Black'), rec('DVNM', 'SENSORB6')])[2] == 'Hero7 Black'


def test_no_records():
    points, start_time, device, stats = build([])
    assert (points, start_time, device) == ([], None, 'Unknown')
    assert sum(stats.values()) == 0


# --- GPS9 -------------------------------------------------------------------

def test_gps9_points_use_their_own_timestamp():
    points, start_time, device, stats = build(gps9_stream(gps9()))

    expected_time = datetime(2000, 1, 1, tzinfo=timezone.utc) + timedelta(days=8000, seconds=3600.5)
    assert device == 'HERO11 Black'
    assert len(points) == 1
    p = points[0]
    assert (p.latitude, p.longitude, p.elevation, p.speed) == pytest.approx((40.4, -3.7, 650.0, 5.0))
    assert p.name == 'GPS9'
    assert (p.speed3d, p.fix, p.dop) == (6.0, 3, 1.5)
    assert p.time == expected_time
    assert start_time == expected_time
    assert stats['ok'] == 1


def test_gps9_fix_and_dop_come_from_each_sample():
    points, _, _, stats = build(gps9_stream(gps9(fix=0), gps9(dop=2500)), skip=True, skipDop=True)
    assert points == []
    assert (stats['badfixskip'], stats['baddopskip']) == (1, 1)


def test_gps9_is_scaled_by_the_scal_of_the_file():
    records = gps9_stream(gps9(dop=150))
    records[1] = rec('SCAL', (10000000, 10000000, 2000, 1000, 100, 1, 1000, 10, 1))
    points, _, _, _ = build(records)
    assert (points[0].elevation, points[0].dop) == (325.0, 15.0)


def test_gps9_empty_sample():
    _, _, _, stats = build(gps9_stream(GPS9Data(0, 0, 0, 0, 0, 0, 0, 0, 0)))
    assert stats['empty'] == 1


def test_karma_records_are_ignored():
    """The Karma drone is not supported: its GPS records (GPRI) are not even counted."""
    points, start_time, _, stats = build([rec('SYST', b'raw'), rec('GPRI', b'raw')])
    assert (points, start_time) == ([], None)
    assert sum(stats.values()) == 0


# --- status messages ------------------------------------------------------------

def test_gpsf_change_is_reported(caplog):
    caplog.set_level(logging.INFO, logger='minigte')
    build(gps5_stream(GPS5_A, fix=3))
    assert 'GPSFIX change to 3 [lock 3D (ok)]' in caplog.text


def test_gpsp_change_is_reported(caplog):
    caplog.set_level(logging.DEBUG, logger='minigte')
    build(gps5_stream(GPS5_A, gpsp=150))
    assert 'DOP change to 1.5 [Excellent]' in caplog.text


def test_changes_are_reported_for_gps9(caplog):
    caplog.set_level(logging.DEBUG, logger='minigte')
    build(gps9_stream(gps9(), gps9(), gps9(fix=0), gps9(dop=2500)))
    assert [(r.levelname, r.getMessage()) for r in caplog.records] == [
        ('INFO', 'GPSFIX change to 3 [lock 3D (ok)]'), ('DEBUG', 'DOP change to 1.5 [Excellent]'),
        ('INFO', 'GPSFIX change to 0 [no lock (invalid GPS info)]'),
        ('INFO', 'GPSFIX change to 3 [lock 3D (ok)]'), ('DEBUG', 'DOP change to 25.0 [Poor]')]


def test_only_changes_of_gps9_are_reported_if_both_are_recorded(caplog):
    caplog.set_level(logging.DEBUG, logger='minigte')
    build(gps5_stream(GPS5_A, fix=2, gpsp=700) + gps9_stream(gps9()) + gps5_stream(GPS5_A, fix=2, gpsp=700))
    assert [r.getMessage() for r in caplog.records] == [
        'GPSFIX change to 3 [lock 3D (ok)]', 'DOP change to 1.5 [Excellent]']


@pytest.mark.parametrize("records, reason", [
    (gps5_stream(EMPTY5), 'empty'), (gps5_stream(GPS5_A, fix=0), 'GPSFIX==0'),
    (gps5_stream(GPS5_A, gpsp=2500), 'DOP>limit'), (gps9_stream(gps9(fix=0)), 'GPSFIX==0'),
    (gps9_stream(gps9(dop=2500)), 'DOP>limit')])
def test_skipped_points_are_reported_at_level_debug(caplog, records, reason):
    caplog.set_level(logging.DEBUG, logger='minigte')
    build(records, skip=True, skipDop=True)
    message, = [r for r in caplog.records if 'Skipping' in r.getMessage()]
    assert message.levelname == 'DEBUG' and reason in message.getMessage()


def test_unexpected_gpsf_value_does_not_crash(caplog):
    caplog.set_level(logging.INFO, logger='minigte')
    points, _, _, stats = build(gps5_stream(GPS5_A, fix=1))
    assert 'GPSFIX change to 1 [unknown]' in caplog.text
    # only GPSF == 0 counts as "no fix"
    assert len(points) == 1
    assert stats['badfix'] == 0


def test_print_stats(capsys):
    stats = {'ok': 3, 'badfix': 2, 'badfixskip': 1, 'empty': 1, 'baddop': 0, 'baddopskip': 0}
    cli.print_stats(stats, 'Hero7 Black', dopLimit=2.5, timeShift=5)
    out = capsys.readouterr().out
    assert 'Device: Hero7 Black' in out
    assert '- Ok:                  3' in out
    assert 'DOP>  2.5 (bad)' in out
    assert 'Total points:          7' in out
    assert 'Timestamp shifted: +5s' in out


@pytest.mark.parametrize("shift, message", [(0, None), (-5, 'Timestamp shifted: -5s')])
def test_print_stats_time_shift_message(capsys, shift, message):
    cli.print_stats({'ok': 1, 'badfix': 0, 'badfixskip': 0, 'empty': 0, 'baddop': 0, 'baddopskip': 0},
                    'Hero7 Black', timeShift=shift)
    out = capsys.readouterr().out
    if message is None:
        assert 'Timestamp shifted' not in out
    else:
        assert message in out


# --- time shift -------------------------------------------------------------------
# --time-shift X adds X seconds to every timestamp: positive values move the
# track later, negative values earlier, the same way for all GPS sources.

STREAMS = {
    'GPS5': lambda: gps5_stream(GPS5_A, GPS5_B),
    'GPS9': lambda: gps9_stream(gps9(secs=3600500), gps9(secs=3601500)),
}


@pytest.mark.parametrize("kind", STREAMS)
@pytest.mark.parametrize("shift", [10, 1.5, 0, -1.5, -10, 3600])
def test_time_shift_is_added_to_points_and_start_time(kind, shift):
    base_points, base_start, _, _ = build(STREAMS[kind]())
    points, start_time, _, stats = build(STREAMS[kind](), timeShift=shift)

    expected = timedelta(seconds=shift)
    assert len(points) == len(base_points) == stats['ok']
    assert [p.time - b.time for p, b in zip(points, base_points)] == [expected] * len(points)
    assert start_time - base_start == expected


@pytest.mark.parametrize("kind", STREAMS)
def test_start_time_is_first_point_time(kind):
    for shift in (0, 10, -10):
        points, start_time, _, _ = build(STREAMS[kind](), timeShift=shift)
        assert start_time == points[0].time


def test_positive_time_shift_moves_track_later():
    points, start_time, _, _ = build(gps5_stream(GPS5_A), timeShift=90)
    assert points[0].time == GPSU + timedelta(seconds=90)
    assert start_time == GPSU + timedelta(seconds=90)


def test_time_shift_without_gps_points():
    points, start_time, _, _ = build([rec('DVNM', 'Hero7 Black')], timeShift=10)
    assert (points, start_time) == ([], None)
