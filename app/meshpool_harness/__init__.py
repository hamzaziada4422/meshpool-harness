__version__ = "0.0.26"
__author__ = "meshpool"

from . import winproc as _winproc

_winproc.install()   # H-28: no console window flashes for any process we start on Windows
from .api import run_task  # noqa: F401  safe entry point for apps (never raises)
