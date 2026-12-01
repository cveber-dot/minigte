#
# 17/02/2019
# Juan M. Casillas <juanm.casillas@gmail.com>
# https://github.com/juanmcasillas/gopro2gpx.git
#
# Released under GNU GENERAL PUBLIC LICENSE v3. (Use at your own risk)
#
# Modified 2026 by Christophe Veber for minigte
# (https://github.com/cveber-dot/minigte), a fork of gopro2gpx:
#   - same ffmpeg/ffprobe command names on all platforms
#   - ffmpeg version is read lazily (only when a metadata track is looked up)
#   - output parsing moved to pure module-level functions (unit-testable)
#

import subprocess
import re
import json
from collections import namedtuple

Version = namedtuple('Version', ['major', 'medium', 'minor'])

def default_fftools():
    # Resolved via PATH; on Windows, ".exe" is appended automatically.
    return "ffmpeg", "ffprobe"


def to_int(v):
    """Return ``int(v)``, or None if v can't be converted."""
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def parse_version(version_info, default_major=4):
    """Parse the output of ``ffmpeg -version`` into a Version tuple.

    Examples of the first line and the resulting Version:

        ffmpeg version N-109745-g7d49fef8b4 Copyright (c) 2000-2023 the FFmpeg developers
        Version(major=4, medium=109745, minor=0)
        ffmpeg version N-109674-gc0bc804e55-20230127 Copyright (c) 2000-2023 the FFmpeg developers
        Version(major=109674, medium=0, minor=20230127)
        ffmpeg version 2023-01-25-git-2c3107c3e9-essentials_build-www.gyan.dev Copyright (c) 2000-2023 the FFmpeg developers
        Version(major=2023, medium=1, minor=25)
        ffmpeg version 4.3.1 Copyright (c) 2000-2020 the FFmpeg developers
        Version(major=4, medium=3, minor=1)
        ffmpeg version 2.1.3 Copyright (c) 2000-2020 the FFmpeg developers
        Version(major=2, medium=1, minor=3)

    If no version can be recognised, Version(0, 0, 0) is returned.
    """
    version_info_reg = re.compile(r'ffmpeg version ([a-zA-Z0-9\.-]+)', flags=re.I)
    m = version_info_reg.search(version_info)
    if not m:
        return Version(0, 0, 0)

    values_reg = re.compile(r'(N-)?([a-zA-Z0-9]+)[\.-]([a-zA-Z0-9]+)[\.-]([a-zA-Z0-9]+)', flags=re.I)
    m = values_reg.search(m.group(1))
    if not m:
        return Version(0, 0, 0)

    major = to_int(m.group(2))
    medium = to_int(m.group(3))
    minor = to_int(m.group(4))
    # if major is not numeric (e.g. git builds), assume a recent version (json support).
    major = default_major if not major else major
    medium = medium if medium else 0
    minor = minor if minor else 0
    return Version(major, medium, minor)


def parse_gpmd_stream_json(json_text):
    """Find the gpmd stream in ``ffprobe -print_format json -show_streams`` output.

    Returns (stream_index, info_string), or (None, None) if there is no gpmd stream.
    """
    md = json.loads(json_text)
    stream = next((stream for stream in md.get('streams', []) if stream.get('codec_tag_string') == 'gpmd'), None)
    if not stream:
        return None, None
    info_string = 'Stream {}[{}], {} ({})'.format(stream['index'], stream['index'], stream['codec_name'], stream['codec_tag_string'])
    return int(stream["index"]), info_string


_GPMD_TEXT_REG = re.compile(r'Stream #\d:(\d)(?:\[0x\d+\])?\(.+\): Data: \w+ \(gpmd', flags=re.I|re.M)


def parse_gpmd_stream_text(output):
    """Find the gpmd stream in plain ``ffprobe <file>`` output (ffmpeg < 4).

    Matches lines such as:
        Stream #0:3(eng): Data: bin_data (gpmd / 0x646D7067), 29 kb/s (default)
        Stream #0:2(eng): Data: none (gpmd / 0x646D7067), 29 kb/s (default)
        Stream #0:3[0x4](eng): Data: bin_data (gpmd

    Returns (stream_index, matched_text), or (None, None) if there is no gpmd stream.
    """
    m = _GPMD_TEXT_REG.search(output)
    if not m:
        return None, None
    return int(m.group(1)), m.group(0)


