#
# 17/02/2019
# Juan M. Casillas <juanm.casillas@gmail.com>
# https://github.com/juanmcasillas/gopro2gpx.git
#
# Released under GNU GENERAL PUBLIC LICENSE v3. (Use at your own risk)
#

# Modified 2026 by Christophe Veber for minigte
# (https://github.com/cveber-dot/minigte), a fork of gopro2gpx:
#   - the gpmd track is read from the MP4 file in pure Python (minigte._mp4)
#     instead of calling ffprobe/ffmpeg
#   - NoTelemetryError for MP4 files without a gpmd track
#   - unknown fourCC labels are reported once per stream, not per record
#   - messages are logged instead of printed
#

# based on the info from:
#   https://github.com/gopro/gpmf-parser
#   https://docs.python.org/3/library/struct.html
#   https://github.com/stilldavid/gopro-utils/blob/master/telemetry/reader.go


import logging
import os

from . import _fourCC as fourCC
from ._gpmftree import decode
from . import _mp4 as mp4
from ._errors import NoTelemetryError

ISSUE_URL = "https://github.com/cveber-dot/minigte/issues"

logger = logging.getLogger("minigte")

# Below logging.DEBUG: the full contents of every record
TRACE = 5


class GpmfFileReader:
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

        logger.debug("Working on file %s track %s (id %s, %s, %d samples)",
                     filename, track.index, track.track_id, track.handler_name or 'gpmd', len(track.sample_sizes))

        metadata_raw = mp4.extract_gpmd(filename, track)

        return metadata_raw

    def readRawTelemetryFromBinary(self, filename):
        """read data from binary file, instead extract the metadata track from video. Useful for quick development
        """
        if not os.path.exists(filename):
            raise FileNotFoundError("Can't open %s" % filename)

        logger.debug("Reading binary file %s", filename)

        fd = open(filename, 'rb')
        metadata_raw = fd.read()
        fd.close()

        return metadata_raw


def log_records(nodes):
    """
    Log the contents of all records of parsed GPMF data (gpmftree.parse) at level TRACE,
    and report unknown labels in a single warning.
    """
    trace = logger.isEnabledFor(TRACE)
    unknown_labels = set()

    def walk(nodes):
        for node in nodes:
            # Some cameras write labels that are no text.
            label = node.fourcc if node.fourcc.isascii() else "ERRU"
            if not fourCC.is_known(label):
                unknown_labels.add(label)
            if trace:
                # ASCII only, because not every console can print the units
                logger.log(TRACE, "fourCC=%s type=%s size=%d repeat=%s data={%a} raw=[%s]", label, node.type or 'null',
                           node.size, node.repeat, decode(node) if node.type else None, node.raw.hex(' '))
            walk(node.children)

    walk(nodes)
    if unknown_labels:
        logger.warning("Warning: unknown telemetry labels ignored: %s (please report them at %s)",
                       ', '.join(sorted(unknown_labels)), ISSUE_URL)
