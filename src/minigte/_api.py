"""Implementation of the public API, which is exported by the package's __init__."""

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import logging

from . import _gpmf as gpmf
from . import _gpshelper as gpshelper
from ._clock import to_datetime
from ._errors import InvalidTelemetryError, NoGPSDataError
from ._gpmftree import parse
from ._gpshelper import GPSPoint
from ._points import BuildGPSPoints, gps_records, select_gps
from ._table import build_table, gps_time_stamps

logger = logging.getLogger("minigte")

# A library stays silent unless the application configures logging.
logger.addHandler(logging.NullHandler())

# The cameras record at most 99.99. A higher limit is most likely a DOP x100, as used until version 0.5.0.
MAX_DOP = 100


def _as_utc(time):
    """GPS5 times are parsed as naive UTC, GPS9 times are aware: make all aware."""
    if time is not None and time.tzinfo is None:
        return time.replace(tzinfo=timezone.utc)
    return time


def _write(path, text, newline="\n"):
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
    source:     GPS record type of the points, "GPS5" or "GPS9"; the column names
                of to_dataframe() start with it
    """
    device: str
    start_time: datetime | None
    points: list[GPSPoint]
    stats: dict[str, int]
    source: str
    # For the time stamps of to_dataframe(), which are only calculated there
    _nodes: list = field(default_factory=list, repr=False, compare=False)
    _time_shift: float = field(default=0, repr=False, compare=False)

    def to_gpx(self, path=None):
        """Return the track as GPX text; also write it to path, if given."""
        text = gpshelper.generate_GPX(self.points, self.start_time, self.device, self._time_shift)
        if path is not None:
            _write(path, text)
        return text

    def to_kml(self, path=None):
        """Return the track as KML text; also write it to path, if given."""
        text = gpshelper.generate_KML(self.points, self.device, self._time_shift)
        if path is not None:
            _write(path, text)
        return text

    def to_csv(self, path=None):
        """Return the track as CSV text; also write it to path, if given."""
        text = gpshelper.generate_CSV(self.points, self.source)
        if path is not None:
            _write(path, text, newline='')  # the text already has CSV line endings (\r\n)
        return text

    def to_dataframe(self):
        """
        Return the track as a pandas DataFrame with one row per point.

        The first columns are STMP, the time stamp of the camera in seconds, and
        datetime, the time in UTC calculated from it (see read_dataframe()).

        The names of the others start with the GPS record type, as with the option
        tags of read_dataframe(): GPS9_time, or GPS5_time on cameras up to HERO10.
        They are: time (UTC, timezone-aware), latitude and longitude (degrees),
        elevation (m), speed (2D, m/s), speed3d (m/s), fix (0: no fix, 2: 2D,
        3: 3D) and dop (dilution of precision, under 5 is good).
        """
        # Imported here because it is slow, and the command line does not need it.
        import pandas as pd

        def floats(attribute):
            return pd.Series([getattr(p, attribute) for p in self.points], dtype="float64")

        def integers(attribute):
            # Int64 (unlike int64) allows missing values
            return pd.Series([getattr(p, attribute) for p in self.points], dtype="Int64")

        table = pd.DataFrame({
            "time": pd.to_datetime([p.time for p in self.points], utc=True),
            "latitude": floats("latitude"),
            "longitude": floats("longitude"),
            "elevation": floats("elevation"),
            "speed": floats("speed"),
            "speed3d": floats("speed3d"),
            "fix": integers("fix"),
            "dop": floats("dop"),
        }).add_prefix(f"{self.source}_")

        stamps, clock = gps_time_stamps(self._nodes, self.source)
        indexes = [p._index for p in self.points]
        table.insert(0, "STMP", pd.Series([stamps[i] if i is not None and i < len(stamps) else None
                                           for i in indexes], dtype="float64"))
        table.insert(1, "datetime", to_datetime(clock, table["STMP"]) + timedelta(seconds=self._time_shift))
        return table


def read_telemetry(file):
    """
    Return the raw GoPro telemetry (gpmd track) of an MP4 file as bytes.

    Saved to a file, it can be read again with the option binary=True of
    read_gps() and read_dataframe().

    Raises FileNotFoundError, MP4Error or NoTelemetryError.
    """
    return gpmf.GpmfFileReader().readRawTelemetryFromMP4(file)


def _read_raw(file, binary):
    if binary:
        return gpmf.GpmfFileReader().readRawTelemetryFromBinary(file)
    return read_telemetry(file)


def read_gps(file, *, binary=False, skip_bad_fix=False, skip_high_dop=False, dop_limit=20, time_shift=0):
    """
    Read the GPS track of a GoPro MP4 file and return it as a Track.

    binary:        file is a raw telemetry dump instead of an MP4 file
    skip_bad_fix:  drop points recorded without GPS fix
    skip_high_dop: drop points with a dilution of precision (DOP) above dop_limit
    time_shift:    seconds added to all timestamps (negative: earlier)

    Raises FileNotFoundError, MP4Error, NoTelemetryError, or NoGPSDataError if
    the telemetry has no GPS records. If there are records, but all of them are
    empty or skipped, the returned Track has no points.
    """
    if dop_limit > MAX_DOP:
        raise ValueError("dop_limit must be a real DOP such as 5, not multiplied by 100")
    raw_data = _read_raw(file, binary)
    try:
        nodes = parse(raw_data)
    except InvalidTelemetryError as e:
        logger.warning("Warning: %s. Only the readable part is used.", e)
        nodes = parse(raw_data, strict=False)
    gpmf.log_records(nodes)
    nodes = select_gps(nodes)  # the Track keeps them: do not hold all other data in memory
    records = gps_records(nodes)
    points, start_time, device, stats = BuildGPSPoints(
        records, skip=skip_bad_fix, skipDop=skip_high_dop,
        dopLimit=dop_limit, timeShift=time_shift)

    if sum(stats.values()) == 0:
        # telemetry without a single GPS record: typically GPS switched off on the camera
        source = "telemetry from %s" % device if device not in (None, "Unknown") else "telemetry"
        raise NoGPSDataError("%s contains %s, but no GPS data. Was GPS switched off on the camera?"
                             % (file, source))

    points = gpshelper._prioritize_gps9(points)
    if points:
        gps_type = points[0].name
    else:
        gps_type = "GPS9" if any(r.fourCC == "GPS9" for r in records) else "GPS5"
    for p in points:
        p.time = _as_utc(p.time)
    return Track(device, _as_utc(start_time), points, stats, gps_type, nodes, time_shift)


def read_dataframe(file, *, tags=None, binary=False, skip_bad_fix=False, skip_high_dop=False, dop_limit=20,
                   time_shift=0):
    """
    Read the telemetry of a GoPro MP4 file and return it as a pandas DataFrame.

    By default, this is the GPS track, with one row per GPS point. The column
    names start with the FourCC: GPS9_latitude, or GPS5_latitude on cameras up
    to HERO10.

    tags:          "all", or a list of FourCCs such as ["GPS9", "ACCL"]: return these
                   streams instead, in one DataFrame with one row per time stamp
    binary:        file is a raw telemetry dump instead of an MP4 file
    skip_bad_fix:  drop points recorded without GPS fix
    skip_high_dop: drop points with a dilution of precision (DOP) above dop_limit
    time_shift:    seconds added to all timestamps, except STMP (negative: earlier)

    See Track.to_dataframe() for the columns. Raises the same errors as
    read_gps(); if all points are empty or skipped, the DataFrame has no rows.

    Shortcut for read_gps(...).to_dataframe(). Use read_gps() to also get the
    camera name and statistics, or to write GPX, KML or CSV files.

    The first column is STMP, the time stamp of the camera in seconds, and the
    second is datetime, its date and time in UTC. The camera
    does not record it: it is calculated from all GPS points with 3D fix and a
    DOP below 5, and empty if there are not enough of them. HERO5
    to HERO7, and partly the Fusion, record no time stamps: both columns are empty.

    With tags, the columns are empty in rows where the stream has no value.
    Streams without time stamps are appended at the end. The internal
    data LOGS, GPDP and GPDH are not part of "all". The other options, except
    binary, are for the GPS track only and cannot be combined with tags.
    """
    if tags is not None:
        if skip_bad_fix or skip_high_dop or dop_limit != 20 or time_shift:
            raise ValueError("skip_bad_fix, skip_high_dop, dop_limit and time_shift cannot be combined with tags")
        return build_table(_read_raw(file, binary), tags)
    return read_gps(file, binary=binary, skip_bad_fix=skip_bad_fix, skip_high_dop=skip_high_dop,
                    dop_limit=dop_limit, time_shift=time_shift).to_dataframe()
