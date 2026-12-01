"""Unit tests for the ffmpeg/ffprobe wrapper (minigte.ffmpegtools). No ffmpeg needed."""

import json
import subprocess

import pytest

from minigte import ffmpegtools
from minigte.ffmpegtools import FFMpegTools, Version


# --- to_int -----------------------------------------------------------------

@pytest.mark.parametrize("value, expected", [('42', 42), (7, 7), ('g7d49', None), (None, None)])
def test_to_int(value, expected):
    assert ffmpegtools.to_int(value) == expected


# --- parse_version ------------------------------------------------------------

@pytest.mark.parametrize("first_line, expected", [
    ('ffmpeg version 4.3.1 Copyright (c) 2000-2020 the FFmpeg developers', Version(4, 3, 1)),
    ('ffmpeg version 2.1.3 Copyright (c) 2000-2020 the FFmpeg developers', Version(2, 1, 3)),
    ('ffmpeg version 7.1-full_build-www.gyan.dev Copyright (c) 2000-2024', Version(7, 1, 0)),
    ('ffmpeg version N-109745-g7d49fef8b4 Copyright (c) 2000-2023', Version(4, 109745, 0)),
    ('ffmpeg version N-109674-gc0bc804e55-20230127 Copyright (c) 2000-2023', Version(109674, 0, 20230127)),
    ('ffmpeg version 2023-01-25-git-2c3107c3e9-essentials_build-www.gyan.dev Copyright', Version(2023, 1, 25)),
    ('FFMPEG VERSION 5.0.1', Version(5, 0, 1)),
])
def test_parse_version(first_line, expected):
    assert ffmpegtools.parse_version(first_line + '\nbuilt with gcc 12\n') == expected


@pytest.mark.parametrize("text", ['', 'not ffmpeg at all', 'ffmpeg version 6'])
def test_parse_version_unrecognised(text):
    assert ffmpegtools.parse_version(text) == Version(0, 0, 0)


# --- parse_gpmd_stream_json ---------------------------------------------------

def ffprobe_json(*streams):
    return json.dumps({'streams': list(streams)})


VIDEO = {'index': 0, 'codec_name': 'h264', 'codec_type': 'video', 'codec_tag_string': 'avc1'}
TMCD = {'index': 2, 'codec_type': 'data', 'codec_tag_string': 'tmcd'}
GPMD = {'index': 3, 'codec_name': 'bin_data', 'codec_type': 'data', 'codec_tag_string': 'gpmd'}


def test_json_finds_gpmd_stream():
    assert ffmpegtools.parse_gpmd_stream_json(ffprobe_json(VIDEO, TMCD, GPMD)) == (3, 'Stream 3[3], bin_data (gpmd)')


def test_json_accepts_bytes():
    assert ffmpegtools.parse_gpmd_stream_json(ffprobe_json(GPMD).encode('utf-8'))[0] == 3


@pytest.mark.parametrize("text", [ffprobe_json(VIDEO, TMCD), ffprobe_json(), '{}',
                                  ffprobe_json({'index': 1, 'codec_type': 'audio'})])
def test_json_without_gpmd_stream(text):
    assert ffmpegtools.parse_gpmd_stream_json(text) == (None, None)


# --- parse_gpmd_stream_text ---------------------------------------------------

FFPROBE_TEXT = """Input #0, mov,mp4,m4a,3gp,3g2,mj2, from 'GH010039.MP4':
    Stream #0:0(eng): Video: h264 (High) (avc1 / 0x31637661), yuvj420p, 1920x1080
    Stream #0:1(eng): Audio: aac (LC) (mp4a / 0x6134706D), 48000 Hz, stereo, fltp, 189 kb/s (default)
    Stream #0:2(eng): Data: none (tmcd / 0x64636D74), 0 kb/s (default)
{gpmd_line}
    Stream #0:4(eng): Data: none (fdsc / 0x63736466), 12 kb/s (default)
"""


@pytest.mark.parametrize("gpmd_line, track", [
    ('    Stream #0:3(eng): Data: none (gpmd / 0x646D7067), 29 kb/s (default)', 3),
    ('    Stream #0:3(eng): Data: bin_data (gpmd / 0x646D7067), 29 kb/s (default)', 3),
    ('    Stream #0:2[0x3](eng): Data: bin_data (gpmd / 0x646D7067), 29 kb/s (default)', 2),
])
def test_text_finds_gpmd_stream(gpmd_line, track):
    index, info = ffmpegtools.parse_gpmd_stream_text(FFPROBE_TEXT.format(gpmd_line=gpmd_line))
    assert index == track
    assert info.endswith('(gpmd')


