__version__ = "0.0.52"
__author__ = "meshpool"

from . import winproc as _winproc

_winproc.install()   # H-28: no console window flashes for any process we start on Windows
from . import winlock as _winlock  # noqa: E402

_winlock.install()   # a rename waits a moment for antivirus, the indexer or OneDrive to let go of the file
if __import__("os").name == "nt":
    from . import winjob as _winjob
    _winjob.adopt_app()   # every program we start dies with the app (a Job Object; no administrator rights needed)
from .api import run_task  # noqa: F401  safe entry point for apps (never raises)
