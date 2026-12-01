"""Unit tests for config file handling (minigte.config)."""

import os
import sys
from types import SimpleNamespace

from minigte import config

# conftest.py replaces config.config_file_path for every test (so tests never read
# the developer's own config). Keep a reference to the real function, taken at
# import time, i.e. before that fixture runs.
real_config_file_path = config.config_file_path


# --- config_file_path -----------------------------------------------------------

def test_path_on_windows_uses_appdata(monkeypatch):
    monkeypatch.setattr(sys, 'platform', 'win32')
    monkeypatch.setenv('APPDATA', os.path.join('C:', 'Users', 'me', 'AppData', 'Roaming'))
    assert real_config_file_path() == os.path.join('C:', 'Users', 'me', 'AppData', 'Roaming', 'minigte', 'minigte.conf')


def test_path_on_windows_without_appdata(monkeypatch):
    monkeypatch.setattr(sys, 'platform', 'win32')
    monkeypatch.delenv('APPDATA', raising=False)
    expected = os.path.join(os.path.expanduser('~'), 'AppData', 'Roaming', 'minigte', 'minigte.conf')
    assert real_config_file_path() == expected


def test_path_on_linux_uses_xdg_config_home(monkeypatch):
    monkeypatch.setattr(sys, 'platform', 'linux')
    monkeypatch.setenv('XDG_CONFIG_HOME', os.path.join('home', 'me', 'cfg'))
    assert real_config_file_path() == os.path.join('home', 'me', 'cfg', 'minigte.conf')


def test_path_on_macos_defaults_to_dot_config(monkeypatch):
    monkeypatch.setattr(sys, 'platform', 'darwin')
    monkeypatch.delenv('XDG_CONFIG_HOME', raising=False)
    assert real_config_file_path() == os.path.join(os.path.expanduser('~'), '.config', 'minigte.conf')


# --- Config -------------------------------------------------------------------------

def test_defaults_without_config_file(isolated_config):
    assert not isolated_config.exists()
    conf = config.Config()
    conf.load_config_file()
    assert (conf.ffmpeg_cmd, conf.ffprobe_cmd) == ('ffmpeg', 'ffprobe')


def test_paths_from_config_file(isolated_config):
    isolated_config.write_text('[ffmpeg]\n'
                               'ffmpeg = /opt/ffmpeg/bin/ffmpeg\n'
                               'ffprobe = /opt/ffmpeg/bin/ffprobe\n', encoding='utf-8')
    conf = config.Config()
    conf.load_config_file()
    assert (conf.ffmpeg_cmd, conf.ffprobe_cmd) == ('/opt/ffmpeg/bin/ffmpeg', '/opt/ffmpeg/bin/ffprobe')


def test_config_file_paths_expand_home(isolated_config):
    isolated_config.write_text('[ffmpeg]\nffmpeg = ~/bin/ffmpeg\nffprobe = ~/bin/ffprobe\n', encoding='utf-8')
    conf = config.Config()
    conf.load_config_file()
    assert conf.ffmpeg_cmd == os.path.expanduser('~/bin/ffmpeg')
    assert conf.ffprobe_cmd == os.path.expanduser('~/bin/ffprobe')


def test_setup_environment_uses_verbosity():
    conf = config.setup_environment(SimpleNamespace(verbose=2))
    assert conf.verbose == 2
    assert conf.ffmpeg_cmd == 'ffmpeg'
