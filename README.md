
# About minigte
minigte (Mini GoPro Telemetry Extractor) is a Python script that parses a GoPro gpmd stream and extracts the telemetry data into output files.

Tested against MP4 files created from GoPro HERO11 Black, HERO13 Black and Mission 1.

# Dependencies

* [Python](https://www.python.org/downloads/) 3.12 or newer (no external tools such as FFmpeg needed)
* [pandas](https://pandas.pydata.org/) 2.2 or newer (installed automatically by pip)
* [pip](https://pip.pypa.io/); 25.1 or newer only for installing the dev tools with `--group dev`
* Valid MP4 with GPS data inside. Record something with your cam.

# Installation

1. Install minigte from [PyPI](https://pypi.org/project/minigte/), or upgrade an existing installation to the latest version:

   ```sh
   python -m pip install --upgrade minigte
   ```

   For development, install from a clone of the repository instead (editable, so code changes take effect immediately):

   ```sh
   git clone https://github.com/cveber-dot/minigte.git
   cd minigte
   python -m pip install -e . --group dev     # --group needs pip 25.1 or newer
   ```

2. The script can then be invoked with

   ```shell
   minigte
   ```

   or

   ```shell
   python -m minigte
   ```

   E.g. to run it on a video (skip bad points, show the labels debug). This creates `GH010159.kml`, `GH010159.gpx` and `GH010159.csv` next to the video:

   ```shell
   minigte -s -vvv videos/GH010159.MP4
   ```

# Arguments and options

```
% minigte --help
usage: minigte [-h] [-v] [-b] [-d] [-s] [--skip-dop] [--dop-limit DOP_LIMIT]
               [--time-shift TIME_SHIFT] [--gpx] [--kml] [--csv] [--version]
               file

positional arguments:
  file                  Video file (.mp4) or binary metadata dump (with -b).
                        Output files are written next to it, with the suffix
                        replaced by .kml, .gpx and .csv

options:
  -h, --help            show this help message and exit
  -v, --verbose         increase output verbosity
  -b, --binary          read data from bin file
  -d, --dump            only dump the raw gpmd telemetry of the MP4 file to
                        <file>.bin
  -s, --skip            Skip bad points (GPSFIX=0)
  --skip-dop            Skip high Dilution of Precision points (GPSP>X)
  --dop-limit DOP_LIMIT
                        Dilution of Precision limit
  --time-shift TIME_SHIFT
                        Shift all timestamps by X seconds (positive: later,
                        negative: earlier)
  --gpx                 Generate only GPX output
  --kml                 Generate only KML output
  --csv                 Generate only CSV output
  --version             show the minigte version and exit
```

* `file`: GoPro MP4 file, or binary file with the gpmd dump (with `-b`). Only one file is accepted.
  The output files are written in the same directory, using the input filename with its suffix stripped:
  `GH010159.MP4` produces `GH010159.kml`, `GH010159.gpx` and `GH010159.csv`.
* `-v`, `-vv`, `-vvv`: Verbose mode.
  * Level 1 (`-v`) - show addition info
  * Level 2 (`-vv`) - same as level 1
  * Level 3 (`-vvv`) - shows the low-level parsing label data
* `-d`: dump the raw `gpmd` track of the MP4 file to `<file>.bin` (e.g. `GH010159.MP4` produces `GH010159.bin`), without creating the KML, GPX and CSV files. Cannot be combined with `-b`.
  The `.bin` file can later be processed with `-b`: `minigte -b GH010159.bin`.
* `-b`: read the data from a binary dump fo the gpmd track istead of the MP4 video. Useful for testing, so I don't need to move big MP4 files.
* `-s`: skip "bad" GPS points. When `GPSFIX=0` (no GPS satellite signal received) GPS data is unacurrate. Ignore these points.

minigte exits with status `0` on success and `1` if no output could be created. The reason is printed as a single line on stderr:

* the file does not exist, or is not a valid MP4 file
* the MP4 file has no GoPro telemetry (`gpmd`) track: it was not recorded by a GoPro camera, or an editing/re-encoding tool dropped the track
* the telemetry contains no GPS data: GPS was switched off on the camera
* all GPS points were skipped (with `-s` or `--skip-dop`)

# Python API

`read_dataframe()` returns the GPS data as a [pandas](https://pandas.pydata.org/) DataFrame:

```python
import minigte

df = minigte.read_dataframe("GH010159.MP4")
```

The DataFrame has one row per GPS point:

| Column | Content |
|---|---|
| `time` | timestamp (UTC, timezone-aware) |
| `latitude`, `longitude` | position in degrees |
| `elevation` | elevation in m |
| `speed` | 2D speed in m/s |
| `speed3d` | 3D speed in m/s |
| `fix` | GPS fix: `0` (none), `2` (2D) or `3` (3D) |
| `dop` | dilution of precision x100, the same unit as `dop_limit`; under 500 is good |
| `source` | GPS record type: `GPS5` or `GPS9` |

Use `fix` and `dop` to filter out inaccurate points:

```python
good = df[(df["fix"] == 3) & (df["dop"] < 500)]
```

`read_dataframe()` accepts these options, for example `minigte.read_dataframe("GH010159.MP4", skip_bad_fix=True)`:

| Option | Default | Meaning | Command line |
|---|---|---|---|
| `binary` | `False` | the file is a raw telemetry dump, not an MP4 file | `-b` |
| `skip_bad_fix` | `False` | drop points recorded without GPS fix | `-s` |
| `skip_high_dop` | `False` | drop points with a dilution of precision above `dop_limit` | `--skip-dop` |
| `dop_limit` | `2000` | dilution of precision limit (x100) | `--dop-limit` |
| `time_shift` | `0` | seconds added to all timestamps (negative: earlier) | `--time-shift` |

`read_gps()` accepts the same options, but returns a `Track`:

```python
track = minigte.read_gps("GH010159.MP4", skip_bad_fix=True, time_shift=3600)

track.device             # e.g. "Hero7 Black"
track.start_time         # datetime (UTC)
track.stats              # number of good, bad, skipped and empty points
for p in track.points:
    print(p.time, p.latitude, p.longitude, p.elevation, p.speed)

track.to_gpx("track.gpx")    # also to_kml() and to_csv(); without a path, they only return the text
df = track.to_dataframe()
```

`read_telemetry()` returns the raw `gpmd` track of an MP4 file as `bytes` (command line: `-d`).

A missing file raises `FileNotFoundError`. All other errors are subclasses of `minigte.MinigteError`: `MP4Error` (not a valid
MP4 file), `NoTelemetryError` (no `gpmd` track) and `NoGPSDataError` (GPS was switched off). If all points were skipped,
no error is raised, and the track or DataFrame is empty.

The API prints nothing. Its messages go to the logger `minigte` of Python's `logging` module.

Modules starting with an underscore (`minigte._cli`, ...) are internal and may change without notice.

# How to get "accurate" GPS data in your GoPro

Follow these steps:

1. Turn the camera on using the side mode button (Do Not use Quick Capture if GPS information is important to you)
2. Wait at least one minute (5-10 is best) before you start to record to allow the most satellite locks
3. Use the camera in the Frame mount and not the Super Suit (it will work in the Super Suit but might have a weaker signal)

Read the following thread for more info:

* [GOPRO Forum](https://community.gopro.com/t5/GoPro-Apps-for-Desktop/GPS-data-all-wrong/td-p/200091?profile.language=es)

# Technical info

To get the **gpmd** data, we need to explore the MP4 container, and extract the stream marked as *gpmd*. minigte does it
itself, in pure Python ([`minigte/_mp4.py`](src/minigte/_mp4.py)): it reads the track list in the `moov` box, picks the
track whose sample description is `gpmd`, and concatenates its samples using the sample tables (`stsz`/`stz2`, `stsc`,
`stco`/`co64`).

# Extracting the raw telemetry from MP4
`minigte -d filename.mp4` writes the complete `gpmd` track (GPS and all other sensor data) to the **binary file**
`filename.bin`.

The binary looks like:

```
00000000: 44 45 56 43 00 01 14 A4 44 56 49 44 4C 04 00 01    DEVC...$DVIDL...
00000010: 00 00 00 01 44 56 4E 4D 63 01 00 0B 48 65 72 6F    ....DVNMc...Hero
00000020: 37 20 42 6C 61 63 6B 00 53 54 52 4D 00 01 05 AC    7.Black.STRM...,
00000030: 54 53 4D 50 4C 04 00 01 00 00 00 DB 53 54 4E 4D    TSMPL......[STNM
00000040: 63 01 00 0E 41 63 63 65 6C 65 72 6F 6D 65 74 65    c...Acceleromete
00000050: 72 00 00 00 53 49 55 4E 63 04 00 01 6D 2F 73 B2    r...SIUNc...m/s2
00000060: 53 43 41 4C 73 02 00 01 01 A2 00 00 4D 54 52 58    SCALs...."..MTRX
00000070: 66 24 00 01 00 00 00 00 00 00 00 00 3F 80 00 00    f$..........?...
00000080: 00 00 00 00 BF 80 00 00 00 00 00 00 3F 80 00 00    ....?.......?...
00000090: 00 00 00 00 00 00 00 00 4F 52 49 4E 63 01 00 03    ........ORINc...
000000a0: 59 78 5A 00 4F 52 49 4F 63 01 00 03 5A 58 59 00    YxZ.ORIOc...ZXY.
000000b0: 41 43 43 4C 73 06 00 DB FD 35 FF 2D 0D C7 FD 39    ACCLs..[}5.-.G}9
000000c0: FF 19 0D 87 FC CD FE F9 0D 4B FC 05 FE 45 0C AF    ....|M~y.K|.~E./
000000d0: FB B5 FD ED 0C 8F FB 65 FD E1 0C 6B FB 11 FE 6D    {5}m..{e}a.k{.~m
000000e0: 0C 47 FA E5 FE ED 0C 53 FA C5 FF 89 0C 87 FA C1    .Gze~m.SzE....zA
000000f0: FF F9 0C B3 FA AD 00 9F 0D 33 FA A9 00 B3 0D 6F    .y.3z-...3z).3.o
00000100: FA 95 00 B7 0D BB FA 65 00 C7 0E 3B FA 45 00 D7    z..7.;ze.G.;zE.W
00000110: 0E 73 FA 49 00 EF 0E A3 FA 25 00 E7 0E FB F9 FD    .szI.o.#z%.g.{y}
00000120: 00 E3 0E FF F9 E9 00 F3 0E FF F9 E9 00 E3 0E F3    .c..yi.s..yi.c.s
[...]
```

## Test harnesses
[Pytest](https://docs.pytest.org/) test harnesses exist in the `tests` directory. Install minigte and the dev dependencies from a clone of the repository with `python -m pip install -e . --group dev` (pip 25.1 or newer), then run:

```sh
python -m pytest
```
# License

Released under the [GNU General Public License v3.0](LICENSE) (`GPL-3.0-or-later`).

`minigte` is a modified version of [gopro2gpx](https://github.com/juanmcasillas/gopro2gpx)
by Juan M. Casillas, which is released under GPL v3. Modified source files carry a
notice describing the changes and their date.
