#
# 17/02/2019
# Juan M. Casillas <juanm.casillas@gmail.com>
# https://github.com/juanmcasillas/gopro2gpx.git
#
# Released under GNU GENERAL PUBLIC LICENSE v3. (Use at your own risk)
#
# Modified 2026 by Christophe Veber for minigte
# (https://github.com/cveber-dot/minigte), a fork of gopro2gpx:
#   - the label classes are gone: the records are decoded by _gpmftree.py, this
#     module only has the known labels and the texts for GPS fix and precision
#   - is_known() added
#   - Karma drone support removed: its labels are known, but not used
#

import collections

GPSData = collections.namedtuple("GPSData", "lat lon alt speed speed3d")
GPS9Data = collections.namedtuple("GPS9Data", "lat lon alt speed speed3d days_since_2000 secs_since_midnight dop fix")

# GPS fix (GPSF): 0 - no lock, 2 or 3 - 2D or 3D lock
FIX_TEXTS = {
    0: 'no lock (invalid GPS info)',
    2: 'lock 2D (ok)',
    3: 'lock 3D (ok)',
}

# GPS precision (GPSP), the dilution of precision (DOP) x100: upper limit and rating
PRECISION_TEXTS = {
    100: "Ideal",
    200: "Excellent",
    500: "Good",
    1000: "Moderate",
    2000: "Fair",
}


def precision_text(gpsp):
    """Return the rating of a DOP x100."""
    for limit, text in PRECISION_TEXTS.items():
        if gpsp <= limit:
            return text
    return "Poor"


# Labels that are not in this list are reported to the user.
KNOWN_LABELS = {
    "ACCL",
    "DEVC",
    "DVID",
    "DVNM",
    "EMPT",
    "GPRO",
    "GPS5",
    "GPSF",
    "GPSP",
    "GPSU",
    "GYRO",
    "HD5.",
    "SCAL",
    "SIUN",
    "STRM",
    "TMPC",
    "TSMP",
    "UNIT",
    "TICK",
    "STNM",
    "ISOG",
    "SHUT",
    "TYPE",
    "FACE",
    "FCNM",
    "ISOE",
    "WBAL",
    "WRGB",
    "MAGN",
    "STMP",
    "STPS",
    "SROT",
    "TIMO",
    "UNIF",
    "MTRX",
    "ORIN",
    "ALLD",
    "ORIO",

    # gopro8 fix
    "GPSA",  # Unknown GPS data (new for Hero8?)
    "IORI",  # Image Orientation (new for Hero8?)
    "CORI",  # Camera Orientation (new for Hero8?)
    "GRAV",  # Gravity Vector (new for Hero8?)
    "WNDM",  # Window Processing (new for Hero8?)
    "MWET",  # Microphone Wet (new for Hero8?)
    "AALP",  # AGC Audio Level (new for Hero8?)

    # not defined in document
    "YAVG",
    "SCEN",
    "HUES",
    "MFGI",  # hero6+ble
    "acc1",  # hero6+ble
    "FWVS",  # Karma Drone
    "KBAT",  # Karma Drone
    "GPRI",  # Karma Drone (GPS raw, not supported)
    "ATTD",  # Karma Drone
    "GLPI",  # Karma Drone
    "VFRH",  # Karma Drone
    "SYST",  # Karma Drone
    "BPOS",  # Karma Drone
    "ATTR",  # Karma Drone
    "SIMU",  # Karma Drone
    "ESCS",  # Karma Drone
    "SCPR",  # Karma Drone
    "LNED",  # Karma Drone
    "CYTS",  # Karma Drone
    "CSEN",  # Karma Drone

    # hero 9 fix
    "MSKP",
    "LRVO",
    "LRVS",
    "LSKP",
    "VPTS",
    "FSKP",

    # gopro MAX  fix
    "DISP",  # Disparity track (360 modes)

    # gopro 11
    "GPS9",

    # gopro 13
    "CSCM",
    "PRJT",
    "LOGS",
    "GPS ",

    # unicode error (b'\xd8R\x11\x05') on gopro13
    "ERRU",
}


def is_known(label):
    """True if the fourCC label is in the list of known labels."""
    return label in KNOWN_LABELS
