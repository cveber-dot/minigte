"""Unit tests for the GPX / KML / CSV writers (minigte.gpshelper)."""

import csv
from datetime import datetime, timedelta, timezone
import io
import xml.etree.ElementTree as ET

import pytest

from minigte import _gpshelper as gpshelper
from minigte._gpshelper import GPSPoint

GPX_NS = {'gpx': 'http://www.topografix.com/GPX/1/1',
          'gpxtpx': 'http://www.garmin.com/xmlschemas/TrackPointExtension/v2'}
KML_NS = {'kml': 'http://www.opengis.net/kml/2.2'}

T0 = datetime(2020, 1, 2, 3, 4, 5, 600000, tzinfo=timezone.utc)


def make_point(i=0, name='GPS5'):
    return GPSPoint(40.0 + i / 1000, -3.0 - i / 1000, 600.0 + i, T0 + timedelta(seconds=i), 5.0 + i, name)


# --- time formatting ----------------------------------------------------------

def test_utc_time():
    assert gpshelper.UTCTime(T0) == '2020-01-02T03:04:05.600Z'
    assert gpshelper.UTCTime(T0.replace(microsecond=5000)) == '2020-01-02T03:04:05.005Z'


# --- GPSPoint -----------------------------------------------------------------

def test_gps_point_fields():
    p = make_point(1, 'GPS9')
    assert (p.latitude, p.longitude, p.elevation, p.speed, p.name) == (40.001, -3.001, 601.0, 6.0, 'GPS9')
    assert p.time == T0 + timedelta(seconds=1)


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
    assert rows[0] == ['GPS5_time', 'GPS5_latitude', 'GPS5_longitude', 'GPS5_elevation',
                       'GPS5_speed', 'GPS5_speed3d', 'GPS5_fix', 'GPS5_dop']
    # 3D speed, fix and DOP are unknown
    assert rows[1] == ['2020-01-02T03:04:05.600Z', '40.0', '-3.0', '600.0', '5.0', '', '', '']
    assert len(rows) == 3


def test_csv_and_gpx_have_fix_and_dop():
    point = GPSPoint(40.0, -3.0, 600.0, T0, 5.0, 'GPS9', speed3d=6.0, fix=3, dop=1.5)
    row = list(csv.DictReader(io.StringIO(gpshelper.generate_CSV([point]))))[0]
    assert (row['GPS9_speed3d'], row['GPS9_fix'], row['GPS9_dop']) == ('6.0', '3', '1.5')
    trkpt = ET.fromstring(gpshelper.generate_GPX([point])).find('.//gpx:trkpt', GPX_NS)
    assert [(e.tag.split('}')[1], e.text) for e in trkpt][2:4] == [('fix', '3d'), ('pdop', '1.5')]


def test_csv_quotes_all_fields():
    first_line = gpshelper.generate_CSV([make_point()]).splitlines()[0]
    assert first_line.startswith('"GPS5_time","GPS5_latitude"')


def test_csv_prefers_gps9():
    rows = list(csv.reader(io.StringIO(gpshelper.generate_CSV([make_point(0, 'GPS5'), make_point(1, 'GPS9')]))))
    assert rows[0][0] == 'GPS9_time'
    assert [r[3] for r in rows[1:]] == ['601.0']


def test_csv_without_points_has_only_header():
    line, = gpshelper.generate_CSV([], 'GPS5').splitlines()
    assert line.startswith('"GPS5_time"')


# --- GPX ------------------------------------------------------------------------

def test_gpx_is_well_formed_with_all_points():
    root = ET.fromstring(gpshelper.generate_GPX([make_point(0), make_point(1)], T0, 'Hero7 Black'))

    assert root.get('creator') == 'minigte'
    assert root.find('gpx:trk/gpx:name', GPX_NS).text == 'Hero7 Black, 2020-01-02 03:04 UTC'
    assert root.find('gpx:trk/gpx:desc', GPX_NS).text == (
        '2 GPS points, 2020-01-02 03:04:05 to 03:04:06 UTC. Recorded with Hero7 Black (GPS5). Created with minigte.')
    assert root.find('gpx:metadata/gpx:time', GPX_NS).text == '2020-01-02T03:04:05.600Z'

    trkpts = root.findall('gpx:trk/gpx:trkseg/gpx:trkpt', GPX_NS)
    assert [(t.get('lat'), t.get('lon')) for t in trkpts] == [('40.0', '-3.0'), ('40.001', '-3.001')]
    assert trkpts[1].find('gpx:ele', GPX_NS).text == '601.0'
    assert trkpts[1].find('gpx:time', GPX_NS).text == '2020-01-02T03:04:06.600Z'


