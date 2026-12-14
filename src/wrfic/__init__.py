"""wrfic: download GFS 0.25 degree data for WRF initial and boundary conditions."""

__version__ = "1.0.0rc1"


class UserError(Exception):
    """A problem with what the user asked for. Shown as a plain message, without a traceback."""
