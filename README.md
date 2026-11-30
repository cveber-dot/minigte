
# About minigte

`minigte` is a fork of [gopro2gpx](https://github.com/juanmcasillas/gopro2gpx) => Kudos to [Juan M. Casillas](https://github.com/juanmcasillas)!

minigte (Mini GoPro Telemetry Extractor) is a Python script that parses a GoPro gpmd stream and extracts the telemetry data into a GPX (and kml) file.

Tested on a GoPro 11, GoPro 13 Black and GoPro Mission 1.

# Dependencies

* [Python](https://www.python.org/downloads/) 3.12 or newer (no third-party runtime packages needed)
* [FFmpeg and FFprobe binaries](https://www.ffmpeg.org/download.html), required for MP4 files and for `-b` binary dumps
* [pip](https://pip.pypa.io/); 25.1 or newer only for installing the dev tools with `--group dev`
* Valid MP4 with GPS data inside. Record something with your cam.

# Installation

1. Create a virtual environment and install the project:

   ```sh
   python -m venv .venv
   source .venv/bin/activate        # Windows: .venv\Scripts\activate
   python -m pip install -e .
   ```

2. Ensure you have **FFmpeg** and **FFprobe** installed in your system.

3. If ffmpeg is not installed in a `PATH` location, the path can be specified in the config file.

   The configuration file is located in:

   - Windows: `%APPDATA%\minigte\minigte.conf`
   - macOS and Linux: `$XDG_CONFIG_HOME/minigte.conf` (defaults to `~/.config/minigte.conf`)

   The configuration file has to look like this:

   ```
   [ffmpeg]
   ffmpeg = /path/to/ffmpeg
   ffprobe = /path/to/ffprobe
   ```

4. The script can then be invoked with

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

5. With custom path for FFMPEG

   ```
   export PATH=$PATH:/usr/local/opt/ffmpeg/bin
   minigte -vvv videos/GH010159.MP4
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
                        Shift Timestamps by X seconds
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

# How to get "accurate" GPS data in your GoPro

Follow these steps:

1. Turn the camera on using the side mode button (Do Not use Quick Capture if GPS information is important to you)
2. Wait at least one minute (5-10 is best) before you start to record to allow the most satellite locks
3. Use the camera in the Frame mount and not the Super Suit (it will work in the Super Suit but might have a weaker signal)

Read the following thread for more info:

* [GOPRO Forum](https://community.gopro.com/t5/GoPro-Apps-for-Desktop/GPS-data-all-wrong/td-p/200091?profile.language=es)

# Technical info

To get the **gpmd** data, we need to explore the MP4 container, and extract the stream marked as *gpmd*. The script does it
automatically, but here is the output from `ffprobe`:

```
    % ffprobe GH010039.MP4

    The channel marked as gpmd (Stream #0:3(eng): Data: none (gpmd / 0x646D7067), 29 kb/s (default))
    In this case, the stream #0:3 is the required one (get the 3)

    Input #0, mov,mp4,m4a,3gp,3g2,mj2, from 'GH010039.MP4':
    Metadata:
        major_brand     : mp41
        minor_version   : 538120216
        compatible_brands: mp41
        creation_time   : 2019-02-10 10:59:19
    Duration: 00:00:21.80, start: 0.000000, bitrate: 60420 kb/s
        Stream #0:0(eng): Video: h264 (High) (avc1 / 0x31637661), yuvj420p(pc, bt709), 2704x1520 [SAR 1:1 DAR 169:95],
        60173 kb/s, 50 fps, 50 tbr, 90k tbn, 100 tbc (default)
        Metadata:
        creation_time   : 2019-02-10 10:59:19
        handler_name    : GoPro AVC
        encoder         : GoPro AVC encoder
        timecode        : 10:59:19:31
        Stream #0:1(eng): Audio: aac (LC) (mp4a / 0x6134706D), 48000 Hz, stereo, fltp, 189 kb/s (default)
        Metadata:
        creation_time   : 2019-02-10 10:59:19
        handler_name    : GoPro AAC
        timecode        : 10:59:19:31
        Stream #0:2(eng): Data: none (tmcd / 0x64636D74), 0 kb/s (default)
        Metadata:
        creation_time   : 2019-02-10 10:59:19
        handler_name    : GoPro TCD
        timecode        : 10:59:19:31
        Stream #0:3(eng): Data: none (gpmd / 0x646D7067), 29 kb/s (default)
        Metadata:
        creation_time   : 2019-02-10 10:59:19
        handler_name    : GoPro MET
        Stream #0:4(eng): Data: none (fdsc / 0x63736466), 12 kb/s (default)
        Metadata:
        creation_time   : 2019-02-10 10:59:19
        handler_name    : GoPro SOS
```

We need the stream called in this clase, `#0:3(eng)` that is, the `0:3` stream:

```
        [...]
        Stream #0:3(eng): Data: none (gpmd / 0x646D7067), 29 kb/s (default)
        Metadata:
        creation_time   : 2019-02-10 10:59:19
        handler_name    : GoPro MET
        [...]
```

# Extracting the binary GPS data from MP4
With this data we can create a **binary file with the gpmd data inside**. The following command
copies the stream `0:3` from `filename.mp4` as a raw stream and stores it in `filename.bin`
```sh
ffmpeg -i filename.mp4 -map 0:3 -c copy -copy_unknown -f data filename.bin
```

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

# Testing

Sample videos are downloaded from [here](https://github.com/gopro/gpmf-parser/tree/master/samples). I will try to put an original Gopro7 file
later. The gps data is extracted from the .MP4 file. The gpx, kml and bin files are stored in the repo. Karma introduces a new way of read GPS
information and time, based on `SYST` and `GPRI` labels. I did my best trying to parse it. Seems accurate. If you have some long files to do,
please extract the raw data and send me them (see [extracting data](#extracting-the-binary-gps-data-from-mp4)).

* fusion ![Fusion](doc/fusion.png "Fusion")
* hero5 ![Hero5](doc/hero5.png "Hero5")
* hero6 (all the points) ![Hero6, all points](doc/hero6_noskip.png "Hero6, all points")
* hero6 (only `GPSFIX!=0`) ![Hero6, only GPSFIX!=0](doc/hero6_skip.png "Hero6, only GPSFIX!=0")
* karma ![Karma](doc/karma.png "Karma")
* Gopro7 ![Gopro7](doc/gopro7.png "Gopro7")

## Test harnesses

[Pytest](https://docs.pytest.org/) test harnesses exist in the `tests` directory. Install dev dependencies with `python -m pip install --group dev` (pip 25.1 or newer), then run:

```sh
python -m pytest
```

# Status and future work

Currently, `minigte` generates *hard-formatted* `kml`, and a useful `gpx` file. But:

- Not all tags are parsed. see `fourCC.skip_labels` and `fourCC.labels` for more info.
- The are a little error detecting code.
- Karma drone GPS info has been infered from debug. Maybe the `SYST` label is parsed wrong.
- `UNIT` labels are parsed hardcoded.
- Need `ffmpeg` and `ffprobe` to extract the data.

# License

Released under the [GNU General Public License v3.0](LICENSE) (`GPL-3.0-only`).

`minigte` is a modified version of [gopro2gpx](https://github.com/juanmcasillas/gopro2gpx)
by Juan M. Casillas, which is released under GPL v3. Modified source files carry a
notice describing the changes and their date.
