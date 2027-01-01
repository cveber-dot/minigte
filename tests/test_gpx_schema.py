"""Validate the GPX export against the official GPX 1.1 schema.

schemas/gpx.xsd is an unchanged copy of https://www.topografix.com/GPX/1/1/gpx.xsd.
The schema allows any content in <extensions>, so the Garmin extension is not validated here.
"""

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

import minigte
from minigte._gpshelper import GPSPoint, generate_GPX

etree = pytest.importorskip('lxml.etree', reason='lxml is not installed (pip install -e . --group dev)')

SAMPLES = sorted(p.stem for p in (Path(__file__).parents[1] / 'samples').glob('*.bin') if 'GPSOff' not in p.stem)
T0 = datetime(2020, 1, 2, 3, 4, 5, 600000, tzinfo=timezone.utc)


@pytest.fixture(scope='module')
def schema():
    return etree.XMLSchema(etree.parse(Path(__file__).parent / 'schemas' / 'gpx.xsd'))


def errors(schema, text):
    """Return the schema errors of a GPX text."""
    schema.validate(etree.fromstring(text.encode('utf-8')))
    return [f'line {e.line}: {e.message}' for e in schema.error_log]


@pytest.mark.parametrize("sample", SAMPLES)
def test_samples_are_valid(schema, samples_dir, sample):
    track = minigte.read_gps(samples_dir / f'{sample}.bin', binary=True)
    assert errors(schema, track.to_gpx())[:5] == []


@pytest.mark.parametrize("points, options", [
    ([GPSPoint(0.0000123, -0.00005, 0.00001, T0, 0.00001, 'GPS9')], {}),
    ([GPSPoint(40.0, -3.0, 600.0, T0, 5.0, 'GPS9', speed3d=6.0, fix=f, dop=d)
      for f, d in ((0, 99.99), (1, None), (2, 0.00001), (3, 1.5), (None, 1.0))], {}),
    ([GPSPoint(-90.0, -180.0, -400.5, T0, 0.0, 'GPS5')], {}),
    ([GPSPoint(40.0, -3.0, 600.0, T0, 5.0, 'GPS9')], {'device': 'A&B <1> "ü"'}),
    ([GPSPoint(40.0, -3.0, 600.0, T0 + timedelta(hours=h), 5.0, 'GPS9') for h in (0, 24)], {'time_shift': 3600}),
], ids=['near zero', 'fix and DOP', 'limits', 'special characters', 'shifted, past midnight'])
def test_special_cases_are_valid(schema, points, options):
    assert errors(schema, generate_GPX(points, T0, **options)) == []


@pytest.mark.parametrize("old, new, message", [
    ('<ele>', '<fourcc_type>GPS9</fourcc_type><ele>', 'fourcc_type'),
    ('lat="40.0"', 'lat="5e-05"', '5e-05'),
    ('creator="minigte"', '', 'creator'),
])
def test_errors_are_found(schema, old, new, message):
    """Make sure that the validation itself works."""
    text = generate_GPX([GPSPoint(40.0, -3.0, 600.0, T0, 5.0, 'GPS9')], T0)
    assert old in text
    assert message in ' '.join(errors(schema, text.replace(old, new)))
