
#!/usr/bin/env python
#
# 17/02/2019
# Juan M. Casillas <juanm.casillas@gmail.com>
# https://github.com/juanmcasillas/gopro2gpx.git
#
# Released under GNU GENERAL PUBLIC LICENSE v3. (Use at your own risk)
#
# Modified 2026 by Christophe Veber for minigte
# (https://github.com/cveber-dot/minigte), a fork of gopro2gpx:
#   - renamed from gopro2gpx.py; package renamed to minigte
#   - removed GUI mode (--gui) and PyInstaller support
#   - output files written as UTF-8; messages in English
#   - single input file; output prefix derived from the input filename
#   - -d/--dump writes the raw telemetry to <file>.bin (formerly done by -vv)
#   - BuildGPSPoints returns its statistics; printing moved to print_stats()
#   - parseArgs()/main() accept an argv list (unit-testable)
#   - --time-shift applied consistently: positive values move all timestamps
#     (points and track start) later, negative values earlier
#   - unknown GPSF values no longer crash the "GPSFIX change" message
#   - no ffmpeg/ffprobe needed: the gpmd track is extracted in pure Python;
#     the config file (which only held the ffmpeg paths) is gone
#   - errors (missing file, invalid MP4, no telemetry, no GPS data) are
#     reported as one-line messages on stderr with exit code 1
#


import argparse
import datetime
import sys
from pathlib import Path

from . import fourCC
from . import gpmf
from . import mp4
from . import gpshelper
from . import __version__ as VERSION

def BuildGPSPoints(data, skip=False, skipDop=False, dopLimit=2000, timeShift=0):
    """
    Build the list of GPS points from the parsed KLV records.

    timeShift (seconds) is added to every timestamp: positive values move
    the track later, negative values earlier.

    Returns (points, start_time, device_name, stats), where stats is a dict
    counting points by outcome: ok, badfix, badfixskip, empty, baddop, baddopskip.
    """
    shift = datetime.timedelta(seconds=timeShift)
    points = []
    start_time = None
    SCAL = fourCC.XYZData(1.0, 1.0, 1.0)
    GPSU = None
    SYST = fourCC.SYSTData(0, 0)

    stats = {
        'ok': 0,
        'badfix': 0,
        'badfixskip': 0,
        'empty' : 0,
        'baddop': 0,
        'baddopskip': 0
    }

    GPSP = None
    GPSFIX = 0
    TSMP = 0
    DVNM = "Unknown"

    for d in data:
        # print("fourCC: {}".format(d.fourCC))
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
                print("GPSFIX change to %s [%s]" % (d.data, fourCC.LabelGPSF.xlate.get(d.data, 'unknown')))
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
                if item.lon == item.lat == item.alt == 0:
                    print("Warning: Skipping empty point")
                    stats['empty'] += 1
                    continue
                if GPSFIX == 0:
                    stats['badfix'] += 1
                    if skip:
                        print("Warning: Skipping point due GPSFIX==0")
                        stats['badfixskip'] += 1
                        continue
                if GPSP is not None and GPSP > dopLimit:
                    stats["baddop"] += 1
                    if skipDop:
                        print("Warning: skipping point due to GPSP>limit. GPSP: %s, limit: %s" % (GPSP, dopLimit))
                        stats["baddopskip"] += 1
                        continue
                retdata = [ float(x) / float(y) for x,y in zip(item._asdict().values(), list(SCAL)) ]
                gpsdata = fourCC.GPSData._make(retdata)
                gpstime = GPSU + datetime.timedelta(seconds=sample_count*t_delta) + shift
                p = gpshelper.GPSPoint(gpsdata.lat, gpsdata.lon, gpsdata.alt, gpstime, gpsdata.speed, 'GPS5')
                points.append(p)
                stats['ok'] += 1
                sample_count += 1
        elif d.fourCC == 'GPS9':
            for item in d.data:
                GPSFIX = item.fix
                GPSP = item.dop
                if item.lon == item.lat == item.alt == 0:
                    print("Warning: Skipping empty point")
                    stats['empty'] += 1
                    continue
                if GPSFIX == 0:
                    stats['badfix'] += 1
                    if skip:
                        print("Warning: Skipping point due GPSFIX==0")
                        stats['badfixskip'] += 1
                        continue
                if GPSP is not None and GPSP > dopLimit:
                    stats["baddop"] += 1
                    if skipDop:
                        print("Warning: skipping point due to GPSP>limit. GPSP: %s, limit: %s" % (GPSP, dopLimit))
                        stats["baddopskip"] += 1
                        continue
                retdata = [ float(x) / float(y) for x,y in zip(item._asdict().values(), list(SCAL)) ]
                gpsdata = fourCC.GPS9Data._make(retdata)
                target_date = datetime.datetime(2000, 1, 1, tzinfo=datetime.timezone.utc) + datetime.timedelta(days=gpsdata.days_since_2000)
                time_of_day = datetime.timedelta(seconds=gpsdata.secs_since_midnight)
                gps_time = target_date + time_of_day
                if start_time is None:
                    start_time = gps_time
                gps_time += shift
                p = gpshelper.GPSPoint(gpsdata.lat, gpsdata.lon, gpsdata.alt, gps_time, gpsdata.speed, 'GPS9')
                points.append(p)
                stats['ok'] += 1
        elif d.fourCC == 'SYST':
            data_vals = [ float(x) / float(y) for x,y in zip(d.data._asdict().values(), list(SCAL)) ]
            if data_vals[0] != 0 and data_vals[1] != 0:
                SYST = fourCC.SYSTData._make(data_vals)
        elif d.fourCC == 'GPRI':
            if d.data.lon == d.data.lat == d.data.alt == 0:
                print("Warning: Skipping empty point")
                stats['empty'] += 1
                continue
            if GPSFIX == 0:
                stats['badfix'] += 1
                if skip:
                    print("Warning: Skipping point due GPSFIX==0")
                    stats['badfixskip'] += 1
                    continue
            data_vals = [ float(x) / float(y) for x,y in zip(d.data._asdict().values(), list(SCAL)) ]
            gpsdata = fourCC.KARMAGPSData._make(data_vals)
            if SYST.seconds != 0 and SYST.miliseconds != 0:
                syst_time = datetime.datetime.fromtimestamp(SYST.miliseconds, tz=datetime.timezone.utc)
                if start_time is None:
                    start_time = syst_time
                syst_time += shift
                p = gpshelper.GPSPoint(gpsdata.lat, gpsdata.lon, gpsdata.alt, syst_time, gpsdata.speed)
                points.append(p)
                stats['ok'] += 1
        elif d.fourCC == 'GPSP':
            if GPSP != d.data:
                print("GPSP change to %s [%s]" % (d.data, fourCC.LabelGPSP.xlate(d.data)))
            GPSP = d.data

    # start_time is collected unshifted above; shift it once, like the points.
    if start_time is not None:
        start_time += shift
    return (points, start_time, DVNM, stats)


