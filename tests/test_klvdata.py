"""Unit tests for the KLV record reader (minigte.klvdata)."""

import struct

import pytest

from minigte._klvdata import KLVData


@pytest.mark.parametrize("n, padded", [(0, 0), (1, 4), (3, 4), (4, 4), (5, 8), (30, 32)])
def test_pad_to_32_bits(n, padded):
    klv = KLVData(struct.pack('>4sBBH', b'EMPT', 0, 0, 0), 0)
    assert klv.pad(n) == padded


def test_header_and_payload(klv):
    data = klv('DVNM', 'c', 1, 11, b'Hero6 Black')
    record = KLVData(data, 0)

    assert record.fourCC == 'DVNM'
    assert record.type == ord('c')
    assert record.size == 1
    assert record.repeat == 11
    assert record.length == 11
    assert record.padded_length == 12
    assert record.rawdata == b'Hero6 Black\0'   # raw data includes padding
    assert record.data == 'Hero6 Black'          # decoded by the fourCC label


def test_reads_at_offset(klv):
    data = klv('EMPT', 'c', 1, 4, b'abcd') + klv('TSMP', 'L', 4, 1, struct.pack('>L', 42))
    record = KLVData(data, 12)
    assert record.fourCC == 'TSMP'
    assert record.data == 42


def test_container_has_no_raw_data(container, klv):
    data = container('DEVC', klv('DVNM', 'c', 1, 4, b'Test'))
    record = KLVData(data, 0)
    assert record.fourCC == 'DEVC'
    assert record.type == 0
    assert record.rawdata is None
    assert record.data is None


def test_empty_record_has_no_raw_data(klv):
    record = KLVData(klv('GPS5', 'l', 20, 0), 0)
    assert record.rawdata is None
    # GPS5 without data decodes to one "empty" point
    assert record.data == [(0, 0, 0, 0, 0)]


def test_non_utf8_fourcc_becomes_erru(klv):
    record = KLVData(klv(b'\xd8R\x11\x05', 'c', 1, 4, b'abcd'), 0)
    assert record.fourCC == 'ERRU'


def test_skip_is_false_for_known_labels(klv):
    assert not KLVData(klv('DVNM', 'c', 1, 4, b'Test'), 0).skip()


def test_str_contains_fields(klv):
    text = str(KLVData(klv('DVNM', 'c', 1, 4, b'Test'), 0))
    assert 'fourCC=DVNM' in text
    assert 'type=c' in text
    assert 'data={Test}' in text
    assert '54 65 73 74' in text  # hex dump of the raw data


def test_str_of_container(container):
    text = str(KLVData(container('DEVC'), 0))
    assert 'type=null' in text
    assert 'raw=[null]' in text
