"""Unit tests for the public API (names exported by the minigte package)."""

from datetime import timedelta, timezone
import inspect
import logging
from pathlib import Path
import struct
import subprocess
import sys

import pandas as pd
import pytest

import minigte


SAMPLES = ['fusion', 'hero05', 'hero06+ble', 'hero06', 'hero07', 'hero11', 'hero13']
COLUMNS = ['time', 'latitude', 'longitude', 'elevation', 'speed', 'speed3d', 'fix', 'dop', 'source']


@pytest.fixture
def badfix_bin(tmp_path, klv, container):
    """A dump with a single GPS5 point, recorded without GPS fix."""
    path = tmp_path / 'badfix.bin'
    path.write_bytes(container('DEVC', klv('DVNM', 'c', 1, 7, b'Camera1'),
                               container('STRM', klv('GPSF', 'L', 4, 1, struct.pack('>L', 0)),
                                         klv('GPSU', 'U', 16, 1, b'190218123456.789'),
                                         klv('SCAL', 'l', 4, 5, struct.pack('>5l', 10000000, 10000000, 1000, 1000, 100)),
                                         klv('GPS5', 'l', 20, 1, struct.pack('>5l', 485000000, 90000000, 500000, 0, 0)))))
    return path


# --- package namespace ------------------------------------------------------------

def run_in_new_interpreter(code):
    # python -c imports from the working directory first: use the minigte tested here,
    # not another one installed in the environment
    source_dir = Path(minigte.__file__).parents[1]
    return subprocess.run([sys.executable, '-c', code], cwd=source_dir,
                          capture_output=True, text=True, check=True).stdout


def test_only_public_names_are_visible():
    # in a new interpreter: other tests import the internal modules
    code = "import minigte; print(*sorted(n for n in dir(minigte) if not n.startswith('_')))"
    out = run_in_new_interpreter(code)
    assert out.split() == sorted(minigte.__all__)


def test_pandas_is_not_imported_until_needed():
    code = "import sys, minigte; print('pandas' in sys.modules)"
    out = run_in_new_interpreter(code)
    assert out.strip() == 'False'


@pytest.mark.parametrize("name", minigte.__all__)
def test_public_names_do_not_mention_internal_modules(name):
    assert getattr(minigte, name).__module__ == 'minigte'


@pytest.mark.parametrize("name", ['MP4Error', 'NoTelemetryError', 'NoGPSDataError'])
def test_errors_have_a_common_base(name):
    assert issubclass(getattr(minigte, name), minigte.MinigteError)


# --- read_gps ---------------------------------------------------------------------

def test_read_gps(samples_dir):
    track = minigte.read_gps(samples_dir / 'hero06.bin', binary=True)
    assert track.device == 'Hero6 Black'
    assert len(track.points) == track.stats['ok'] > 0
    assert (track.points[0].latitude, track.points[0].longitude) == (33.126515, -117.3271676)


@pytest.mark.parametrize("sample", SAMPLES)
def test_all_times_are_utc(samples_dir, sample):
    track = minigte.read_gps(samples_dir / f'{sample}.bin', binary=True)
    assert track.start_time.tzinfo is timezone.utc
    assert {p.time.tzinfo for p in track.points} == {timezone.utc}


def test_only_gps9_points_if_both_are_recorded(samples_dir):
    track = minigte.read_gps(samples_dir / 'hero11.bin', binary=True)
    assert {p.name for p in track.points} == {'GPS9'}


def test_time_shift(samples_dir):
    base = minigte.read_gps(samples_dir / 'hero06.bin', binary=True)
    shifted = minigte.read_gps(samples_dir / 'hero06.bin', binary=True, time_shift=-1.5)
    assert shifted.points[0].time - base.points[0].time == timedelta(seconds=-1.5)


def test_skip_bad_fix(badfix_bin):
    assert len(minigte.read_gps(badfix_bin, binary=True).points) == 1
    track = minigte.read_gps(badfix_bin, binary=True, skip_bad_fix=True)
    assert track.points == []
    assert track.stats['badfixskip'] == 1


def test_skip_high_dop(samples_dir):
    track = minigte.read_gps(samples_dir / 'hero11.bin', binary=True, skip_high_dop=True, dop_limit=300)
    assert track.stats['baddopskip'] == track.stats['baddop'] > 0


def test_api_is_silent_but_logs(samples_dir, capfd, caplog):
    with caplog.at_level(logging.INFO, logger='minigte'):
        minigte.read_gps(samples_dir / 'hero06.bin', binary=True)
    assert capfd.readouterr() == ('', '')
    assert 'GPSFIX change to' in caplog.text


# --- MP4 files and errors -----------------------------------------------------------

