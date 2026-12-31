#
# 17/02/2019
# Juan M. Casillas <juanm.casillas@gmail.com>
# https://github.com/juanmcasillas/gopro2gpx.git
#
# Released under GNU GENERAL PUBLIC LICENSE v3. (Use at your own risk)
#
# Modified 2026 by Christophe Veber for minigte
# (https://github.com/cveber-dot/minigte), a fork of gopro2gpx:
#   - BuildGPSPoints moved here from the command line module
#   - messages are logged instead of printed
#   - the real DOP is used everywhere instead of DOP x100
#   - Karma drone support (GPRI/SYST records) removed
#

import datetime
import logging

from . import _fourCC as fourCC
from . import _gpshelper as gpshelper

logger = logging.getLogger("minigte")


def BuildGPSPoints(data, skip=False, skipDop=False, dopLimit=20, timeShift=0):
    """
    Build the list of GPS points from the parsed KLV records.

    timeShift (seconds) is added to every timestamp: positive values move
    the track later, negative values earlier.

    dopLimit is a real DOP such as 5, although the records contain DOP x100.

    Returns (points, start_time, device_name, stats), where stats is a dict
    counting points by outcome: ok, badfix, badfixskip, empty, baddop, baddopskip.
    """
    shift = datetime.timedelta(seconds=timeShift)
    points = []
    start_time = None
    SCAL = fourCC.XYZData(1.0, 1.0, 1.0)
    GPSU = None

    stats = {
        'ok': 0,
        'badfix': 0,
        'badfixskip': 0,
        'empty' : 0,
        'baddop': 0,
        'baddopskip': 0
    }

    DOP = None
    GPSFIX = 0
    TSMP = 0
    DVNM = "Unknown"
    index = {'GPS5': -1, 'GPS9': -1}  # number of the current sample, including skipped ones

    for d in data:
        if d.fourCC == 'SCAL':
            SCAL = d.data
        elif d.fourCC == "DVNM":
            DVNM = d.data
        elif d.fourCC == 'GPSU':
            GPSU = d.data
            if start_time is None:
                start_time = GPSU
        elif d.fourCC == 'GPSF':
            if d.data != GPSFIX:
                logger.info("GPSFIX change to %s [%s]" % (d.data, fourCC.LabelGPSF.xlate.get(d.data, 'unknown')))
            GPSFIX = d.data
        elif d.fourCC == 'TSMP':
            if TSMP == 0:
                TSMP  = d.data
            else:
                TSMP = d.data - TSMP
        elif d.fourCC == 'GPS5':
            t_delta = 1/18.0
            sample_count = 0
            for item in d.data:
                index['GPS5'] += 1
                if item.lon == item.lat == item.alt == 0:
                    logger.info("Warning: Skipping empty point")
                    stats['empty'] += 1
                    continue
                if GPSFIX == 0:
                    stats['badfix'] += 1
                    if skip:
                        logger.info("Warning: Skipping point due GPSFIX==0")
                        stats['badfixskip'] += 1
                        continue
                if DOP is not None and DOP > dopLimit:
                    stats["baddop"] += 1
                    if skipDop:
                        logger.info("Warning: skipping point due to DOP>limit. DOP: %s, limit: %s" % (DOP, dopLimit))
                        stats["baddopskip"] += 1
                        continue
                retdata = [ float(x) / float(y) for x,y in zip(item._asdict().values(), list(SCAL)) ]
                gpsdata = fourCC.GPSData._make(retdata)
                gpstime = GPSU + datetime.timedelta(seconds=sample_count*t_delta) + shift
                p = gpshelper.GPSPoint(gpsdata.lat, gpsdata.lon, gpsdata.alt, gpstime, gpsdata.speed, 'GPS5',
                                       speed3d=gpsdata.speed3d, fix=GPSFIX, dop=DOP)
                p._index = index[d.fourCC]
                points.append(p)
                stats['ok'] += 1
                sample_count += 1
        elif d.fourCC == 'GPS9':
            for item in d.data:
                index['GPS9'] += 1
                GPSFIX = item.fix
                if item.lon == item.lat == item.alt == 0:
                    logger.info("Warning: Skipping empty point")
                    stats['empty'] += 1
                    continue
                retdata = [ float(x) / float(y) for x,y in zip(item._asdict().values(), list(SCAL)) ]
                gpsdata = fourCC.GPS9Data._make(retdata)
                DOP = gpsdata.dop
                if GPSFIX == 0:
                    stats['badfix'] += 1
                    if skip:
                        logger.info("Warning: Skipping point due GPSFIX==0")
                        stats['badfixskip'] += 1
                        continue
                if DOP is not None and DOP > dopLimit:
                    stats["baddop"] += 1
                    if skipDop:
                        logger.info("Warning: skipping point due to DOP>limit. DOP: %s, limit: %s" % (DOP, dopLimit))
                        stats["baddopskip"] += 1
                        continue
                target_date = datetime.datetime(2000, 1, 1, tzinfo=datetime.timezone.utc) + datetime.timedelta(days=gpsdata.days_since_2000)
                time_of_day = datetime.timedelta(seconds=gpsdata.secs_since_midnight)
                gps_time = target_date + time_of_day
                if start_time is None:
                    start_time = gps_time
                gps_time += shift
                p = gpshelper.GPSPoint(gpsdata.lat, gpsdata.lon, gpsdata.alt, gps_time, gpsdata.speed, 'GPS9',
                                       speed3d=gpsdata.speed3d, fix=GPSFIX, dop=DOP)
                p._index = index[d.fourCC]
                points.append(p)
                stats['ok'] += 1
        elif d.fourCC == 'GPSP':
            # DOP x100, but the file has no SCAL for it
            if DOP != d.data / 100:
                logger.info("DOP change to %s [%s]" % (d.data / 100, fourCC.LabelGPSP.xlate(d.data)))
            DOP = d.data / 100

    # start_time is collected unshifted above; shift it once, like the points.
    if start_time is not None:
        start_time += shift
    return (points, start_time, DVNM, stats)
