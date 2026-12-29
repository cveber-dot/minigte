"""Implementation of the public API, which is exported by the package's __init__."""

from dataclasses import dataclass
from datetime import datetime, timezone
import logging

from . import _gpmf as gpmf
from . import _gpshelper as gpshelper
from ._errors import NoGPSDataError
from ._gpshelper import GPSPoint
from ._points import BuildGPSPoints

# A library stays silent unless the application configures logging.
logging.getLogger("minigte").addHandler(logging.NullHandler())


def _as_utc(time):
    """GPS5 times are parsed as naive UTC, GPS9 times are aware: make all aware."""
    if time is not None and time.tzinfo is None:
        return time.replace(tzinfo=timezone.utc)
    return time


def _write(path, text, newline=None):
    with open(path, "w", newline=newline, encoding="utf-8") as fd:
        fd.write(text)


@dataclass(frozen=True)
class Track:
    """
    The GPS track of a recording, as returned by read_gps().

    device:     camera name, "Unknown" if the telemetry does not tell
    start_time: start of the track (UTC), or None
    points:     list of GPSPoint; empty if all points were empty or skipped
    stats:      number of GPS records by outcome: ok, badfix, badfixskip, empty,
                baddop, baddopskip. Cameras that record both GPS5 and GPS9 have
                both counted here, but only the GPS9 ones in points.
    """
    device: str
    start_time: datetime | None
    points: list[GPSPoint]
    stats: dict[str, int]

    def to_gpx(self, path=None):
        """Return the track as GPX text; also write it to path, if given."""
        text = gpshelper.generate_GPX(self.points, self.start_time, trk_name=self.device)
        if path is not None:
            _write(path, text)
        return text

    def to_kml(self, path=None):
        """Return the track as KML text; also write it to path, if given."""
        text = gpshelper.generate_KML(self.points)
        if path is not None:
            _write(path, text)
        return text

    def to_csv(self, path=None):
        """Return the track as CSV text; also write it to path, if given."""
        text = gpshelper.generate_CSV(self.points, self.start_time, trk_name=self.device)
        if path is not None:
            _write(path, text, newline='')  # the text already has CSV line endings (\r\n)
        return text

    def to_dataframe(self):
        """
        Return the track as a pandas DataFrame with one row per point.

        Columns: time (UTC, timezone-aware), latitude and longitude (degrees),
        elevation (m), speed (2D, m/s), speed3d (m/s), fix (0: no fix, 2: 2D,
        3: 3D), dop (dilution of precision x100, like dop_limit of read_gps())
        and source (GPS record type: "GPS5" or "GPS9").
        """
        # Imported here because it is slow, and the command line does not need it.
        import pandas as pd

        def floats(attribute):
            return pd.Series([getattr(p, attribute) for p in self.points], dtype="float64")

        def integers(attribute):
            # Int64 (unlike int64) allows missing values
            return pd.Series([getattr(p, attribute) for p in self.points], dtype="Int64")

        return pd.DataFrame({
            "time": pd.to_datetime([p.time for p in self.points], utc=True),
            "latitude": floats("latitude"),
            "longitude": floats("longitude"),
            "elevation": floats("elevation"),
            "speed": floats("speed"),
            "speed3d": floats("speed3d"),
            "fix": integers("fix"),
            "dop": integers("dop"),
            "source": pd.Series([p.name for p in self.points], dtype="str"),
        })


def read_telemetry(file):
    """
    Return the raw GoPro telemetry (gpmd track) of an MP4 file as bytes.

    Saved to a file, it can be read again with the option binary=True of
    read_gps() and read_dataframe().

    Raises FileNotFoundError, MP4Error or NoTelemetryError.
    """
    return gpmf.GpmfFileReader().readRawTelemetryFromMP4(file)


def read_gps(file, *, binary=False, skip_bad_fix=False, skip_high_dop=False, dop_limit=2000, time_shift=0):
    """
    Read the GPS track of a GoPro MP4 file and return it as a Track.

    binary:        file is a raw telemetry dump instead of an MP4 file
    skip_bad_fix:  drop points recorded without GPS fix
    skip_high_dop: drop points with a dilution of precision (x100) above dop_limit
    time_shift:    seconds added to all timestamps (negative: earlier)

    Raises FileNotFoundError, MP4Error, NoTelemetryError, or NoGPSDataError if
    the telemetry has no GPS records. If there are records, but all of them are
    empty or skipped, the returned Track has no points.
    """
    if binary:
        raw_data = gpmf.GpmfFileReader().readRawTelemetryFromBinary(file)
    else:
        raw_data = read_telemetry(file)

    points, start_time, device, stats = BuildGPSPoints(
        gpmf.parseStream(raw_data), skip=skip_bad_fix, skipDop=skip_high_dop,
        dopLimit=dop_limit, timeShift=time_shift)

    if sum(stats.values()) == 0:
        # telemetry without a single GPS record: typically GPS switched off on the camera
        source = "telemetry from %s" % device if device not in (None, "Unknown") else "telemetry"
        raise NoGPSDataError("%s contains %s, but no GPS data. Was GPS switched off on the camera?"
                             % (file, source))

    points = gpshelper._prioritize_gps9(points)
    for p in points:
        p.time = _as_utc(p.time)
    return Track(device, _as_utc(start_time), points, stats)


def read_dataframe(file, *, binary=False, skip_bad_fix=False, skip_high_dop=False, dop_limit=2000, time_shift=0):
    """
    Read the GPS track of a GoPro MP4 file and return it as a pandas DataFrame.

    binary:        file is a raw telemetry dump instead of an MP4 file
    skip_bad_fix:  drop points recorded without GPS fix
    skip_high_dop: drop points with a dilution of precision (x100) above dop_limit
    time_shift:    seconds added to all timestamps (negative: earlier)

    See Track.to_dataframe() for the columns. Raises the same errors as
    read_gps(); if all points are empty or skipped, the DataFrame has no rows.

    Shortcut for read_gps(...).to_dataframe(). Use read_gps() to also get the
    camera name and statistics, or to write GPX, KML or CSV files.
    """
    return read_gps(file, binary=binary, skip_bad_fix=skip_bad_fix, skip_high_dop=skip_high_dop,
                    dop_limit=dop_limit, time_shift=time_shift).to_dataframe()
