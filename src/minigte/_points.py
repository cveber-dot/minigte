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
#   - the device name is the one of the camera, not of an additional sensor
#   - changes of the GPS fix and DOP are reported for GPS9, too; DOP and skipped points
#     only at level DEBUG
#   - GPS5 samples are 55 ms apart instead of 1/18 s, also after skipped points
#

import collections
import datetime
import logging

from . import _fourCC as fourCC
from . import _gpshelper as gpshelper
from ._clock import GPS5_INTERVAL
from ._gpmftree import Node, decode

logger = logging.getLogger("minigte")

Record = collections.namedtuple("Record", "fourCC data")

GPS_LABELS = {'GPS5', 'GPS9', 'GPSU', 'GPSF', 'GPSP'}


def select_gps(nodes):
    """Return parsed GPMF data without the streams that have nothing to do with GPS."""
    return [Node(device.fourcc, device.type, device.size, device.repeat, children=[
                n for n in device.children
                if n.fourcc != 'STRM' or any(c.fourcc in GPS_LABELS for c in n.children)])
            for device in nodes if device.fourcc == 'DEVC']


def gps_records(nodes):
    """Return the records for BuildGPSPoints() from the result of select_gps(), in file order."""
    records = []
    for device in nodes:
        for node in device.children:
            if node.fourcc == 'DVNM':
                records.append(Record('DVNM', _value(node)))
            elif node.fourcc == 'STRM':
                compound = None
                for entry in node.children:
                    if entry.fourcc == 'TYPE':
                        compound = _value(entry)
                    elif entry.fourcc == 'GPS5':
                        records.append(Record('GPS5', _samples(fourCC.GPSData, decode(entry))))
                    elif entry.fourcc == 'GPS9':
                        records.append(Record('GPS9', _samples(fourCC.GPS9Data, decode(entry, compound or 'lllllllSS'))))
                    elif entry.fourcc == 'GPSU':
                        records.append(Record('GPSU', datetime.datetime.strptime(_value(entry), '%y%m%d%H%M%S.%f')))
                    elif entry.fourcc == 'SCAL':
                        records.append(Record('SCAL', tuple(v for row in decode(entry) for v in row)))
                    elif entry.fourcc in ('GPSF', 'GPSP', 'TSMP'):
                        records.append(Record(entry.fourcc, _value(entry)))
    return records


def _value(node):
    rows = decode(node)
    return rows[0][0] if rows else None


def _samples(kind, rows):
    # A record without data counts as one empty point.
    return [kind._make(row) for row in rows or [(0,) * len(kind._fields)]]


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
    SCAL = (1.0, 1.0, 1.0)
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
    device = None  # the one that records the GPS data, or else the first one
    index = {'GPS5': -1, 'GPS9': -1}  # number of the current sample, including skipped ones

    # The HERO11 records GPS5 and GPS9: report only the changes of the one that is used.
    used = 'GPS9' if any(d.fourCC == 'GPS9' for d in data) else 'GPS5'
    reported_fix = 0
    reported_dop = None

    def report_fix(source, fix):
        nonlocal reported_fix
        if source == used and fix != reported_fix:
            logger.info("GPSFIX change to %s [%s]", fix, fourCC.FIX_TEXTS.get(fix, 'unknown'))
            reported_fix = fix

    def report_dop(source, dop):
        nonlocal reported_dop
        if source == used and dop != reported_dop:
            logger.debug("DOP change to %s [%s]", dop, fourCC.precision_text(dop * 100))
            reported_dop = dop

    for d in data:
        if d.fourCC == 'SCAL':
            SCAL = d.data
        elif d.fourCC == "DVNM":
            DVNM = d.data
            if device is None:
                device = DVNM
        elif d.fourCC == 'GPSU':
            GPSU = d.data
            if start_time is None:
                start_time = GPSU
        elif d.fourCC == 'GPSF':
            GPSFIX = d.data
            report_fix('GPS5', GPSFIX)
        elif d.fourCC == 'TSMP':
            if TSMP == 0:
                TSMP  = d.data
            else:
                TSMP = d.data - TSMP
        elif d.fourCC == 'GPS5':
            device = DVNM
            # The position in the block includes skipped points, so that they do not shift the later ones.
            for position, item in enumerate(d.data):
                index['GPS5'] += 1
                if item.lon == item.lat == item.alt == 0:
                    logger.debug("Skipping empty point")
                    stats['empty'] += 1
                    continue
                if GPSFIX == 0:
                    stats['badfix'] += 1
                    if skip:
                        logger.debug("Skipping point due to GPSFIX==0")
                        stats['badfixskip'] += 1
                        continue
                if DOP is not None and DOP > dopLimit:
                    stats["baddop"] += 1
                    if skipDop:
                        logger.debug("Skipping point due to DOP>limit. DOP: %s, limit: %s", DOP, dopLimit)
                        stats["baddopskip"] += 1
                        continue
                retdata = [ float(x) / float(y) for x,y in zip(item._asdict().values(), list(SCAL)) ]
                gpsdata = fourCC.GPSData._make(retdata)
                gpstime = GPSU + datetime.timedelta(seconds=position * GPS5_INTERVAL) + shift
                p = gpshelper.GPSPoint(gpsdata.lat, gpsdata.lon, gpsdata.alt, gpstime, gpsdata.speed, 'GPS5',
                                       speed3d=gpsdata.speed3d, fix=GPSFIX, dop=DOP)
                p._index = index[d.fourCC]
                points.append(p)
                stats['ok'] += 1
        elif d.fourCC == 'GPS9':
            device = DVNM
            for item in d.data:
                index['GPS9'] += 1
                GPSFIX = item.fix
                report_fix('GPS9', GPSFIX)
                if item.lon == item.lat == item.alt == 0:
                    logger.debug("Skipping empty point")
                    stats['empty'] += 1
                    continue
                retdata = [ float(x) / float(y) for x,y in zip(item._asdict().values(), list(SCAL)) ]
                gpsdata = fourCC.GPS9Data._make(retdata)
                DOP = gpsdata.dop
                report_dop('GPS9', DOP)
                if GPSFIX == 0:
                    stats['badfix'] += 1
                    if skip:
                        logger.debug("Skipping point due to GPSFIX==0")
                        stats['badfixskip'] += 1
                        continue
                if DOP is not None and DOP > dopLimit:
                    stats["baddop"] += 1
                    if skipDop:
                        logger.debug("Skipping point due to DOP>limit. DOP: %s, limit: %s", DOP, dopLimit)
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
            DOP = d.data / 100
            report_dop('GPS5', DOP)

    # start_time is collected unshifted above; shift it once, like the points.
    if start_time is not None:
        start_time += shift
    return (points, start_time, device or "Unknown", stats)
