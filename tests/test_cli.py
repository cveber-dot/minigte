"""Unit tests for argument parsing and output selection (minigte.cli)."""

import shutil

import pytest

from minigte import cli, __version__


# --- parseArgs --------------------------------------------------------------------

def test_defaults():
    args = cli.parseArgs(['GX010001.MP4'])
    assert args.file == 'GX010001.MP4'
    assert args.verbose is None
    assert not (args.binary or args.dump or args.skip or args.skip_dop)
    assert not (args.gpx or args.kml or args.csv)
    assert args.dop_limit == 2000
    assert args.time_shift == 0


def test_all_options():
    args = cli.parseArgs(['-vv', '-b', '-s', '--skip-dop', '--dop-limit', '500',
                          '--time-shift', '-3', '--gpx', '--kml', '--csv', 'dump.bin'])
    assert args.verbose == 2
    assert args.binary and args.skip and args.skip_dop
    assert args.gpx and args.kml and args.csv
    assert args.dop_limit == 500
    assert args.time_shift == -3


def test_dump_option():
    assert cli.parseArgs(['-d', 'GX010001.MP4']).dump


def test_dump_and_binary_are_exclusive(capsys):
    with pytest.raises(SystemExit) as exc:
        cli.parseArgs(['-d', '-b', 'dump.bin'])
    assert exc.value.code == 2
    assert 'cannot be combined' in capsys.readouterr().err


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


def test_no_gps_data_writes_nothing(tmp_path, klv, container, capsys):
    path = tmp_path / 'nogps.bin'
    path.write_bytes(container('DEVC', klv('DVNM', 'c', 1, 7, b'Camera1')))

    cli.main(['-b', str(path)])

    assert "Can't create file. No GPS info" in capsys.readouterr().out
    assert sorted(p.name for p in tmp_path.iterdir()) == ['nogps.bin']


def test_missing_input_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        cli.main(['-b', str(tmp_path / 'missing.bin')])
