#
# 17/02/2019
# Juan M. Casillas <juanm.casillas@gmail.com>
# https://github.com/juanmcasillas/gopro2gpx.git
#
# Released under GNU GENERAL PUBLIC LICENSE v3. (Use at your own risk)
#
# Modified 2026 by Christophe Veber for minigte
# (https://github.com/cveber-dot/minigte), a fork of gopro2gpx:
#   - removed PyInstaller support
#   - portable config file location for Windows, macOS and Linux
#   - ffmpeg/ffprobe looked up on PATH by default
#

import configparser
import os
import sys


def config_file_path():
    """Return the per-user config file location for the current OS.

    - Windows: %APPDATA%\\minigte\\minigte.conf
    - macOS / Linux: $XDG_CONFIG_HOME/minigte.conf (default ~/.config/minigte.conf)
    """
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Roaming")
        return os.path.join(base, "minigte", "minigte.conf")
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "minigte.conf")


class Config:
    def __init__(self, verbose=0):
        self.ffmpeg_cmd = None
        self.ffprobe_cmd = None
        self.verbose = verbose

    def load_config_file(self):
        """Read ffmpeg/ffprobe paths from the config file, if present.

        Without a config file, "ffmpeg" and "ffprobe" are looked up on PATH
        (on Windows the ".exe" suffix is added automatically).
        """
        self.ffmpeg_cmd = "ffmpeg"
        self.ffprobe_cmd = "ffprobe"

        config_path = config_file_path()
        if os.path.exists(config_path):
            conf = configparser.ConfigParser()
            conf.read(config_path, encoding="utf-8")
            self.ffmpeg_cmd = os.path.expanduser(conf["ffmpeg"]["ffmpeg"])
            self.ffprobe_cmd = os.path.expanduser(conf["ffmpeg"]["ffprobe"])

def setup_environment(args):
    config = Config(verbose=args.verbose)
    config.load_config_file()
    return config


