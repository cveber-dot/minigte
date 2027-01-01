# GPMF Telemetry: Attributes, Hierarchy, Units and Scaling

Reference for GoPro HERO11, HERO13 and MISSION 1, as of 30 December 2026

**Contents**

1. [Structure at a glance](#1-structure-at-a-glance)
2. [Hierarchy tree](#2-hierarchy-tree)
3. [Structure and metadata attributes](#3-structure-and-metadata-attributes)
4. [Scaling and units](#4-scaling-and-units)
5. [Measurement data attributes](#5-measurement-data-attributes)
6. [Time of a sample](#6-time-of-a-sample)
7. [Data types](#7-data-types)
8. [Sources](#8-sources)

## 1. Structure at a glance

GoPro stores sensor data in the *GoPro Metadata Format* (GPMF). It is a separate track of type `gpmd` in the MP4 file. The track is a sequence of **payloads**: about one per second in normal video, and about one per frame in the time-lapse recordings examined here.

Each attribute consists of an 8-byte header followed by the data. The example is the first `ACCL` entry of a normal video (`hero07`):

| Field | Size | Content | Example `ACCL` |
|---|---|---|---|
| FourCC | 4 bytes | Four-character name | `ACCL` |
| Type | 1 byte | Data type, see [Section 7](#7-data-types) | `s` |
| Size | 1 byte | Size of one sample in bytes | 6 (3 axes of 2 bytes) |
| Repeat | 2 bytes | Number of samples | 234 |
| Data | Size · Repeat | Raw values, big endian | 6 · 234 = 1404 bytes |

**Repeat** therefore tells you how many samples an entry contains. The number of columns is Size divided by the bytes of the type, here 6 / 2 = 3 axes. Exception: for `SCEN`, `HUES` and `FACE`, Repeat is the number of elements at *one* point in time, e.g. 6 scene classes. If the amount of data is not a multiple of 4 bytes, it is padded.

There are three kinds of attributes:

- **Containers** (`DEVC`, `STRM`) have type 0 and hold other attributes.
- **Metadata** (`SCAL`, `SIUN`, `STMP` ...) describe the measurement data in the same stream.
- **Measurement data** (`ACCL`, `GPS9` ...) come at the end of the stream.

**A `STRM` contains exactly one kind of measurement data.** `GPS9` and `ACCL` are therefore stored in separate `STRM` containers. A stream can also hold accompanying values that apply once per payload, such as `TMPC` for `ACCL` or `GPSF`, `GPSU` and `GPSP` for `GPS5`. Occasionally there are `STRM` containers without any measurement data, which a program should skip.

**Order matters:** metadata apply only within their container and refer to the data that follow them. A `SCAL` in the `ACCL` stream has nothing to do with `GPS9`.

## 2. Hierarchy tree

The root of the tree is the `DEVC` container. It represents one device and holds its ID, its name and all of its `STRM` containers. The HERO11, HERO13 and MISSION 1 files contain only one device, the camera. A Bluetooth sensor adds its own `DEVC`, e.g. in `hero06+ble`.

The tree shows five typical streams; each name is followed by its data type and meaning. Containers are in `[brackets]`, measurement data are marked with `►`, and everything else is metadata.

```text
[DEVC]              one device, e.g. the camera (top level of the payload)
├── DVID  L         Device ID
├── DVNM  c         Device name, e.g. "HERO13 Black"
│
├── [STRM]          Acceleration (GYRO has the same structure)
│   ├── STMP  J     Timestamp of the first sample in µs
│   ├── TSMP  L     Number of samples since the start of recording
│   ├── STNM  c     Stream name
│   ├── ORIN  c     Order of the axes
│   ├── SIUN  c     SI unit: m/s²
│   ├── SCAL  s     Divisor: 417
│   ├── TMPC  f     Sensor temperature in °C
│   └── ► ACCL  s   3 axes
│
├── [STRM]          GPS from HERO11 onwards
│   ├── STMP  J     Timestamp in µs
│   ├── TSMP  L     Sample count
│   ├── STNM  c     Name
│   ├── UNIT  c     Unit for each of the 9 columns
│   ├── TYPE  c     Data type for each column: lllllllSS
│   ├── SCAL  l     Divisor for each column
│   ├── GPSA  F     Altitude reference: MSLV
│   └── ► GPS9  ?   9 columns, including time, DOP and fix
│
├── [STRM]          GPS up to HERO11 (deprecated)
│   ├── STMP  J     on HERO11; missing on HERO5 to HERO7
│   ├── TSMP  L     Sample count
│   ├── STNM  c     Name
│   ├── GPSF  L     Fix: 0, 2 or 3
│   ├── GPSU  U     UTC time of the payload
│   ├── GPSP  S     DOP · 100
│   ├── UNIT  c     Unit for each of the 5 columns
│   ├── SCAL  l     Divisor for each column
│   ├── GPSA  F     Altitude reference (HERO11)
│   └── ► GPS5  l   5 columns
│
├── [STRM]          Scene detection (HUES and FACE are similar)
│   ├── STMP  J     Timestamp in µs
│   ├── TSMP  L     Sample count
│   ├── STNM  c     Name
│   ├── TYPE  c     Ff: class and probability
│   ├── ► SCEN  ?   1st point in time, 6 classes
│   └── ► SCEN  ?   2nd point in time, 6 classes
│
└── [STRM]          Exposure time
    ├── STMP  J
    ├── TSMP  L
    ├── STNM  c
    ├── SIUN  c     Unit: s
    └── ► SHUT  f   1 value per frame, no scaling
```

### Which stream contains which metadata?

Based on the sample files from HERO11, HERO13 and MISSION 1 PRO. `STMP` and `TSMP` are present in all streams.

| Data | `STNM` | `SIUN` | `UNIT` | `SCAL` | `TYPE` | `ORIN` | `TMPC` | Additional |
|---|:-:|:-:|:-:|:-:|:-:|:-:|:-:|---|
| `ACCL`, `GYRO` | ● | ● | | ● | | ● | ● | |
| `GPS9` | ● | | ● | ● | ● | | | `GPSA` |
| `GPS5` | ● | | ● | ● | | | | `GPSA`, `GPSF`, `GPSU`, `GPSP` |
| `SHUT` | ● | ● | | | | | | |
| `CORI`, `IORI`, `GRAV` | ● | | | ● | | | | |
| `SCEN`, `HUES` | ● | | | | ● | | | |
| `FACE` | ● | | | ● | ● | | | `PRJT` (from HERO13) |
| `AALP` | ● | | ● | | | | | |
| `WBAL`, `WRGB`, `ISOE` | ● | | | | | | | |
| `YAVG`, `UNIF`, `EVTG` | ● | | | | | | | |
| `FSKP`, `CSCM` | ● | | | | | | | |
| `WNDM`, `MWET` | ● | | | | | | | |

**Repeated measurement data:** if the same data attribute appears several times in a stream, the entries are successive points in time. In `SCEN`, `HUES` and `FACE`, by contrast, several elements *within* one attribute belong to the same point in time. A program must therefore read all entries of the same name at the end of the stream, not just the last one.

## 3. Structure and metadata attributes

### Structure

| Attribute | Type | Meaning |
|---|---|---|
| `DEVC` | Container | Device. Connected Bluetooth sensors have their own `DEVC`. |
| `DVID` | `L` | Device ID |
| `DVNM` | `c` | Human-readable device name |
| `STRM` | Container | One data stream with metadata and measurement data |

### Time and counting

| Attribute | Type | Meaning |
|---|---|---|
| `STMP` | `J` | Timestamp of the first sample in the payload, in microseconds |
| `TSMP` | `L` | Number of samples *in this stream* since the start of recording, including the current payload, see [Counting with TSMP](#counting-with-tsmp) |
| `TICK`, `TOCK` | `L` | Start and end of data capture in milliseconds, mainly on older models |
| `TIMO` | `f` | Time offset of the stream in seconds, rare |
| `EMPT` | `L` | Number of payloads without new data |

### Description and conversion

| Attribute | Type | Meaning |
|---|---|---|
| `STNM` | `c` | Human-readable stream name |
| `RMRK` | `c` | Comment |
| `SCAL` | `s`, `S`, `l` | Divisor: one value for all columns or one per column |
| `SIUN` | `c` | Unit in SI format, e.g. m/s² |
| `UNIT` | `c` | Free-form unit, e.g. deg or dBFS |
| `TYPE` | `c` | Layout of a compound sample, one type character per column. Used when the Type field in the header of the measurement data contains a question mark (`?`), e.g. `lllllllSS` for `GPS9`. Do not confuse the two: *Type* is a field in every header, `TYPE` is an attribute of its own. |

### Sensors

| Attribute | Type | Meaning |
|---|---|---|
| `ORIN` | `c` | Order of the stored axes. A lowercase letter means the sign is inverted. |
| `ORIO` | `c` | Order of the axes after conversion (HERO6, HERO7) |
| `MTRX` | `f` | Matrix for calibration and axis mapping (HERO6, HERO7) |
| `TMPC` | `f` | Sensor temperature in °C |

### GPS

| Attribute | Type | Meaning |
|---|---|---|
| `GPSA` | `F` | Altitude reference. `MSLV` probably stands for *mean sea level*; GoPro does not describe this attribute. |
| `GPSF` | `L` | Fix: 0 = none, 2 = 2D, 3 = 3D (`GPS5` only) |
| `GPSU` | `U` | UTC time in the format `yymmddhhmmss.sss` (`GPS5` only) |
| `GPSP` | `S` | DOP · 100, below 500 is good (`GPS5` only) |

### Counting with TSMP

`TSMP` counts samples, not `STRM` containers. Each stream has its own counter. Example: `ACCL` from `hero07`:

| Payload | Samples (Repeat) | `TSMP` |
|--:|--:|--:|
| 1 | 234 | 234 |
| 2 | 207 | 441 |
| 3 | 198 | 639 |

With $n$ samples in payload $k$:

```math
\mathrm{TSMP}_k = \mathrm{TSMP}_{k-1} + n
```

- The first sample in the payload has the index $`\mathrm{TSMP}_k - n`$, counting from 0.
- If `TSMP` is larger than expected, samples are probably missing.
- In the time-lapse recordings examined, $n$ is usually 1, so the counter increases by 1.
- For `SCEN`, `HUES` and `FACE`, `TSMP` counts the points in time, not the elements inside them.
- For `LOGS`, `GPDP` and `GPDH`, `TSMP` is always 0 in the MISSION 1 files.
- `TSMP` describes only the order. The time comes from `STMP`.

## 4. Scaling and units

### Basic rule

Raw values are usually integers. `SCAL` is the **divisor** that turns them into a value in the stated unit, which comes from `SIUN` or `UNIT`:

```math
\text{value} = \frac{\text{raw value}}{\mathrm{SCAL}}
```

- **One** `SCAL` value applies to all columns.
- **Several** values apply to the columns in order.
- If `SCAL` is **missing**, the raw value is already the final value.
- A single unit applies to all columns.
- `UNIT` is divided into fields of fixed length, 3 characters each for `GPS9`. Empty fields consist of null bytes and mean "no unit".

**Always read it from the file:** the divisor can differ between models. The values in this document come from the sample files.

### Example ACCL: one divisor for all axes

With `SCAL` = 417, `SIUN` = m/s² and `ORIN` = `ZXY`, the sample (4059, 0, -111) becomes:

```math
\begin{aligned}
a_Z &= \frac{4059}{417} = 9.73\ \mathrm{m/s^2} \\
a_X &= \frac{0}{417} = 0\ \mathrm{m/s^2} \\
a_Y &= \frac{-111}{417} = -0.27\ \mathrm{m/s^2}
\end{aligned}
```

The magnitude is close to the acceleration due to gravity, 9.81 m/s². This is plausible because the sensor measures gravity as well.

### Example GPS9: one divisor per column

The position is an invented example; types, divisors and units come from the files.

| No. | Column | Type | `SCAL` | Raw value | Value | Unit |
|--:|---|:-:|--:|--:|--:|---|
| 1 | Latitude | `l` | 10,000,000 | 525200000 | 52.52 | deg |
| 2 | Longitude | `l` | 10,000,000 | 134050000 | 13.405 | deg |
| 3 | Altitude | `l` | 1,000 | 38500 | 38.5 | m |
| 4 | 2D speed | `l` | 1,000 | 1499 | 1.499 | m/s |
| 5 | 3D speed | `l` | 100 | 146 | 1.46 | m/s |
| 6 | Days since 1 Jan 2000 | `l` | 1 | 9860 | 9860 | – |
| 7 | Seconds since midnight | `l` | 1,000 | 37982100 | 37982.1 | s |
| 8 | DOP | `S` | 100 | 396 | 3.96 | – |
| 9 | Fix | `S` | 1 | 3 | 3 | – |

Columns 6 and 7 together give the UTC time: 9860 days after 1 January 2000 is 30 December 2026, and 37982.1 s corresponds to 10:33:02.1.

`GPS5` contains only columns 1 to 5, with the same divisors. **Exception:** `GPSP` has no `SCAL` although its value is multiplied by 100. You have to divide it by 100 yourself.

## 5. Measurement data attributes

"–" in the `SCAL` column means: not present, do not divide. Units in parentheses are not stored in the file as `SIUN` or `UNIT`; they follow from the stream name or GoPro's documentation.

### Motion and orientation

| Attribute | Meaning | Type | `SCAL` | Unit | Note |
|---|---|---|---|---|---|
| `ACCL` | Acceleration | 3 × `s` | 417 \* | m/s² | Axes as given by `ORIN` |
| `GYRO` | Rotation rate | 3 × `s` | 939 \* | rad/s | Axes as given by `ORIN` |
| `GRAV` | Direction of gravity | 3 × `s` | 32767 | – | Unit vector, axes in the order X, Z, Y \*\* |
| `CORI` | Camera orientation since start | 4 × `s` | 32767 | – | Quaternion, rest position (1, 0, 0, 0) |
| `IORI` | Image orientation vs. camera | 4 × `s` | 32767 | – | Quaternion |

\* HERO11, HERO13 and MISSION 1. The divisor differs on older cameras:

| Camera | `ACCL` | `GYRO` |
|---|--:|--:|
| HERO5 | 418 | 3755 |
| HERO6, HERO7 | 418 | 1878 |
| Fusion | 1 | 939 |
| HERO11, HERO13, MISSION 1 | 417 | 939 |

\*\* The file does not state this order. It was found by comparing `GRAV` with `ACCL` in the time-lapse recordings.

### Position

| Attribute | Meaning | Type | `SCAL` | Unit | Note |
|---|---|---|---|---|---|
| `GPS9` | Position, speed, time, quality | 9 columns | per column | per column | HERO11, HERO13, MISSION 1 |
| `GPS5` | Position and speed | 5 × `l` | per column | per column | HERO5 to HERO11 |

### Exposure and color

| Attribute | Meaning | Type | `SCAL` | Unit | Note |
|---|---|---|---|---|---|
| `SHUT` | Exposure time | `f` | – | s | |
| `ISOE` | ISO value | `S` | – | – | |
| `EVTG` | Exposure value target | `f` | – | (EV) | MISSION 1 only |
| `WBAL` | Color temperature | `S` | – | (K) | |
| `WRGB` | RGB gain | 3 × `f` | – | – | Factor |

### Image content

| Attribute | Meaning | Type | `SCAL` | Unit | Note |
|---|---|---|---|---|---|
| `YAVG` | Average brightness | `B` | – | – | 0 = black, 255 = white |
| `UNIF` | Uniformity | `f` | – | – | 0 to 1, 1 = solid color |
| `HUES` | Predominant hues | `BB` | – | – | Hue and weight; angle = hue · 360/255 |
| `SCEN` | Scene detection | `Ff` | – | – | Class (e.g. `SNOW`, `URBA`) and probability from 0 to 1 |
| `FACE` | Faces: version, confidence, ID, x, y, width, height, smile, blink | `BB`, 5 × `S`, `BB` | per column | – | `SCAL` 65535 for columns 4 to 7, otherwise 1. Position and size from 0 to 1; empty if no face |

### Audio

| Attribute | Meaning | Type | `SCAL` | Unit | Note |
|---|---|---|---|---|---|
| `AALP` | Level: RMS, peak | 2 × `b` | – | dBFS | |
| `WNDM` | Wind processing: active, meter value | 2 × `B` | – | – | Value from 0 to 100 |
| `MWET` | Wet microphones | 3 × `B` | – | – | Wet, all microphones, confidence |

### Internal

| Attribute | Meaning | Type | `SCAL` | Unit | Note |
|---|---|---|---|---|---|
| `FSKP` | Frames skipped | `B` | – | – | Motion lapse only |
| `CSCM` | Compression score | 2 × `B` | – | – | GoPro internal |
| `LOGS` | Log data | `B` | – | – | GoPro internal |
| `GPDP`, `GPDH` | GpDump data, header | `B` | – | – | Internal, not GPS |

## 6. Time of a sample

`STMP` applies to the first sample in payload $k$. If the payload contains $n$ samples, the $i$-th sample (starting at $i = 0$) is spread evenly up to the next payload:

```math
t_i = \frac{1}{10^6}\left(\mathrm{STMP}_k + i \cdot \frac{\mathrm{STMP}_{k+1} - \mathrm{STMP}_k}{n}\right)\ \mathrm{s}
```

- $n$ is the number of *points in time*. For `SCEN`, `HUES` and `FACE`, count the entries in the stream, not the elements inside them.
- If `STMP` is missing, use the payload times of the MP4 file (`stts`). This is the case on HERO5 to HERO7, and on the Fusion for `GPS5`, `MAGN` and `ISOG`.

### Converting STMP to UTC

`STMP` is the time of the camera clock. The `GPS9` points have both `STMP` and a UTC time, so they give the relation between the two. Use only points with good reception, i.e. a 3D fix and a DOP below 5.

- **Short recordings:** add the median of UTC − `STMP` over these points.
- **Recordings of 2 minutes or more:** fit a straight line, because the camera clock drifts. It ran 16 to 62 ppm too fast in the recordings examined, which is about 0.06 to 0.2 s per hour.
- **Use a robust method**, such as the median of the slopes between all pairs of points (Theil-Sen). Ordinary least squares is distorted by outliers.

The `STMP` of single GPS points is not exact:

- It has a jitter, often in steps of about 100 ms.
- At the start and end of a recording, the first and the last GPS point are often 300 to 400 ms off, even with a good fix and DOP. This is not related to a loss of reception, e.g. in a tunnel.
- The images are not affected: their `STMP` are evenly spaced in the stationary time lapses.

## 7. Data types

| Type | Meaning | Bytes |
|:-:|---|--:|
| `b` | Signed integer | 1 |
| `B` | Unsigned integer | 1 |
| `s` | Signed integer | 2 |
| `S` | Unsigned integer | 2 |
| `l` | Signed integer | 4 |
| `L` | Unsigned integer | 4 |
| `j` | Signed integer | 8 |
| `J` | Unsigned integer | 8 |
| `f` | Floating point | 4 |
| `d` | Floating point, double | 8 |
| `q` | Fixed point Q15.16 | 4 |
| `Q` | Fixed point Q31.32 | 8 |
| `c` | Text character | 1 |
| `F` | FourCC | 4 |
| `U` | UTC time as text | 16 |
| `G` | Identifier (UUID) | 16 |
| `?` | Compound, see `TYPE` | – |
| 0 | Container (null byte) | – |

Units and names are single bytes in Latin-1: `0xB2` is the character ², `0xB0` the degree sign.

## 8. Sources

- GoPro, *gpmf-parser*: documentation and `GPMF_common.h`, <https://github.com/gopro/gpmf-parser>, as of 17 November 2026
- Sample files from *minigte*, <https://github.com/cveber-dot/minigte>: `hero11`, `hero13`, `Mission1Pro_motionlapse` and `Mission1Pro_stationarylapse`. They are time-lapse recordings; normal video may contain further attributes. Also `hero07` (normal video), `hero06+ble` (with a Bluetooth sensor), and `hero05`, `hero06` and `fusion` for the comparison of older cameras.
- The clock drift was also measured in three longer recordings of a MISSION 1 PRO (up to 26 minutes), which are not part of the repository.