def test_mp4_and_dump_give_the_same_track(tmp_path, samples_dir, mp4_file):
    raw = (samples_dir / 'hero06.bin').read_bytes()
    video = tmp_path / 'GX010001.MP4'
    video.write_bytes(mp4_file([(b'gpmd', [raw], 'GoPro MET')]))
    assert minigte.read_telemetry(video) == raw
    assert minigte.read_gps(video).to_gpx() == minigte.read_gps(samples_dir / 'hero06.bin', binary=True).to_gpx()


@pytest.mark.parametrize("read", [minigte.read_telemetry, minigte.read_gps, minigte.read_dataframe])
def test_errors(tmp_path, mp4_file, read):
    with pytest.raises(FileNotFoundError):
        read(tmp_path / 'missing.MP4')
    path = tmp_path / 'video.MP4'
    path.write_text('About this video', encoding='utf-8')
    with pytest.raises(minigte.MP4Error):
        read(path)
    path.write_bytes(mp4_file([(b'hvc1', [b'v' * 20], 'VideoHandler')]))
    with pytest.raises(minigte.NoTelemetryError):
        read(path)


def test_gps_switched_off(samples_dir):
    with pytest.raises(minigte.NoGPSDataError, match='MISSION 1 PRO, but no GPS data'):
        minigte.read_gps(samples_dir / 'Mission1Pro_motionlapse_GPSOff.bin', binary=True)


# --- text output --------------------------------------------------------------------

@pytest.mark.parametrize("ext", ['gpx', 'kml', 'csv'])
def test_text_output(tmp_path, samples_dir, ext):
    write = getattr(minigte.read_gps(samples_dir / 'hero06.bin', binary=True), f'to_{ext}')
    path = tmp_path / f'out.{ext}'
    text = write()
    assert write(path) == text
    assert path.read_text(encoding='utf-8') == text.replace('\r\n', '\n')
    assert b'\r\r\n' not in path.read_bytes()


# --- DataFrame ------------------------------------------------------------------------

@pytest.mark.parametrize("sample", SAMPLES)
def test_dataframe_matches_csv(samples_dir, sample):
    df = minigte.read_dataframe(samples_dir / f'{sample}.bin', binary=True)
    expected = pd.read_csv(samples_dir / f'{sample}.csv', parse_dates=['time'], keep_default_na=False)

    assert list(df.columns) == COLUMNS
    assert str(df['time'].dt.tz) == 'UTC'
    assert df['source'].tolist() == expected['name'].tolist()
    for column in ('time', 'latitude', 'longitude', 'elevation', 'speed'):
        assert df[column].tolist() == expected[column].tolist(), column


def test_read_dataframe_has_the_options_of_read_gps():
    assert inspect.signature(minigte.read_dataframe) == inspect.signature(minigte.read_gps)


@pytest.mark.parametrize("options", [
    {'skip_bad_fix': True},
    {'skip_high_dop': True, 'dop_limit': 300},
    {'time_shift': -5},
])
def test_read_dataframe_passes_the_options_on(samples_dir, options):
    path = samples_dir / 'hero06+ble.bin'  # has points without fix and with a high DOP
    df = minigte.read_dataframe(path, binary=True, **options)
    assert df.equals(minigte.read_gps(path, binary=True, **options).to_dataframe())
    assert not df.equals(minigte.read_dataframe(path, binary=True))


@pytest.mark.parametrize("sample, speed3d, fix, dop", [('hero07', 0.14, 3, 154), ('hero11', 1.46, 3, 396)])
def test_dataframe_quality_columns(samples_dir, sample, speed3d, fix, dop):
    first = minigte.read_dataframe(samples_dir / f'{sample}.bin', binary=True).iloc[0]
    assert (first['speed3d'], first['fix'], first['dop']) == (speed3d, fix, dop)


@pytest.mark.parametrize("sample", ['hero06+ble', 'hero07', 'hero11', 'hero13'])
def test_filtering_the_dataframe_equals_skip_options(samples_dir, sample):
    path = samples_dir / f'{sample}.bin'
    df = minigte.read_dataframe(path, binary=True)
    filtered = df[(df['fix'] != 0) & (df['dop'] <= 300)]
    skipped = minigte.read_dataframe(path, binary=True, skip_bad_fix=True, skip_high_dop=True, dop_limit=300)
    # skipping also changes the times of the GPS5 points that follow a skipped one
    columns = [c for c in COLUMNS if c != 'time']
    assert filtered[columns].reset_index(drop=True).equals(skipped[columns])


def test_dataframe_without_points_keeps_columns_and_types(samples_dir, badfix_bin):
    empty = minigte.read_dataframe(badfix_bin, binary=True, skip_bad_fix=True)
    full = minigte.read_dataframe(badfix_bin, binary=True)
    assert len(empty) == 0 and len(full) == 1
    assert [t.kind for t in empty.dtypes] == [t.kind for t in full.dtypes]
    assert str(empty['time'].dt.tz) == 'UTC'
