"""Low-memory mode: shorter idle times for the processes meshpool starts, on a computer with little RAM.

Companies run meshpool on 8 GB (sometimes 4 GB) laptops next to Outlook, Teams and Excel. What costs memory is not the
app's own Python (about 90 MB idle) but the helpers it starts: LibreOffice (230-280 MB), a browser (Chromium plus
Playwright's node driver, 410-480 MB per chat) and an outside agent with its MCP servers. They already stop when idle;
here the idle limits shrink with the machine, so they give their memory back sooner.

  level()   0 normal (more than 8.5 GB), 1 low (8.5 GB or less), 2 tight (4.5 GB or less)
  idle(name, default)   an idle limit in seconds: the setting `name` (environment, then meshpool.config) when set,
                        else default divided by 2 (low) or 4 (tight), never below 10 s
  MH_LOW_MEMORY=0|1|2   forces the level (0 turns the mode off); unset: from the computer's total RAM
"""
from __future__ import annotations

import os

GB = 1024 ** 3
_CACHE: list = []


def _total_ram() -> int:
    try:
        import psutil
        return int(psutil.virtual_memory().total)
    except Exception:  # noqa: BLE001 - no psutil: sysconf, else unknown (treated as plenty)
        try:
            return int(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES"))
        except (ValueError, OSError, AttributeError):
            return 0


def level() -> int:
    raw = (os.environ.get("MH_LOW_MEMORY") or "").strip()
    if raw in ("0", "1", "2"):
        return int(raw)
    if not _CACHE:
        total = _total_ram()
        _CACHE.append(0 if total <= 0 else 2 if total <= 4.5 * GB else 1 if total <= 8.5 * GB else 0)
    return _CACHE[0]


def _setting(name: str) -> str:
    v = os.environ.get(name)
    if v:
        return v
    try:
        from meshpool_harness import config as C
        return str(C.read().get(name) or "")
    except Exception:  # noqa: BLE001 - settings unreadable: the default
        return ""


def idle(name: str, default: float, floor: float = 10.0) -> float:
    """The idle limit in seconds. A value the user set is used as it is (0 stays 0: never)."""
    v = _setting(name)
    if v:
        try:
            return float(v)
        except ValueError:
            pass
    lv = level()
    return default if lv == 0 else max(floor, default / (2 if lv == 1 else 4))
