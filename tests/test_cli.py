"""Unit tests for argument parsing and output selection (minigte.cli)."""

import shutil
import struct

import pytest

from minigte import __version__, _cli as cli


# --- parseArgs --------------------------------------------------------------------

def test_defaults():
    args = cli.parseArgs(['GX010001.MP4'])
    assert args.file == 'GX010001.MP4'
    assert args.verbose is None
    assert not (args.binary or args.dump or args.skip or args.skip_dop)
    assert not (args.gpx or args.kml or args.csv)
    assert args.dop_limit == 20
    assert args.time_shift == 0


def test_all_options():
    args = cli.parseArgs(['-vv', '-b', '-s', '--skip-dop', '--dop-limit', '2.5',
                          '--time-shift', '-3', '--gpx', '--kml', '--csv', 'dump.bin'])
    assert args.verbose == 2
    assert args.binary and args.skip and args.skip_dop
    assert args.gpx and args.kml and args.csv
    assert args.dop_limit == 2.5
    assert args.time_shift == -3


def test_dump_option():
    assert cli.parseArgs(['-d', 'GX010001.MP4']).dump


def test_dump_and_binary_are_exclusive(capsys):
    with pytest.raises(SystemExit) as exc:
        cli.parseArgs(['-d', '-b', 'dump.bin'])
    assert exc.value.code == 2
    assert 'cannot be combined' in capsys.readouterr().err


def test_dop_limit_times_100_is_rejected(capsys):
    with pytest.raises(SystemExit) as exc:
        cli.parseArgs(['--skip-dop', '--dop-limit', '500', 'GX010001.MP4'])
    assert exc.value.code == 2
    assert 'real DOP such as 5' in capsys.readouterr().err


def test_file_is_required():
    with pytest.raises(SystemExit) as exc:
        cli.parseArgs([])
    assert exc.value.code == 2


def test_version(capsys):
    with pytest.raises(SystemExit) as exc:
        cli.parseArgs(['--version'])
    assert exc.value.code == 0
    assert capsys.readouterr().out.strip() == f'minigte version {__version__}'


# --- main: output selection -------------------------------------------------------

@pytest.fixture
def hero06_bin(tmp_path, samples_dir):
    path = tmp_path / 'hero06.bin'
    shutil.copyfile(samples_dir / 'hero06.bin', path)
    return path


@pytest.mark.parametrize("options, expected", [
    ([], {'gpx', 'kml', 'csv'}),
    (['--gpx'], {'gpx'}),
    (['--kml'], {'kml'}),
    (['--csv'], {'csv'}),
    (['--gpx', '--csv'], {'gpx', 'csv'}),
    (['--gpx', '--kml', '--csv'], {'gpx', 'kml', 'csv'}),
])
def test_selected_formats_are_written(hero06_bin, options, expected):
    cli.main(['-b', *options, str(hero06_bin)])
    written = {ext for ext in ('gpx', 'kml', 'csv') if hero06_bin.with_suffix('.' + ext).exists()}
    assert written == expected


def test_stats_are_printed(hero06_bin, capsys):
    cli.main(['-b', '--gpx', str(hero06_bin)])
    out = capsys.readouterr().out
    assert 'Device: Hero6 Black' in out
    assert 'GPX file created' in out


def test_successful_run_returns_0(hero06_bin):
    assert cli.main(['-b', '--gpx', str(hero06_bin)]) == 0


def test_no_gps_data_writes_nothing(tmp_path, klv, container, capsys):
    path = tmp_path / 'nogps.bin'
    path.write_bytes(container('DEVC', klv('DVNM', 'c', 1, 7, b'Camera1')))

    assert cli.main(['-b', str(path)]) == 1

    out, err = capsys.readouterr()
    assert err == ('minigte: %s contains telemetry from Camera1, but no GPS data. '
                   'Was GPS switched off on the camera?\n' % path)
    assert '-- stats' not in out
    assert sorted(p.name for p in tmp_path.iterdir()) == ['nogps.bin']


def test_no_gps_data_without_device_name(tmp_path, klv, capsys):
    path = tmp_path / 'nogps.bin'
    path.write_bytes(klv('TSMP', 'L', 4, 1, b'\0\0\0\7'))
    assert cli.main(['-b', str(path)]) == 1
    assert 'contains telemetry, but no GPS data' in capsys.readouterr().err


def test_all_points_skipped(tmp_path, klv, container, capsys):
    """GPS records present, but all rejected by -s: stats are shown, then the error."""
    gps5 = klv('GPS5', 'l', 20, 1, struct.pack('>5l', 485000000, 90000000, 500000, 0, 0))
    path = tmp_path / 'badfix.bin'
    path.write_bytes(container('DEVC', klv('DVNM', 'c', 1, 7, b'Camera1'),
                               container('STRM', klv('GPSF', 'L', 4, 1, struct.pack('>L', 0)),
                                         klv('GPSU', 'U', 16, 1, b'190218123456.789'), gps5)))

    assert cli.main(['-b', '-s', str(path)]) == 1

    out, err = capsys.readouterr()
    assert 'GPSFIX=0 (bad):      1 (skipped: 1)' in out
    assert 'contains no usable GPS points (all were skipped' in err
    assert sorted(p.name for p in tmp_path.iterdir()) == ['badfix.bin']


def test_missing_input_file(tmp_path, capsys):
    path = tmp_path / 'missing.bin'
    assert cli.main(['-b', str(path)]) == 1
    assert capsys.readouterr().err == 'minigte: %s: no such file\n' % path


def test_missing_video_file(tmp_path, capsys):
    path = tmp_path / 'missing.MP4'
    assert cli.main([str(path)]) == 1
    assert capsys.readouterr().err == 'minigte: %s: no such file\n' % path


def test_invalid_mp4_file(tmp_path, capsys):
    path = tmp_path / 'notes.MP4'
    path.write_text('About this video', encoding='utf-8')
    assert cli.main([str(path)]) == 1
    assert capsys.readouterr().err.startswith('minigte: %s is not a valid MP4 file (' % path)


def test_mp4_without_telemetry_track(tmp_path, mp4_file, capsys):
    path = tmp_path / 'edited.MP4'
    path.write_bytes(mp4_file([(b'hvc1', [b'v' * 20], 'VideoHandler'), (b'mp4a', [b'a' * 4], 'SoundHandler')]))
    for options in ([], ['-d']):
        assert cli.main([*options, str(path)]) == 1
        assert 'has no GoPro telemetry (gpmd) track' in capsys.readouterr().err
    assert sorted(p.name for p in tmp_path.iterdir()) == ['edited.MP4']


def test_verbosity(hero06_bin, capsys):
    def output(*options):
        assert cli.main(['-b', '--gpx', *options, str(hero06_bin)]) == 0
        return capsys.readouterr().out

    out = output()
    assert 'GPSFIX change to' in out
    assert 'Reading binary file' not in out
    assert 'DOP change to' not in out
    out = output('-v')
    assert 'Reading binary file' in out
    assert 'DOP change to' in out
    assert 'fourCC=' not in out
    assert 'fourCC=GPS5' in output('-vvv')
    # nothing of the previous runs is left behind
    assert 'Reading binary file' not in output()
