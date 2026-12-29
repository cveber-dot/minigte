from pathlib import Path
import shutil

import pytest

from minigte import _cli as cli, _gpmf as gpmf


@pytest.mark.parametrize("sample_bin", ['fusion.bin',
                                        'hero05.bin',
                                        'hero06+ble.bin',
                                        'hero06.bin',
                                        'hero07.bin',
                                        'hero11.bin',
                                        'hero13.bin',
                                        'Mission1Pro_motionlapse.bin',
                                        'Mission1Pro_stationarylapse.bin'])
def test_sample_set(tmp_path: Path, samples_dir: Path, sample_bin: str):
    sample_path = samples_dir / sample_bin

    # Outputs are written next to the input file, so work on a copy in tmp_path
    # to avoid overwriting the reference files in samples/.
    input_path = tmp_path / sample_bin
    shutil.copyfile(sample_path, input_path)

    cli.main(['-b', str(input_path)])

    for ext in ('gpx', 'kml', 'csv'):
        expected = sample_path.with_suffix('.' + ext).read_text(encoding='utf-8')
        result = input_path.with_suffix('.' + ext).read_text(encoding='utf-8')
        assert expected == result, f'{sample_bin} {ext}'


def test_output_prefix_strips_mp4_suffix(tmp_path: Path, samples_dir: Path, monkeypatch):
    sample_path = samples_dir / 'hero06.bin'
    video = tmp_path / 'GX010159.MP4'
    video.write_bytes(b'')  # content is irrelevant: telemetry reading is stubbed

    monkeypatch.setattr(gpmf.GpmfFileReader, 'readRawTelemetryFromMP4',
                        lambda self, fname: sample_path.read_bytes())

    cli.main([str(video)])

    for ext in ('gpx', 'kml', 'csv'):
        assert (tmp_path / f'GX010159.{ext}').exists(), ext
    assert not (tmp_path / 'GX010159.bin').exists()


def test_dump_writes_only_bin(tmp_path: Path, samples_dir: Path, monkeypatch):
    sample_path = samples_dir / 'hero06.bin'
    video = tmp_path / 'GX010159.MP4'
    video.write_bytes(b'')

    monkeypatch.setattr(gpmf.GpmfFileReader, 'readRawTelemetryFromMP4',
                        lambda self, fname: sample_path.read_bytes())

    cli.main(['-d', str(video)])

    assert (tmp_path / 'GX010159.bin').read_bytes() == sample_path.read_bytes()
    for ext in ('gpx', 'kml', 'csv'):
        assert not (tmp_path / f'GX010159.{ext}').exists(), ext


def test_gps_off_sample(tmp_path: Path, samples_dir: Path, capsys):
    """Recorded on a Mission 1 Pro with GPS switched off: telemetry, but no GPS records."""
    input_path = tmp_path / 'Mission1Pro_motionlapse_GPSOff.bin'
    shutil.copyfile(samples_dir / input_path.name, input_path)

    assert cli.main(['-b', str(input_path)]) == 1

    out, err = capsys.readouterr()
    assert out == ''
    assert err.splitlines() == [
        'Warning: unknown telemetry labels ignored: EVTG, GPDH, GPDP '
        '(please report them at https://github.com/cveber-dot/minigte/issues)',
        'minigte: %s contains telemetry from MISSION 1 PRO, but no GPS data. '
        'Was GPS switched off on the camera?' % input_path,
    ]
    assert sorted(p.name for p in tmp_path.iterdir()) == [input_path.name]
