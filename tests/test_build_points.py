"""Unit tests for cli.BuildGPSPoints: KLV records -> GPS points."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from minigte import cli
from minigte.fourCC import GPSData, GPS9Data, KARMAGPSData, SYSTData

GPSU = datetime(2019, 2, 18, 12, 0, 0)
SCAL5 = (10000000, 10000000, 1000, 1000, 100)
SCAL9 = (10000000, 10000000, 1000, 1000, 100, 1, 1000, 100, 1)
SCAL_KARMA = (1000000, 10000000, 10000000, 1000, 100, 100, 100, 100, 1, 1)

GPS5_A = GPSData(404000000, -37000000, 650000, 5000, 600)
GPS5_B = GPSData(404000100, -37000100, 651000, 5100, 610)
EMPTY5 = GPSData(0, 0, 0, 0, 0)


def rec(fourcc, data):
    """Stand-in for a parsed KLVData record."""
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


def karma_stream():
    return [rec('DVNM', 'GoPro Karma'),
            rec('SCAL', (1000000, 1000)),
            rec('SYST', SYSTData(5000000, 1600000000000)),
            rec('SCAL', SCAL_KARMA),
            rec('GPSF', 3),
            rec('GPRI', KARMAGPSData(0, 404000000, -37000000, 650000, 500, 600, 0, 0, 0, 0))]


def build(records, **kwargs):
    return cli.BuildGPSPoints(records, **kwargs)


# --- GPS5 -------------------------------------------------------------------

def test_gps5_points_are_scaled_and_timed():
    points, start_time, device, stats = build(gps5_stream(GPS5_A, GPS5_B))

    assert device == 'Hero7 Black'
    assert start_time == GPSU
    assert len(points) == 2
    p = points[0]
    assert (p.latitude, p.longitude, p.elevation, p.speed) == pytest.approx((40.4, -3.7, 650.0, 5.0))
    assert p.name == 'GPS5'
    # GPS5 samples are spread at 18 Hz from the GPSU timestamp
    assert points[0].time == GPSU
    assert points[1].time == GPSU + timedelta(seconds=1 / 18.0)
    assert stats == {'ok': 2, 'badfix': 0, 'badfixskip': 0, 'empty': 0, 'baddop': 0, 'baddopskip': 0}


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
    _, _, _, stats = build(gps5_stream(GPS5_A, gpsp=600), dopLimit=500)
    assert stats['baddop'] == 1


def test_device_defaults_to_unknown():
    _, _, device, _ = build([rec('SCAL', SCAL5), rec('GPSU', GPSU), rec('GPS5', [GPS5_A])])
    assert device == 'Unknown'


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
    assert p.time == expected_time
    assert start_time == expected_time
    assert stats['ok'] == 1


def test_gps9_fix_and_dop_come_from_each_sample():
    points, _, _, stats = build(gps9_stream(gps9(fix=0), gps9(dop=2500)), skip=True, skipDop=True)
    assert points == []
    assert (stats['badfixskip'], stats['baddopskip']) == (1, 1)


def test_gps9_empty_sample():
    _, _, _, stats = build(gps9_stream(GPS9Data(0, 0, 0, 0, 0, 0, 0, 0, 0)))
    assert stats['empty'] == 1


# --- Karma (GPRI + SYST) ------------------------------------------------------

def test_karma_points_use_syst_time():
    points, _, device, stats = build(karma_stream())
    assert device == 'GoPro Karma'
    assert len(points) == 1
    p = points[0]
    assert (p.latitude, p.longitude, p.elevation) == pytest.approx((40.4, -3.7, 650.0))
    assert p.time == datetime.fromtimestamp(1600000000, tz=timezone.utc)
    assert stats['ok'] == 1


def test_karma_point_without_syst_is_ignored():
    records = [r for r in karma_stream() if r.fourCC != 'SYST']
    points, _, _, _ = build(records)
    assert points == []


def test_karma_empty_point():
    records = karma_stream()[:-1] + [rec('GPRI', KARMAGPSData(0, 0, 0, 0, 0, 0, 0, 0, 0, 0))]
    _, _, _, stats = build(records)
    assert stats['empty'] == 1


# --- status messages ------------------------------------------------------------

def test_gpsf_change_is_reported(capsys):
    build(gps5_stream(GPS5_A, fix=3))
    assert 'GPSFIX change to 3 [lock 3D (ok)]' in capsys.readouterr().out


def test_gpsp_change_is_reported(capsys):
    build(gps5_stream(GPS5_A, gpsp=150))
    assert 'GPSP change to 150 [Excellent]' in capsys.readouterr().out


def test_unexpected_gpsf_value_does_not_crash(capsys):
    points, _, _, stats = build(gps5_stream(GPS5_A, fix=1))
    assert 'GPSFIX change to 1 [unknown]' in capsys.readouterr().out
    # only GPSF == 0 counts as "no fix"
    assert len(points) == 1
    assert stats['badfix'] == 0


def test_print_stats(capsys):
    stats = {'ok': 3, 'badfix': 2, 'badfixskip': 1, 'empty': 1, 'baddop': 0, 'baddopskip': 0}
    cli.print_stats(stats, 'Hero7 Black', dopLimit=500, timeShift=5)
    out = capsys.readouterr().out
    assert 'Device: Hero7 Black' in out
    assert '- Ok:                  3' in out
    assert 'GPSP> 500 (bad)' in out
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
    'Karma': karma_stream,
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
