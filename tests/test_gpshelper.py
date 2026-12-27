"""Unit tests for the GPX / KML / CSV writers (minigte.gpshelper)."""

import csv
from datetime import datetime, timedelta, timezone
import io
import xml.etree.ElementTree as ET

import pytest

from minigte import _gpshelper as gpshelper
from minigte._gpshelper import GPSPoint

GPX_NS = {'gpx': 'http://www.topografix.com/GPX/1/1'}
KML_NS = {'kml': 'http://www.opengis.net/kml/2.2'}

T0 = datetime(2020, 1, 2, 3, 4, 5, 600000, tzinfo=timezone.utc)


def make_point(i=0, name='GPS5'):
    return GPSPoint(40.0 + i / 1000, -3.0 - i / 1000, 600.0 + i, T0 + timedelta(seconds=i), 5.0 + i, name)


# --- time formatting ----------------------------------------------------------

def test_utc_time():
    assert gpshelper.UTCTime(T0) == '2020-01-02T03:04:05.600000Z'


def test_csv_time_keeps_milliseconds():
    assert gpshelper.CSVTime(T0) == '2020/01/02 03:04:05.600'


# --- GPSPoint -----------------------------------------------------------------

def test_gps_point_fields():
    p = make_point(1, 'GPS9')
    assert (p.latitude, p.longitude, p.elevation, p.speed, p.name) == (40.001, -3.001, 601.0, 6.0, 'GPS9')
    assert p.time == T0 + timedelta(seconds=1)
    assert (p.hr, p.cad, p.distance, p.power, p.temperature) == (0, 0, 0, 0, 0)


def test_gps_point_default_time_is_creation_time():
    before = datetime.now()
    p = GPSPoint()
    assert before <= p.time <= datetime.now()


def test_gps_point_default_times_are_independent():
    assert GPSPoint().time is not GPSPoint().time


# --- GPS9 priority --------------------------------------------------------------

def test_prioritize_keeps_only_gps9_when_present():
    points = [make_point(0, 'GPS5'), make_point(1, 'GPS9'), make_point(2, 'GPS5'), make_point(3, 'GPS9')]
    assert [p.elevation for p in gpshelper._prioritize_gps9(points)] == [601.0, 603.0]


def test_prioritize_keeps_all_without_gps9():
    points = [make_point(0, 'GPS5'), make_point(1, '')]
    assert gpshelper._prioritize_gps9(points) == points


def test_prioritize_empty():
    assert gpshelper._prioritize_gps9([]) == []


# --- CSV ------------------------------------------------------------------------

def test_csv_header_and_rows():
    rows = list(csv.reader(io.StringIO(gpshelper.generate_CSV([make_point(0), make_point(1)]))))
    assert rows[0] == ['latitude', 'longitude', 'elevation', 'time', 'hr', 'name',
                       'cadence', 'speed', 'distance', 'power', 'temperature']
    assert rows[1] == ['40.0', '-3.0', '600.0', '2020-01-02T03:04:05.600000Z', '0', 'GPS5',
                       '0', '5.0', '0', '0', '0']
    assert len(rows) == 3


def test_csv_quotes_all_fields():
    first_line = gpshelper.generate_CSV([make_point()]).splitlines()[0]
    assert first_line.startswith('"latitude","longitude"')


def test_csv_prefers_gps9():
    rows = list(csv.reader(io.StringIO(gpshelper.generate_CSV([make_point(0, 'GPS5'), make_point(1, 'GPS9')]))))
    assert [r[5] for r in rows[1:]] == ['GPS9']


def test_csv_without_points_has_only_header():
    assert len(gpshelper.generate_CSV([]).splitlines()) == 1


# --- GPX ------------------------------------------------------------------------

def test_gpx_is_well_formed_with_all_points():
    root = ET.fromstring(gpshelper.generate_GPX([make_point(0), make_point(1)], T0, trk_name='Hero7 Black'))

    assert root.find('gpx:trk/gpx:name', GPX_NS).text == 'Hero7 Black'
    assert root.find('gpx:metadata/gpx:time', GPX_NS).text == '2020-01-02T03:04:05.600000Z'

    trkpts = root.findall('gpx:trk/gpx:trkseg/gpx:trkpt', GPX_NS)
    assert [(t.get('lat'), t.get('lon')) for t in trkpts] == [('40.0', '-3.0'), ('40.001', '-3.001')]
    assert trkpts[1].find('gpx:ele', GPX_NS).text == '601.0'
    assert trkpts[1].find('gpx:time', GPX_NS).text == '2020-01-02T03:04:06.600000Z'
    assert trkpts[1].find('gpx:fourcc_type', GPX_NS).text == 'GPS5'


def test_gpx_start_time_defaults_to_first_point():
    root = ET.fromstring(gpshelper.generate_GPX([make_point(5), make_point(6)]))
    assert root.find('gpx:metadata/gpx:time', GPX_NS).text == '2020-01-02T03:04:10.600000Z'


def test_gpx_prefers_gps9():
    root = ET.fromstring(gpshelper.generate_GPX([make_point(0, 'GPS5'), make_point(1, 'GPS9')], T0))
    assert len(root.findall('gpx:trk/gpx:trkseg/gpx:trkpt', GPX_NS)) == 1


def test_gpx_without_points_is_empty():
    assert gpshelper.generate_GPX([]) == ''


# --- KML ------------------------------------------------------------------------

def test_kml_coordinates_are_lon_lat_ele():
    root = ET.fromstring(gpshelper.generate_KML([make_point(0), make_point(1)]))
    coords = root.find('.//kml:coordinates', KML_NS).text.split()
    assert coords == ['-3.0,40.0,600.0', '-3.001,40.001,601.0']


def test_kml_prefers_gps9():
    root = ET.fromstring(gpshelper.generate_KML([make_point(0, 'GPS5'), make_point(1, 'GPS9')]))
    assert root.find('.//kml:coordinates', KML_NS).text.split() == ['-3.001,40.001,601.0']


# --- DashWare CSV -----------------------------------------------------------------

def test_dashware_csv():
    text = gpshelper.generate_CSV_DashWare([make_point(0), make_point(1)])
    # The header lines end with "\n" but rows are joined with os.linesep,
    # so compare line by line regardless of line endings.
    lines = text.splitlines()
    assert lines[0] == 'DashWare GPX CSV File'
    assert lines[1].startswith('Time,Latitude,Longitude,Elevation')
    assert lines[2].startswith('2020/01/02 03:04:05.600,40.0,-3.0,600.0,')
    assert len(lines) == 4