def test_text_without_gpmd_stream():
    assert ffmpegtools.parse_gpmd_stream_text(FFPROBE_TEXT.format(gpmd_line='')) == (None, None)


# --- FFMpegTools --------------------------------------------------------------

@pytest.fixture
def no_subprocess(monkeypatch):
    def fail(*args, **kwargs):
        raise AssertionError('subprocess.run must not be called')
    monkeypatch.setattr(subprocess, 'run', fail)


def test_default_commands(no_subprocess):
    tools = FFMpegTools()
    assert (tools.ffmpeg, tools.ffprobe) == ('ffmpeg', 'ffprobe')


def test_custom_commands(no_subprocess):
    tools = FFMpegTools(ffprobe='/opt/ff/ffprobe', ffmpeg='/opt/ff/ffmpeg')
    assert (tools.ffmpeg, tools.ffprobe) == ('/opt/ff/ffmpeg', '/opt/ff/ffprobe')


class RecordingTools(FFMpegTools):
    """FFMpegTools with canned command output instead of subprocess calls."""

    def __init__(self, version_text='ffmpeg version 4.3.1', probe_json=None, probe_text='', metadata=b''):
        super().__init__()
        self.version_text = version_text
        self.probe_json = probe_json
        self.probe_text = probe_text
        self.metadata = metadata
        self.calls = []

    def runCmdRaw(self, cmd, args):
        self.calls.append((cmd, args))
        if args == ['-version']:
            return self.version_text.encode('utf-8')
        if cmd == self.ffprobe:
            return self.probe_json.encode('utf-8')
        return self.metadata

    def runCmd(self, cmd, args):
        self.calls.append((cmd, args))
        return self.probe_text


def test_version_is_read_lazily_and_cached():
    tools = RecordingTools(version_text='ffmpeg version 5.1.2 Copyright')
    assert tools.calls == []
    assert tools.version == Version(5, 1, 2)
    assert tools.version == Version(5, 1, 2)
    assert tools.calls == [('ffmpeg', ['-version'])]


@pytest.mark.parametrize("version_text, use_json", [
    ('ffmpeg version 4.0.0', True),
    ('ffmpeg version 7.1.1', True),
    ('ffmpeg version 3.4.8', False),
    ('garbage', False),
])
def test_use_json_format(version_text, use_json):
    assert RecordingTools(version_text=version_text).use_json_format is use_json


def test_metadata_track_from_json():
    tools = RecordingTools(version_text='ffmpeg version 6.0.1', probe_json=ffprobe_json(VIDEO, GPMD))
    assert tools.getMetadataTrack('video.mp4') == (3, 'Stream 3[3], bin_data (gpmd)')
    assert ('ffprobe', ['-print_format', 'json', '-show_streams', 'video.mp4']) in tools.calls


def test_metadata_track_from_text():
    text = FFPROBE_TEXT.format(gpmd_line='    Stream #0:3(eng): Data: none (gpmd / 0x646D7067)')
    tools = RecordingTools(version_text='ffmpeg version 3.4.8', probe_text=text)
    assert tools.getMetadataTrack('video.mp4')[0] == 3
    assert ('ffprobe', ['video.mp4']) in tools.calls


def test_get_metadata_copies_the_track_to_stdout():
    tools = RecordingTools(metadata=b'raw-gpmf')
    assert tools.getMetadata(3, 'video.mp4') == b'raw-gpmf'
    assert tools.calls == [('ffmpeg', ['-y', '-i', 'video.mp4', '-codec', 'copy', '-map', '0:3',
                                       '-f', 'rawvideo', '-'])]


def test_run_cmd_raw_returns_stdout(monkeypatch):
    seen = {}

    def fake_run(cmd, stdout, stderr):
        seen['cmd'] = cmd
        return subprocess.CompletedProcess(cmd, 0, stdout=b'out', stderr=None)

    monkeypatch.setattr(subprocess, 'run', fake_run)
    assert FFMpegTools().runCmdRaw('ffmpeg', ['-version']) == b'out'
    assert seen['cmd'] == ['ffmpeg', '-version']


def test_run_cmd_returns_decoded_stderr(monkeypatch):
    monkeypatch.setattr(subprocess, 'run',
                        lambda cmd, stdout, stderr: subprocess.CompletedProcess(cmd, 1, stdout=b'', stderr=b'probe info'))
    assert FFMpegTools().runCmd('ffprobe', ['x.mp4']) == 'probe info'
