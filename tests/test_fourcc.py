"""Unit tests for the fourCC label decoders (minigte.fourCC)."""

from datetime import datetime
from types import SimpleNamespace
import struct

import pytest

from minigte import fourCC


def fake_klv(type_char, size, repeat, rawdata, fourcc='TEST'):
    """Minimal stand-in for KLVData: the label decoders only read these attributes."""
    return SimpleNamespace(fourCC=fourcc, type=ord(type_char), size=size, repeat=repeat, rawdata=rawdata)


# --- map_type ---------------------------------------------------------------

@pytest.mark.parametrize("gpmf_type, struct_type", [
    ('s', 'h'),   # signed 16-bit
    ('S', 'H'),   # unsigned 16-bit
    ('l', 'l'),
    ('L', 'L'),
    ('J', 'Q'),   # unsigned 64-bit
    ('U', 'c'),
    ('B', 'B'),
    ('f', 'f'),
    ('d', 'd'),   # not in the map: passed through unchanged
])
def test_map_type(gpmf_type, struct_type):
    assert fourCC.map_type(ord(gpmf_type)) == struct_type


# --- generic / scalar labels ------------------------------------------------

def test_label_base_decodes_scalar():
    assert fourCC.LabelBase().Build(fake_klv('L', 4, 1, struct.pack('>L', 123456))) == 123456


def test_label_base_signed_short():
    assert fourCC.LabelBase().Build(fake_klv('s', 2, 1, struct.pack('>h', -5) + b'\0\0')) == -5


def test_label_base_without_data_returns_none():
    assert fourCC.LabelBase().Build(fake_klv('L', 4, 0, None)) is None


def test_label_empty_returns_first_bytes():
    raw = bytes(range(16))
    assert fourCC.LabelEmpty().Build(fake_klv('c', 1, 16, raw)) == raw[:10]


def test_label_empty_without_data_returns_none():
    assert fourCC.LabelEmpty().Build(fake_klv('c', 1, 0, None)) is None


def test_string_label_strips_nul_padding():
    assert fourCC.LabelDVNM().Build(fake_klv('c', 1, 11, b'Hero6 Black\0')) == 'Hero6 Black'


def test_string_label_replaces_invalid_utf8():
    assert fourCC.Label_TypecString().Build(fake_klv('c', 1, 3, b'a\xffb\0')) == 'a�b'


def test_gpsu_decodes_utc_timestamp():
    result = fourCC.LabelGPSU().Build(fake_klv('U', 16, 1, b'190218123456.789'))
    assert result == datetime(2019, 2, 18, 12, 34, 56, 789000)


# --- SCAL -------------------------------------------------------------------

def test_scal_single_value():
    assert fourCC.LabelSCAL().Build(fake_klv('s', 2, 1, struct.pack('>h', 100) + b'\0\0')) == 100


def test_scal_multiple_values_returns_tuple():
    values = (10000000, 10000000, 1000, 1000, 100)
    raw = struct.pack('>5l', *values)
    assert fourCC.LabelSCAL().Build(fake_klv('l', 4, 5, raw)) == values


# --- XYZ sensors ------------------------------------------------------------

@pytest.mark.parametrize("label", [fourCC.LabelACCL, fourCC.LabelGYRO])
def test_xyz_decodes_three_axes(label):
    result = label().Build(fake_klv('s', 6, 1, struct.pack('>3h', -1, 2, 3) + b'\0\0'))
    assert result == fourCC.XYZData(-1, 2, 3)


def test_xyz_rejects_invalid_size():
    with pytest.raises(Exception, match="Invalid length"):
        fourCC.LabelACCL().Build(fake_klv('s', 8, 1, b'\0' * 8))


# --- UNIT -------------------------------------------------------------------

def test_unit_with_five_fields():
    raw = b'deg' + b'deg' + b'm\0\0' + b'm/s' + b'm/s'
    result = fourCC.LabelUNIT().Build(fake_klv('c', 3, 5, raw))
    assert result == fourCC.UNITData('deg', 'deg', 'm', 'm/s', 'm/s')


