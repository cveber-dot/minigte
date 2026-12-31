"""Unit tests for the telemetry table: read_dataframe() with tags."""

import struct

import pandas as pd
import pytest

import minigte
from minigte._gpmftree import Block
from minigte._table import build_table, sample_times


TIME_LAPSES = ['hero11', 'hero13', 'Mission1Pro_motionlapse', 'Mission1Pro_motionlapse_GPSOff', 'Mission1Pro_stationarylapse']
WITH_GPS9 = [s for s in TIME_LAPSES if not s.endswith('GPSOff')]
WITHOUT_STMP = ['hero05', 'hero06', 'hero06+ble', 'hero07']


def read(samples_dir, sample, tags='all'):
    return minigte.read_dataframe(samples_dir / f'{sample}.bin', binary=True, tags=tags)


def block(fourcc, stmp, count):
    return Block(1, 'Camera', fourcc, '', ('',), [(0,)] * count, {}, stmp, None)


@pytest.fixture
def stream(klv, container):
    """Factory: one block of a stream, with an optional time stamp in microseconds."""
    def build(stmp, *entries, device=1):
        time = [] if stmp is None else [klv('STMP', 'J', 8, 1, struct.pack('>Q', stmp))]
        return container('DEVC', klv('DVID', 'L', 4, 1, struct.pack('>L', device)), container('STRM', *time, *entries))
    return build


# --- time of the samples ------------------------------------------------------------

def test_samples_are_spread_up_to_the_next_block():
    # the last block continues with the interval of the previous one
    assert sample_times([block('ACCL', 1000, 4), block('ACCL', 1400, 2), block('ACCL', 1500, 2)]) == [
        1000, 1100, 1200, 1300, 1400, 1450, 1500, 1550]


def test_unknown_times():
    assert sample_times([block('ACCL', None, 2)]) == [None, None]
    assert sample_times([block('ACCL', 1000, 3)]) == [1000, None, None]


def test_list_data_use_the_image_times():
    images = [100, 130, 200, 290]
    blocks = [block('SCEN', 100, 2), block('SCEN', 200, 2)]
    assert sample_times(blocks, images) == images
    assert sample_times(blocks) == [100, 150, 200, 250]
    # images that do not match are not used
    assert sample_times(blocks, [100, 110, 120, 200]) == [100, 150, 200, 250]


# --- table ----------------------------------------------------------------------------

def test_same_time_stamp_shares_a_row(klv, stream):
    df = build_table(stream(20, klv('ISOE', 'S', 2, 1, b'\0\x64')) + stream(20, klv('WBAL', 'S', 2, 1, b'\x15\x7c'))
                     + stream(10, klv('YAVG', 'B', 1, 1, b'\7')), 'all')
    assert list(df.columns) == ['STMP', 'datetime', 'ISOE', 'WBAL', 'YAVG']
    assert df['STMP'].tolist() == [0.00001, 0.00002]  # seconds
    assert (df['ISOE'][1], df['WBAL'][1], df['YAVG'][0]) == (100, 5500, 7)
    assert df['ISOE'].isna().tolist() == [True, False]


def test_hues_are_in_degrees(klv, stream):
    df = build_table(stream(0, klv('TYPE', 'c', 1, 2, b'BB'), klv('HUES', '?', 2, 3, bytes([0, 9, 85, 8, 255, 7]))), 'all')
    assert df.drop(columns='datetime').iloc[0].to_dict() == {'STMP': 0, 'HUES_1_hue': 0, 'HUES_1_weight': 9, 'HUES_2_hue': 120, 'HUES_2_weight': 8,
                                    'HUES_3_hue': 360, 'HUES_3_weight': 7}


def test_no_value_is_lost_if_a_time_stamp_repeats(klv, stream):
    df = build_table(stream(10, klv('YAVG', 'B', 1, 1, b'\1')) + stream(10, klv('YAVG', 'B', 1, 1, b'\2')), 'all')
    assert (df['STMP'].tolist(), df['YAVG'].tolist()) == ([0.00001, 0.00001], [1, 2])


def test_streams_without_time_stamp_are_appended(klv, stream):
    df = build_table(stream(None, klv('ISOG', 'B', 1, 2, b'\1\2')) + stream(10, klv('YAVG', 'B', 1, 1, b'\7')), 'all')
    assert df['STMP'].isna().tolist() == [False, True, True]
    assert df['ISOG'].tolist()[1:] == [1, 2]


@pytest.mark.parametrize("orin, expected", [('ZXY', (2, 3, 1)), ('YxZ', (-2, 1, 3)), (None, (2, 3, 1))])
def test_axes_are_sorted(klv, stream, orin, expected):
    entries = [klv('ORIN', 'c', 1, 3, orin.encode())] if orin else []
    df = build_table(stream(0, *entries, klv('ACCL', 's', 6, 1, struct.pack('>3h', 1, 2, 3))), 'all')
    assert list(df.columns) == ['STMP', 'datetime', 'ACCL_x', 'ACCL_y', 'ACCL_z']
    assert tuple(df.iloc[0, 2:]) == expected


def test_same_stream_of_two_devices(klv, stream):
    df = build_table(stream(0, klv('ISOE', 'B', 1, 1, b'\1')) + stream(0, klv('ISOE', 'B', 1, 1, b'\2'), device=7), 'all')
    assert list(df.columns) == ['STMP', 'datetime', 'ISOE_1', 'ISOE_7']


def test_unknown_stream_gets_numbered_columns(klv, stream):
    df = build_table(stream(0, klv('WXYZ', 's', 4, 1, struct.pack('>2h', 5, 6))), 'all')
    assert df.drop(columns='datetime').iloc[0].to_dict() == {'STMP': 0, 'WXYZ_1': 5, 'WXYZ_2': 6}


