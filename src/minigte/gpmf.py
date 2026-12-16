#
# 17/02/2019
# Juan M. Casillas <juanm.casillas@gmail.com>
# https://github.com/juanmcasillas/gopro2gpx.git
#
# Released under GNU GENERAL PUBLIC LICENSE v3. (Use at your own risk)
#

# Modified 2026 by Christophe Veber for minigte
# (https://github.com/cveber-dot/minigte), a fork of gopro2gpx:
#   - the gpmd track is read from the MP4 file in pure Python (minigte.mp4)
#     instead of calling ffprobe/ffmpeg
#   - NoTelemetryError for MP4 files without a gpmd track
#   - unknown fourCC labels are reported once per stream, not per record
#

# based on the info from:
#   https://github.com/gopro/gpmf-parser
#   https://docs.python.org/3/library/struct.html
#   https://github.com/stilldavid/gopro-utils/blob/master/telemetry/reader.go


import array
import os
import struct
import sys

from .klvdata import KLVData
from . import fourCC
from . import mp4

ISSUE_URL = "https://github.com/cveber-dot/minigte/issues"


class NoTelemetryError(Exception):
    """The MP4 file has no GoPro telemetry (gpmd) track."""


class GpmfFileReader:
    def __init__(self, verbose=0):
        self.verbose = verbose


    def readRawTelemetryFromMP4(self, filename):
        """read the data of the metadata (gpmd) track from the video.
        """

        if not os.path.exists(filename):
            raise FileNotFoundError("Can't open %s" % filename)

        track = mp4.get_gpmd_track(filename)
        if track is None:
            raise NoTelemetryError("%s has no GoPro telemetry (gpmd) track. It was not recorded by a GoPro "
                                   "camera, or it was edited/re-encoded by a tool that dropped the metadata."
                                   % filename)

        if self.verbose:
            print("Working on file %s track %s (id %s, %s, %d samples)"
                  % (filename, track.index, track.track_id, track.handler_name or 'gpmd', len(track.sample_sizes)))

        metadata_raw = mp4.extract_gpmd(filename, track)

        return metadata_raw

    def readRawTelemetryFromBinary(self, filename):
        """read data from binary file, instead extract the metadata track from video. Useful for quick development
        """
        if not os.path.exists(filename):
            raise FileNotFoundError("Can't open %s" % filename)

        if self.verbose:
            print("Reading binary file %s" % filename)

        fd = open(filename, 'rb')
        metadata_raw = fd.read()
        fd.close()

        return metadata_raw


def parseStream(data_raw, verbose=0):
    """
    main code that reads the points
    """
    data = array.array('b')
    data.frombytes(data_raw)

    offset = 0
    klvlist = []
    unknown_labels = set()

    while offset < len(data):

        klv = KLVData(data,offset)
        if not fourCC.is_known(klv.fourCC):
            unknown_labels.add(klv.fourCC)
        if not klv.skip():
            klvlist.append(klv)
            if verbose == 3:
                print(klv)
        else:
            if klv:
                print("Warning, skipping klv", klv)
            else:
                # unknown label
                pass

        offset += 8
        if klv.type != 0:
            offset += klv.padded_length
            #print(">offset:%d length:%d padded:%d" % (offset, length, padded_length))

    if unknown_labels:
        print("Warning: unknown telemetry labels ignored: %s (please report them at %s)"
              % (', '.join(sorted(unknown_labels)), ISSUE_URL), file=sys.stderr)

    return(klvlist)