def test_unit_with_other_field_count_returns_none():
    assert fourCC.LabelUNIT().Build(fake_klv('c', 1, 2, b'ss\0\0')) is None


# --- GPS5 -------------------------------------------------------------------

def test_gps5_decodes_repeated_samples():
    samples = [(404000000, -37000000, 650000, 5000, 600),
               (404000100, -37000100, 651000, 5100, 610)]
    raw = b''.join(struct.pack('>5l', *s) for s in samples)
    result = fourCC.LabelGPS5().Build(fake_klv('l', 20, 2, raw))
    assert result == [fourCC.GPSData(*s) for s in samples]


def test_gps5_without_data_returns_one_empty_point():
    assert fourCC.LabelGPS5().Build(fake_klv('l', 20, 0, None)) == [fourCC.GPSData(0, 0, 0, 0, 0)]


# --- GPS9 (Hero 11+) --------------------------------------------------------

def test_gps9_decodes_repeated_samples():
    samples = [(404000000, -37000000, 650000, 5000, 600, 8000, 3600500, 150, 3),
               (404000100, -37000100, 651000, 5100, 610, 8000, 3600600, 160, 2)]
    raw = b''.join(struct.pack('>7l2H', *s) for s in samples)
    result = fourCC.LabelGPS9().Build(fake_klv('?', 32, 2, raw))
    assert result == [fourCC.GPS9Data(*s) for s in samples]


def test_gps9_without_data_returns_one_empty_point():
    assert fourCC.LabelGPS9().Build(fake_klv('?', 32, 0, None)) == [fourCC.GPS9Data(*([0] * 9))]


# --- Karma drone: GPRI / SYST -----------------------------------------------

def test_gpri_decodes_karma_gps_record():
    values = (1234567, 404000000, -37000000, 650000, 500, 600, 1, 2, 3, 4)
    raw = struct.pack('>Q3l4H2B', *values)
    assert fourCC.LabelGPRI().Build(fake_klv('?', 30, 1, raw)) == fourCC.KARMAGPSData(*values)


def test_gpri_without_data_returns_empty_point():
    assert fourCC.LabelGPRI().Build(fake_klv('?', 30, 0, None)) == fourCC.GPSData(0, 0, 0, 0, 0)


def test_syst_decodes_two_uint64():
    raw = struct.pack('>2Q', 157543570, 1491123456789)
    assert fourCC.LabelSYST().Build(fake_klv('?', 16, 1, raw)) == fourCC.SYSTData(157543570, 1491123456789)


def test_syst_without_data_returns_zeros():
    assert fourCC.LabelSYST().Build(fake_klv('?', 16, 0, None)) == fourCC.SYSTData(0, 0)


# --- GPSP translation -------------------------------------------------------

@pytest.mark.parametrize("gpsp, label", [
    (0, "Ideal"),
    (100, "Ideal"),
    (101, "Excellent"),
    (500, "Good"),
    (999, "Moderate"),
    (2000, "Fair"),
    (2001, "Poor"),
    (99999, "Poor"),
])
def test_gpsp_xlate(gpsp, label):
    assert fourCC.LabelGPSP.xlate(gpsp) == label


# --- Manage / label table ---------------------------------------------------

def test_manage_dispatches_on_fourcc():
    klv = fake_klv('c', 1, 6, b'Hero7\0', fourcc='DVNM')
    assert fourCC.Manage(klv) == 'Hero7'


def test_manage_unknown_fourcc_returns_false_silently(capsys):
    assert fourCC.Manage(fake_klv('c', 1, 4, b'abcd', fourcc='ZZZZ')) is False
    assert capsys.readouterr() == ('', '')     # reported once per stream by gpmf.parseStream


def test_is_known():
    assert fourCC.is_known('GPS5')
    assert not fourCC.is_known('ZZZZ')


def test_all_labels_are_label_classes():
    for key, label in fourCC.labels.items():
        assert len(key) == 4, key
        assert issubclass(label, fourCC.LabelBase), key
        label()  # every decoder can be instantiated