def print_stats(stats, device_name, dopLimit=2000, timeShift=0):
    """Print the summary of a BuildGPSPoints() run."""
    print("-- stats -----------------")
    total_points = sum(stats.values())
    print("Device: %s" % device_name)
    print("- Ok:              %5d" % stats['ok'])
    print("- GPSFIX=0 (bad):  %5d (skipped: %d)" % (stats['badfix'], stats['badfixskip']))
    print("- GPSP>%4d (bad): %5d (skipped: %d)" % (dopLimit, stats['baddop'], stats['baddopskip']))
    print("- Empty (No data): %5d" % stats['empty'])
    print("Total points:      %5d" % total_points)
    print("--------------------------")
    if timeShift:
        print(f"Timestamp shifted: {timeShift:+d}s")


def parseArgs(argv=None):
    """Parse command-line arguments (from sys.argv when argv is None)."""
    version_text = f"minigte version {VERSION}"
    parser = argparse.ArgumentParser(prog="minigte")
    parser.add_argument("-v", "--verbose", help="increase output verbosity", action="count")
    parser.add_argument("-b", "--binary", help="read data from bin file", action="store_true")
    parser.add_argument("-d", "--dump", help="only dump the raw gpmd telemetry of the MP4 file to <file>.bin", action="store_true", default=False)
    parser.add_argument("-s", "--skip", help="Skip bad points (GPSFIX=0)", action="store_true", default=False)
    parser.add_argument("--skip-dop", help="Skip high Dilution of Precision points (GPSP>X)", action="store_true", default=False)
    parser.add_argument("--dop-limit", help="Dilution of Precision limit", default=2000, type=int)
    parser.add_argument("--time-shift", help="Shift all timestamps by X seconds (positive: later, negative: earlier)", default=0, type=int)
    parser.add_argument("--gpx", help="Generate only GPX output", action="store_true", default=False)
    parser.add_argument("--kml", help="Generate only KML output", action="store_true", default=False)
    parser.add_argument("--csv", help="Generate only CSV output", action="store_true", default=False)
    parser.add_argument("--version", help="show the minigte version and exit", action="version", version=version_text)
    parser.add_argument("file", help="Video file (.mp4) or binary metadata dump (with -b). "
                        "Output files are written next to it, with the suffix replaced by .kml, .gpx and .csv")
    args = parser.parse_args(argv)
    if args.dump and args.binary:
        parser.error("-d/--dump reads an MP4 file and cannot be combined with -b/--binary")
    return args

