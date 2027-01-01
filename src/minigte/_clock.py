"""
Date and time for the time stamps (STMP) of the camera, from the GPS points of a recording.

The time stamps come from the clock of the camera, which starts near 0 and runs a little
too fast or too slow (some 10 ppm). GPS time is exact in the long run, but the single
points are stamped with a jitter: mostly a few ms, often a multiple of 100 ms, and up to
400 ms for the first and last point. A straight line through all points averages it out:

    GPS time = offset + (1 + drift) * STMP
"""

import logging

logger = logging.getLogger("minigte")

# Time between two GPS5 samples in s. Often given as 18 Hz, but the cameras record 18.18 Hz.
GPS5_INTERVAL = 0.055

MAX_DOP = 5          # points with a higher dilution of precision are not used
MIN_POINTS = 5       # fewer points may be nothing but the unreliable first and last ones
MIN_DURATION = 120   # s; in shorter recordings, the drift is smaller than the jitter
MAX_DRIFT = 200e-6   # a higher drift is not plausible for a quartz clock
MAX_JITTER = 0.15    # s; points further off are not used for the offset
MAX_FIT_POINTS = 1500  # the number of pairs, and so the time, grows with the square of it


def fit_clock(points):
    """
    Fit the line to GPS points, given as (STMP in seconds, datetime, fix, dop).

    Returns (origin, offset, drift), so that the time of a time stamp is
    origin + offset + (1 + drift) * STMP, with the offset in seconds.
    Returns None if there are not enough usable points.
    """
    import numpy as np

    usable = sorted((stmp, time) for stmp, time, fix, dop in points
                    if None not in (stmp, time, fix, dop) and fix == 3 and dop < MAX_DOP)
    if len(usable) < MIN_POINTS:
        logger.info("No date and time for the time stamps: %d usable GPS points", len(usable))
        return None

    origin = usable[0][1]
    stmp = np.array([s for s, _ in usable])
    # Numbers near 0 keep the full precision.
    offsets = np.array([(time - origin).total_seconds() for _, time in usable]) - stmp

    drift = 0.0
    if stmp[-1] - stmp[0] >= MIN_DURATION:
        # Theil-Sen: the median of the slopes between all pairs of points is not affected
        # by outliers, unlike least squares.
        part = np.unique(np.linspace(0, len(stmp) - 1, min(len(stmp), MAX_FIT_POINTS)).astype(int))
        first, second = np.triu_indices(len(part), 1)
        distance = stmp[part][second] - stmp[part][first]
        apart = distance > 0
        slope = float(np.median((offsets[part][second] - offsets[part][first])[apart] / distance[apart]))
        if abs(slope) <= MAX_DRIFT:
            drift = slope

    rest = offsets - drift * stmp
    # The points of some cameras alternate between two levels: take the middle, not one of them.
    offset = float(rest[np.abs(rest - np.median(rest)) <= MAX_JITTER].mean())
    logger.info("Date and time from %d GPS points, drift of the camera clock: %.0f ppm", len(usable), drift * 1e6)
    return origin, offset, drift


def to_datetime(clock, stmp):
    """Return the datetimes of a Series of time stamps in seconds; clock is the result of fit_clock()."""
    import pandas as pd

    if clock is None:
        return pd.Series(pd.NaT, stmp.index, dtype="datetime64[us, UTC]")
    origin, offset, drift = clock
    seconds = offset + (1 + drift) * stmp
    return (pd.Timestamp(origin) + pd.to_timedelta((seconds * 1e6).round(), unit="us")).astype("datetime64[us, UTC]")