# --- read_dataframe ---------------------------------------------------------------------

@pytest.mark.parametrize("sample", TIME_LAPSES)
def test_one_sorted_row_per_time_stamp(samples_dir, sample):
    df = read(samples_dir, sample)
    assert df.columns[0] == 'STMP'
    assert df['STMP'].notna().all()
    assert df['STMP'].is_monotonic_increasing and df['STMP'].is_unique
    assert not df.drop(columns=['STMP', 'datetime']).isna().all(axis=1).any()


@pytest.mark.parametrize("sample", TIME_LAPSES)
def test_scenes_and_brightness_of_an_image_share_a_row(samples_dir, sample):
    df = read(samples_dir, sample)
    scenes = df[df['SCEN_SNOW'].notna()]
    assert len(scenes) > 0
    assert scenes[['YAVG', 'HUES_1_hue']].notna().all(axis=None)
    exposure = df[df['SHUT'].notna()]
    assert exposure[['ISOE', 'WBAL', 'WRGB_red', 'CORI_1', 'GRAV_z']].notna().all(axis=None)


@pytest.mark.parametrize("sample", WITH_GPS9)
def test_gps9_columns_match_the_gps_dataframe(samples_dir, sample):
    gps = minigte.read_dataframe(samples_dir / f'{sample}.bin', binary=True)
    df = read(samples_dir, sample)
    df = df[df['GPS9_time'].notna()]
    assert len(gps.columns) == 10
    for column in gps.columns[2:]:
        assert df[column].tolist() == gps[column].tolist(), column


@pytest.mark.parametrize("sample", ['hero05', 'hero06', 'hero07', 'fusion'])
def test_gps5_columns_match_the_gps_dataframe(samples_dir, sample):
    gps = minigte.read_dataframe(samples_dir / f'{sample}.bin', binary=True)
    df = read(samples_dir, sample, ['GPS5'])
    assert len(gps.columns) == 10
    for column in gps.columns[2:]:
        assert df[column].tolist() == gps[column].tolist(), column


@pytest.mark.parametrize("sample", WITHOUT_STMP)
def test_older_cameras_have_no_time_stamps(samples_dir, sample):
    df = read(samples_dir, sample)
    assert df['STMP'].isna().all()
    assert df[['ACCL_x', 'GYRO_x', 'GPS5_latitude', 'SHUT']].notna().any().all()


@pytest.mark.parametrize("sample", WITH_GPS9)
def test_gravity_vector_agrees_with_the_accelerometer(samples_dir, sample):
    mean = read(samples_dir, sample, ['ACCL', 'GRAV']).mean()
    for axis in 'xyz':
        assert mean[f'ACCL_{axis}'] / 9.81 == pytest.approx(mean[f'GRAV_{axis}'], abs=0.04)


def test_time_stamps_are_in_seconds(samples_dir):
    images = read(samples_dir, 'Mission1Pro_stationarylapse', ['SHUT'])
    assert images['STMP'].dtype == 'float64'
    assert images['STMP'][0] == 0.035199
    assert images['STMP'].diff().dropna().tolist() == pytest.approx([0.5] * 582, abs=0.0001)


def test_dop_is_not_multiplied_by_100(samples_dir):
    assert read(samples_dir, 'hero11', ['GPS9'])['GPS9_dop'][0] == 3.96
    assert read(samples_dir, 'hero07', ['GPS5'])['GPS5_dop'][0] == 1.54
    assert minigte.read_dataframe(samples_dir / 'hero11.bin', binary=True)['GPS9_dop'][0] == 3.96


def test_works_without_gps(samples_dir):
    df = read(samples_dir, 'Mission1Pro_motionlapse_GPSOff')
    assert not [c for c in df.columns if c.startswith('GPS')]


def test_internal_data_only_if_named(samples_dir):
    assert not [c for c in read(samples_dir, 'hero13').columns if c.startswith('LOGS')]
    logs = read(samples_dir, 'hero13', ['LOGS'])
    assert list(logs.columns) == ['STMP', 'datetime', 'LOGS']
    assert isinstance(logs['LOGS'][0], bytes)


def test_selected_tags(samples_dir):
    everything = read(samples_dir, 'hero11')
    df = read(samples_dir, 'hero11', ['SCEN', 'ISOE'])
    assert {c.split('_')[0] for c in df.columns} == {'STMP', 'datetime', 'SCEN', 'ISOE'}
    selected = everything[everything['ISOE'].notna() | everything['SCEN_SNOW'].notna()].reset_index(drop=True)
    pd.testing.assert_frame_equal(df, selected[df.columns])
    pd.testing.assert_frame_equal(read(samples_dir, 'hero11', 'ISOE'), read(samples_dir, 'hero11', ['ISOE']))


def test_missing_tag_is_reported(samples_dir, caplog):
    df = read(samples_dir, 'hero13', ['GPS5'])
    assert (list(df.columns), len(df)) == (['STMP', 'datetime'], 0)
    assert 'no telemetry stream with this name: GPS5' in caplog.text


def test_default_is_gps_only(samples_dir):
    df = minigte.read_dataframe(samples_dir / 'hero11.bin', binary=True)
    assert len(df) == 679
    assert {c.split('_')[0] for c in df.columns} == {'STMP', 'datetime', 'GPS9'}


@pytest.mark.parametrize("option", [{'skip_bad_fix': True}, {'skip_high_dop': True}, {'dop_limit': 5}, {'time_shift': 1}])
def test_gps_options_cannot_be_combined_with_tags(samples_dir, option):
    with pytest.raises(ValueError, match='cannot be combined with tags'):
        minigte.read_dataframe(samples_dir / 'hero11.bin', binary=True, tags='all', **option)