def test_gpx_has_only_elements_of_the_schema_in_the_right_order():
    root = ET.fromstring(gpshelper.generate_GPX([make_point()], T0))
    def children(path):
        return [e.tag.split('}')[1] for e in root.find(path, GPX_NS)]
    assert [e.tag.split('}')[1] for e in root] == ['metadata', 'trk']
    assert children('gpx:trk') == ['name', 'desc', 'trkseg']
    assert children('gpx:trk/gpx:trkseg/gpx:trkpt') == ['ele', 'time', 'extensions']


def test_gpx_declares_only_namespaces_that_are_used():
    text = gpshelper.generate_GPX([make_point()], T0)
    declared = dict(ns for _, ns in ET.iterparse(io.StringIO(text), ['start-ns']))
    assert set(declared) == {'', 'xsi', 'gpxtpx'}
    assert all(f'<{prefix}:' in text or f' {prefix}:' in text for prefix in declared if prefix)


def test_gpx_numbers_have_no_exponent():
    point = GPSPoint(0.0000123, -0.00005, 0.00001, T0)
    trkpt = ET.fromstring(gpshelper.generate_GPX([point], T0)).find('.//gpx:trkpt', GPX_NS)
    assert (trkpt.get('lat'), trkpt.get('lon')) == ('0.0000123', '-0.00005')
    assert trkpt.find('gpx:ele', GPX_NS).text == '0.00001'


def test_gpx_extension_has_only_the_speed():
    root = ET.fromstring(gpshelper.generate_GPX([make_point()], T0))
    extension = root.find('.//gpxtpx:TrackPointExtension', GPX_NS)
    assert [(e.tag.split('}')[1], e.text) for e in extension] == [('speed', '5.0')]


def test_gpx_start_time_defaults_to_first_point():
    root = ET.fromstring(gpshelper.generate_GPX([make_point(5), make_point(6)]))
    assert root.find('gpx:metadata/gpx:time', GPX_NS).text == '2020-01-02T03:04:10.600Z'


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


def kml_texts(*args, **kwargs):
    root = ET.fromstring(gpshelper.generate_KML(*args, **kwargs))
    return [root.find(f'kml:Document/{path}', KML_NS).text
            for path in ('kml:name', 'kml:description', 'kml:Placemark/kml:description')]


def test_kml_texts():
    assert kml_texts([make_point(0), make_point(1)], 'Hero7 Black') == [
        'Hero7 Black, 2020-01-02 03:04 UTC',
        '2 GPS points, 2020-01-02 03:04:05 to 03:04:06 UTC. Created with minigte.',
        'Recorded with Hero7 Black (GPS5)']


def test_kml_texts_do_not_call_shifted_times_utc():
    assert 'UTC' not in ''.join(kml_texts([make_point()], 'Hero7 Black', time_shift=3600))


def test_kml_texts_past_midnight():
    description = kml_texts([make_point(0), make_point(86400)], 'Hero7 Black')[1]
    assert '2020-01-02 03:04:05 to 2020-01-03 03:04:05 UTC' in description


def test_kml_without_points():
    assert kml_texts([], 'Hero7 Black')[:2] == ['Hero7 Black', 'No GPS points. Created with minigte.']


def test_device_name_is_escaped():
    device = 'A&B <1>'
    assert kml_texts([make_point()], device)[0].startswith(device)
    root = ET.fromstring(gpshelper.generate_GPX([make_point()], device=device))
    assert root.find('gpx:trk/gpx:name', GPX_NS).text.startswith(device)


def test_kml_prefers_gps9():
    root = ET.fromstring(gpshelper.generate_KML([make_point(0, 'GPS5'), make_point(1, 'GPS9')]))
    assert root.find('.//kml:coordinates', KML_NS).text.split() == ['-3.001,40.001,601.0']
