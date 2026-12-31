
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
#   - BuildGPSPoints moved to _points.py; it returns its statistics, which are
#     printed by print_stats()
#   - uses the public API of the package; all printing is done here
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
import logging
import sys
from pathlib import Path

from . import MP4Error, NoGPSDataError, NoTelemetryError, read_gps, read_telemetry
from . import __version__ as VERSION


class PrintHandler(logging.Handler):
    """Print the messages of the API: warnings on stderr, all others on stdout."""

    def emit(self, record):
        print(record.getMessage(), file=sys.stderr if record.levelno >= logging.WARNING else sys.stdout)


def log_level(verbose):
    """Map the number of -v options to a logging level."""
    if not verbose:
        return logging.INFO
    if verbose < 3:
        return logging.DEBUG
    return 1  # everything, including the contents of all records


def print_stats(stats, device_name, dopLimit=20, timeShift=0):
    """Print the statistics of a Track."""
    print("-- stats -----------------")
    total_points = sum(stats.values())
    print("Device: %s" % device_name)
    print("- Ok:              %5d" % stats['ok'])
    print("- GPSFIX=0 (bad):  %5d (skipped: %d)" % (stats['badfix'], stats['badfixskip']))
    print("- DOP>%5g (bad): %5d (skipped: %d)" % (dopLimit, stats['baddop'], stats['baddopskip']))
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
    parser.add_argument("--skip-dop", help="Skip high Dilution of Precision points (DOP>X)", action="store_true", default=False)
    parser.add_argument("--dop-limit", help="Dilution of Precision limit (default: 20; under 5 is good)", default=20, type=float)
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
    if args.dop_limit > 100:
        parser.error("--dop-limit is a real DOP such as 5, not multiplied by 100")
    return args


def main_core(args):
    # Strip the suffix (.mp4/.MP4, or .bin with -b) and keep the directory
    output_file = str(Path(args.file).with_suffix(''))

    if args.dump:
        raw_data = read_telemetry(args.file)
        binary_filename = f"{output_file}.bin"
        with open(binary_filename, "wb") as f:
            f.write(raw_data)
        print("Binary telemetry file created: %s" % binary_filename)
        return

    track = read_gps(args.file, binary=args.binary, skip_bad_fix=args.skip, skip_high_dop=args.skip_dop,
                     dop_limit=args.dop_limit, time_shift=args.time_shift)
    print_stats(track.stats, track.device, dopLimit=args.dop_limit, timeShift=args.time_shift)
    if not track.points:
        raise NoGPSDataError("%s contains no usable GPS points (all were skipped, see the stats above). "
                             "No output files created." % args.file)

    # If no format was requested, generate all three.
    all_formats = not (args.kml or args.gpx or args.csv)
    if args.kml or all_formats:
        track.to_kml(f"{output_file}.kml")
        print("KML file created: {}.kml".format(output_file))
    if args.gpx or all_formats:
        track.to_gpx(f"{output_file}.gpx")
        print("GPX file created: {}.gpx".format(output_file))
    if args.csv or all_formats:
        track.to_csv(f"{output_file}.csv")
        print("CSV file created: {}.csv".format(output_file))


def main(argv=None):
    """Command line entry point; returns the exit code (0: ok, 1: error)."""
    args = parseArgs(argv)
    logger = logging.getLogger("minigte")
    handler = PrintHandler()
    old_level = logger.level
    logger.addHandler(handler)
    logger.setLevel(log_level(args.verbose))
    try:
        main_core(args)
    except FileNotFoundError:
        print("minigte: %s: no such file" % args.file, file=sys.stderr)
    except MP4Error as e:
        print("minigte: %s is not a valid MP4 file (%s)" % (args.file, e), file=sys.stderr)
    except (NoTelemetryError, NoGPSDataError) as e:
        print("minigte: %s" % e, file=sys.stderr)
    else:
        return 0
    finally:
        logger.removeHandler(handler)
        logger.setLevel(old_level)
    return 1

if __name__ == "__main__":
    sys.exit(main())
