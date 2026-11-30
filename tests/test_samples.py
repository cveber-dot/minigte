from pathlib import Path
from minigte import cli
import os
import shutil
import pytest

dir_path = os.path.dirname(os.path.realpath(__file__)) + '/'


class Args(object):
    def __init__(self):
        self.binary = False
        self.dump = False
        self.skip = False
        self.skip_dop = False
        self.dop_limit = 2000
        self.verbose = 0
        self.file = None
        self.gpx = False
        self.kml = False
        self.csv = False
        self.time_shift = 0


@pytest.mark.parametrize("sample_bin", ['fusion.bin',
                                        'hero05.bin',
                                        'hero06+ble.bin',
                                        'hero06.bin',
                                        'hero07.bin',
                                        'hero11.bin',
                                        'hero13.bin',
                                        'karma.bin'])
def test_sample_set(tmp_path: Path, sample_bin: str):

    samples_dir = Path(dir_path) / '..' / 'samples'
    sample_path = (samples_dir / sample_bin).resolve()

    # Outputs are written next to the input file, so work on a copy in tmp_path
    # to avoid overwriting the reference files in samples/.
    input_path = tmp_path / sample_bin
    shutil.copyfile(sample_path, input_path)

    args = Args()
    args.file = str(input_path)
    args.binary = True
    cli.main_core(args)

    for ext in ('gpx', 'kml', 'csv'):
        expected = sample_path.with_suffix('.' + ext).read_text(encoding='utf-8')
        result = input_path.with_suffix('.' + ext).read_text(encoding='utf-8')
        assert expected == result, f'{sample_bin} {ext}'


def test_output_prefix_strips_mp4_suffix(tmp_path: Path, monkeypatch):
    sample_path = (Path(dir_path) / '..' / 'samples' / 'hero06.bin').resolve()
    video = tmp_path / 'GX010159.MP4'
    video.write_bytes(b'')  # content is irrelevant: telemetry reading is stubbed

    monkeypatch.setattr(cli.gpmf.GpmfFileReader, 'readRawTelemetryFromMP4',
                        lambda self, fname: sample_path.read_bytes())

    args = Args()
    args.file = str(video)
    cli.main_core(args)

    for ext in ('gpx', 'kml', 'csv'):
        assert (tmp_path / f'GX010159.{ext}').exists(), ext
    assert not (tmp_path / 'GX010159.bin').exists()


def test_dump_writes_only_bin(tmp_path: Path, monkeypatch):
    sample_path = (Path(dir_path) / '..' / 'samples' / 'hero06.bin').resolve()
    video = tmp_path / 'GX010159.MP4'
    video.write_bytes(b'')

    monkeypatch.setattr(cli.gpmf.GpmfFileReader, 'readRawTelemetryFromMP4',
                        lambda self, fname: sample_path.read_bytes())

    args = Args()
    args.file = str(video)
    args.dump = True
    cli.main_core(args)

    assert (tmp_path / 'GX010159.bin').read_bytes() == sample_path.read_bytes()
    for ext in ('gpx', 'kml', 'csv'):
        assert not (tmp_path / f'GX010159.{ext}').exists(), ext
