"""Exceptions raised by minigte."""


class MinigteError(Exception):
    """Base class of all minigte errors."""


class MP4Error(MinigteError):
    """The file is not a valid (or not a supported) MP4 file."""


class InvalidTelemetryError(MinigteError):
    """The GoPro telemetry is damaged."""


class NoTelemetryError(MinigteError):
    """The MP4 file has no GoPro telemetry (gpmd) track."""


class NoGPSDataError(MinigteError):
    """The telemetry holds no usable GPS points."""
