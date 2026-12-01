from pathlib import Path
import struct

import pytest

from minigte import config

SAMPLES_DIR = (Path(__file__).parent / '..' / 'samples').resolve()


def build_klv(fourcc, type_char, size, repeat, payload=b''):
    """Encode one GPMF KLV record: 8-byte header + payload padded to 32 bits.

    type_char is the GPMF type letter ('l', 'c', 'J', ...), or None for a
    nested container (type 0). For containers, pass the children's bytes as
    payload; size/repeat are then informational only (the parser walks into
    the container instead of skipping it).
    """
    if isinstance(fourcc, str):
        fourcc = fourcc.encode('ascii')
    type_byte = 0 if type_char is None else ord(type_char)
    header = struct.pack('>4sBBH', fourcc, type_byte, size, repeat)
    padding = b'\0' * (-len(payload) % 4)
    return header + payload + padding


def build_container(fourcc, *children):
    """Encode a nested container (e.g. DEVC, STRM) holding the given child records."""
    body = b''.join(children)
    return build_klv(fourcc, None, 1, len(body), body)


@pytest.fixture
def klv():
    """Builder for raw KLV records: klv(fourcc, type_char, size, repeat, payload)."""
    return build_klv


@pytest.fixture
def container():
    """Builder for nested KLV containers: container(fourcc, *children_bytes)."""
    return build_container


@pytest.fixture(autouse=True)
def isolated_config(tmp_path_factory, monkeypatch):
    """Keep tests independent of the developer's own minigte.conf.

    The config file path is redirected to an (initially absent) file in a
    temporary directory. Tests that need a config file can write to the
    returned path.
    """
    conf_path = tmp_path_factory.mktemp('config') / 'minigte.conf'
    monkeypatch.setattr(config, 'config_file_path', lambda: str(conf_path))
    return conf_path


@pytest.fixture
def samples_dir():
    """Directory holding the reference .bin/.gpx/.kml/.csv sample files."""
    return SAMPLES_DIR