class FFMpegTools:
    MAJOR_VERSION = 4

    def __init__(self, ffprobe=None, ffmpeg=None):
        
        default_ffmpeg, default_ffprobe = default_fftools()

        self.ffmpeg = ffmpeg if ffmpeg else default_ffmpeg
        self.ffprobe = ffprobe if ffprobe else default_ffprobe

        self._version = None

    @property
    def version(self):
        """ffmpeg version, obtained by running ``ffmpeg -version`` on first access."""
        if self._version is None:
            self._version = self.getVersion()
        return self._version

    @property
    def use_json_format(self):
        return self.version.major >= FFMpegTools.MAJOR_VERSION

    def to_int(self, v):
        return to_int(v)

    def getVersion(self):
        output = self.runCmdRaw(self.ffmpeg, ['-version'])
        return parse_version(output.decode('utf-8'))

    def runCmd(self, cmd, args):
        result = subprocess.run([ cmd ] + args, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        output = result.stderr.decode('utf-8')
        return output

    def runCmdRaw(self, cmd, args):
        result = subprocess.run([ cmd ] + args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        output = result.stdout
        return output

    def getMetadataTrack(self, fname):
        if self.use_json_format:
            return self._getMetadataTrackFromJSON(fname)
        else:
            return self._getMetadataTrackFromText(fname)

    def _getMetadataTrackFromJSON(self, fname):
        """
            % ffprobe -print_format json -show_streams video.mp4
            % ffprobe -v quiet -print_format json -show_format -show_streams video.mp4"

            {
                "streams": [
                    {
                        "index": 0,
                        "codec_name": "h264",
                        "codec_long_name": "H.264 / AVC / MPEG-4 AVC / MPEG-4 part 10",
                        ...
                    },
                    {
                        "index": 1,
                        "codec_name": "aac",
                        "codec_long_name": "AAC (Advanced Audio Coding)",
                        ...
                    },
                    {
                        "index": 2,
                        "codec_type": "data",
                        "codec_tag_string": "tmcd",
                        ...
                    },
                    {
                        "index": 3,
                        "codec_name": "bin_data",
                        "codec_long_name": "binary data",
                        "codec_type": "data",
                        "codec_tag_string": "gpmd",
                        "codec_tag": "0x646d7067",
                        "r_frame_rate": "0/0",
                        "avg_frame_rate": "0/0",
                        "time_base": "1/1000",
                        "start_pts": 0,
                        "start_time": "0.000000",
                        "duration_ts": 29663,
                        "duration": "29.663000",
                        "bit_rate": "48730",
                        "nb_frames": "31",
                        "disposition": {
                            "default": 1,
                            "dub": 0,
                            "original": 0,
                            "comment": 0,
                            "lyrics": 0,
                            "karaoke": 0,
                            "forced": 0,
                            "hearing_impaired": 0,
                            "visual_impaired": 0,
                            "clean_effects": 0,
                            "attached_pic": 0,
                            "timed_thumbnails": 0
                        },
                        "tags": {
                            "creation_time": "2021-03-26T09:44:06.000000Z",
                            "language": "eng",
                            "handler_name": "\tGoPro MET"
                        }
                    }
                ],
                "format": {
                    ...
                }
            }
        """
        args = ['-print_format', 'json', '-show_streams', fname]

        return parse_gpmd_stream_json(self.runCmdRaw(self.ffprobe, args))

    def _getMetadataTrackFromText(self, fname):
        """
        % ffprobe GH010039.MP4 2>&1

        The channel marked as gpmd (Stream #0:3(eng): Data: none (gpmd / 0x646D7067), 29 kb/s (default))
        In this case, the stream #0:3 is the required one (get the 3)

        Input #0, mov,mp4,m4a,3gp,3g2,mj2, from 'GH010039.MP4':
            Stream #0:1(eng): Audio: aac (LC) (mp4a / 0x6134706D), 48000 Hz, stereo, fltp, 189 kb/s (default)
            Stream #0:2(eng): Data: none (tmcd / 0x64636D74), 0 kb/s (default)
            Stream #0:3(eng): Data: none (gpmd / 0x646D7067), 29 kb/s (default)
            Stream #0:4(eng): Data: none (fdsc / 0x63736466), 12 kb/s (default)
        """
        return parse_gpmd_stream_text(self.runCmd(self.ffprobe, [fname]))

    def getMetadata(self, track, fname):

        output_file = "-"
        args = [ '-y', '-i', fname, '-codec', 'copy', '-map', '0:%d' % track, '-f', 'rawvideo', output_file ]
        output = self.runCmdRaw(self.ffmpeg, args)
        return(output)
