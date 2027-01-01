"""minigte: extract GoPro GPS metadata from MP4/GPMF and export GPX, KML and CSV.

The names in __all__ are the public API. Modules starting with an underscore
are internal and may change without notice.
"""

# Defined before the imports: the build reads it from this file.
__version__ = "0.7.0"

from ._api import GPSPoint, Track, read_dataframe, read_gps, read_telemetry
from ._errors import InvalidTelemetryError, MinigteError, MP4Error, NoGPSDataError, NoTelemetryError

__all__ = [
    "GPSPoint",
    "InvalidTelemetryError",
    "MP4Error",
    "MinigteError",
    "NoGPSDataError",
    "NoTelemetryError",
    "Track",
    "read_dataframe",
    "read_gps",
    "read_telemetry",
]

# Show the public names (minigte.Track, not minigte._api.Track) in tracebacks and help().
for _name in __all__:
    globals()[_name].__module__ = __name__
del _name