class NoGPSDataError(Exception):
    """The telemetry holds no usable GPS points."""


def main_core(args):
    input_path = Path(args.file)
    # Strip the suffix (.mp4/.MP4, or .bin with -b) and keep the directory
    output_file = str(input_path.with_suffix(''))
    reader = gpmf.GpmfFileReader(verbose=args.verbose)
    if not args.binary:
        raw_data = reader.readRawTelemetryFromMP4(args.file)
    else:
        raw_data = reader.readRawTelemetryFromBinary(args.file)
    if args.dump:
        binary_filename = f"{output_file}.bin"
        with open(binary_filename, "wb") as f:
            f.write(raw_data)
        print("Binary telemetry file created: %s" % binary_filename)
        return
    data = gpmf.parseStream(raw_data, args.verbose)

    points, start_time, device_name, stats = BuildGPSPoints(data, skip=args.skip, skipDop=args.skip_dop, dopLimit=args.dop_limit, timeShift=args.time_shift)
    if sum(stats.values()) == 0:
        # telemetry without a single GPS record: typically GPS switched off on the camera
        source = "telemetry from %s" % device_name if device_name not in (None, "Unknown") else "telemetry"
        raise NoGPSDataError("%s contains %s, but no GPS data. Was GPS switched off on the camera?"
                             % (args.file, source))
    print_stats(stats, device_name, dopLimit=args.dop_limit, timeShift=args.time_shift)
    if len(points) == 0:
        raise NoGPSDataError("%s contains no usable GPS points (all were skipped, see the stats above). "
                             "No output files created." % args.file)

    # Count requested formats; if none were requested, generate all three.
    num_formats = 0
    if args.gpx: num_formats += 1
    if args.kml: num_formats += 1
    if args.csv: num_formats += 1
    if num_formats == 0:
        num_formats = 3

    # Generate KML if requested or generating all
    if args.kml or num_formats == 3:
        kml = gpshelper.generate_KML(points)
        with open(f"{output_file}.kml", "w", encoding="utf-8") as fd:
            fd.write(kml)
        print("KML file created: {}.kml".format(output_file))

    # Generate GPX if requested or generating all
    if args.gpx or num_formats == 3:
        gpx = gpshelper.generate_GPX(points, start_time, trk_name=device_name)
        with open(f"{output_file}.gpx", "w", encoding="utf-8") as fd:
            fd.write(gpx)
        print("GPX file created: {}.gpx".format(output_file))

    # Generate CSV if requested or generating all
    if args.csv or num_formats == 3:
        csv_data = gpshelper.generate_CSV(points, start_time, trk_name=device_name)
        with open(f"{output_file}.csv", "w", newline='', encoding="utf-8") as fd:
            fd.write(csv_data)
        print("CSV file created: {}.csv".format(output_file))

def main(argv=None):
    """Command line entry point; returns the exit code (0: ok, 1: error)."""
    args = parseArgs(argv)
    try:
        main_core(args)
    except FileNotFoundError:
        print("minigte: %s: no such file" % args.file, file=sys.stderr)
    except mp4.MP4Error as e:
        print("minigte: %s is not a valid MP4 file (%s)" % (args.file, e), file=sys.stderr)
    except (gpmf.NoTelemetryError, NoGPSDataError) as e:
        print("minigte: %s" % e, file=sys.stderr)
    else:
        return 0
    return 1

if __name__ == "__main__":
    sys.exit(main())
