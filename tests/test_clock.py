"""Unit tests for the date and time of the time stamps (minigte._clock and the column datetime)."""

from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import minigte
from minigte._clock import fit_clock, to_datetime
from minigte._table import build_table


START = datetime(2026, 8, 16, 12, 0, tzinfo=timezone.utc)
# All samples of cameras with GPS9, including local ones that are not in the repository
WITH_GPS9 = sorted(p for name in ('hero11', 'hero13', 'Mission1Pro') for p in (Path(__file__).parents[1] / 'samples').glob(f'{name}*.bin')
                   if 'GPSOff' not in p.name)


def points(duration, drift=0.0, jitter=(0,), start=0.02):
    """GPS points every 0.5 s with the given drift; the jitter (ms) is repeated."""
    stmp = np.arange(start, duration, 0.5)
    return [(float(s), START + timedelta(seconds=float(s) * (1 + drift), milliseconds=jitter[i % len(jitter)]), 3, 1.5)
            for i, s in enumerate(stmp)]


def error_ms(clock, stmp, drift=0.0):
    """Deviation of the calculated from the true time."""
    result = to_datetime(clock, pd.Series([float(stmp)]))[0]
    return (result - (START + timedelta(seconds=stmp * (1 + drift)))).total_seconds() * 1000


# --- fit_clock ----------------------------------------------------------------------

@pytest.mark.parametrize("drift", [0, -60e-6, 100e-6])
def test_offset_and_drift(drift):
    clock = fit_clock(points(600, drift))
    assert clock[2] == pytest.approx(drift, abs=1e-7)
    for stmp in (0, 300, 600, 3600):
        assert error_ms(clock, stmp, drift) == pytest.approx(0, abs=0.5)


def test_outliers_do_not_matter():
    data = points(600, -60e-6)
    for i, shift in ((0, -400), (1, -300), (-1, -400), (500, 1000)):
        data[i] = (data[i][0], data[i][1] + timedelta(milliseconds=shift), 3, 1.5)
    assert abs(error_ms(fit_clock(data), 600, -60e-6)) < 1


def test_middle_of_two_levels():
    """The HERO13 alternates between two levels."""
    assert error_ms(fit_clock(points(300, jitter=(0, 95))), 150) == pytest.approx(47.5, abs=2)


def test_gap_is_bridged():
    data = [p for p in points(1200, -40e-6, jitter=(0, 5, -5, 100)) if not 200 < p[0] < 1000]
    assert error_ms(fit_clock(data), 600, -40e-6) == pytest.approx(25, abs=3)  # 25: mean of the jitter


def test_no_drift_correction_for_short_recordings():
    assert fit_clock(points(119, 100e-6))[2] == 0
    assert fit_clock(points(121, 100e-6))[2] == pytest.approx(100e-6, abs=1e-6)


def test_implausible_drift_is_ignored():
    assert fit_clock(points(300, 1000e-6))[2] == 0


def test_only_good_points_are_used():
    good = points(60)
    bad = [(s, t + timedelta(hours=1), fix, dop) for s, t, _, _ in points(60) for fix, dop in ((0, 1.5), (2, 1.5), (3, 5.0))]
    missing = [(None, START, 3, 1.5), (1.0, None, 3, 1.5), (1.0, START, None, 1.5), (1.0, START, 3, None)]
    assert abs(error_ms(fit_clock(good + bad + missing), 30)) < 1
    assert fit_clock(bad + missing) is None


def test_too_few_points():
    assert fit_clock([]) is None
    assert fit_clock(points(2)) is None
    assert to_datetime(None, pd.Series([1.0, 2.0])).isna().all()


def test_long_recordings_are_fast_enough():
    clock = fit_clock(points(36000, -50e-6, jitter=(0, 3, -3)))  # 72,000 points
    assert abs(error_ms(clock, 36000, -50e-6)) < 5


# --- column datetime ------------------------------------------------------------------

@pytest.fixture(scope='module', params=WITH_GPS9, ids=lambda p: p.stem)
def table(request):
    return minigte.read_dataframe(request.param, binary=True, tags=['GPS9', 'SHUT'])


def test_datetime_agrees_with_the_gps_time(table):
    assert list(table.columns[:2]) == ['STMP', 'datetime']
    assert str(table['datetime'].dtype) == 'datetime64[us, UTC]'
    assert table['datetime'].notna().all() and table['datetime'].is_monotonic_increasing
    good = table[(table['GPS9_fix'] == 3) & (table['GPS9_dop'] < 5)]
    difference = (good['GPS9_time'] - good['datetime']).dt.total_seconds()
    assert abs(difference.median()) < 0.05
    assert (difference.abs() < 0.11).mean() > 0.85


def test_a_gps_gap_hardly_changes_the_datetime(table):
    gps = table[table['GPS9_time'].notna()]
    data = list(zip(gps['STMP'], [t.to_pydatetime() for t in gps['GPS9_time']],
                    gps['GPS9_fix'], gps['GPS9_dop']))
    n = len(data)
    clock = fit_clock(data[:n // 5] + data[-n // 5:])
    difference = (to_datetime(clock, table['STMP']) - table['datetime']).dt.total_seconds()
    assert difference.abs().max() < 0.05


def test_datetime_does_not_depend_on_the_tags(samples_dir):
    file = samples_dir / 'Mission1Pro_stationarylapse.bin'
    images = minigte.read_dataframe(file, binary=True, tags=['SHUT'])
    assert list(images.columns) == ['STMP', 'datetime', 'SHUT']
    everything = minigte.read_dataframe(file, binary=True, tags='all')
    expected = everything[everything['SHUT'].notna()]
    assert images['datetime'].tolist() == expected['datetime'].tolist()
    assert images['datetime'].diff().dropna().dt.total_seconds().tolist() == pytest.approx([0.5] * 582, abs=0.001)


@pytest.mark.parametrize("sample", ['Mission1Pro_motionlapse_GPSOff', 'hero07'])
def test_datetime_is_empty_without_gps_or_time_stamps(samples_dir, sample):
    df = minigte.read_dataframe(samples_dir / f'{sample}.bin', binary=True, tags='all')
    assert df['datetime'].isna().all()
    assert str(df['datetime'].dtype) == 'datetime64[us, UTC]'


def test_gps5_is_used_without_gps9(samples_dir):
    data = (samples_dir / 'hero11.bin').read_bytes()
    both = build_table(data, ['SHUT'])
    gps5 = build_table(data.replace(b'GPS9', b'GPSX'), ['SHUT'])
    difference = (gps5['datetime'] - both['datetime']).dt.total_seconds()
    assert difference.abs().max() < 0.25
