"""Reading many slide files beside a deck that is being drawn: in a process of its own.

python-pptx has one XML parser for the whole process, and two threads that use it at once mix up the names in each other's
files or end the process (lxml, GH-594, on every system; seen first on Windows). So what reads slides in the background is
no thread of the app. The memory such a read takes, 300 MB to 1.5 GB for the built-in library, ends with it too."""
import os
import subprocess
import sys
from pathlib import Path


def run(code: str, timeout: float = 900) -> None:
    """Run Python code that can import engines, and wait for it. Raises when it could not start, failed or took too long."""
    # the child ends with the app: a test that stopped its app left the child building (1.5 GB each) until the
    # full test run ran out of memory. POSIX only; on Windows the child finishes its work and exits.
    code = ("import os, sys, threading, time\n"
            "sys.path[:0] = %r\n"
            "def _watch(parent=int(sys.argv[1])):\n"
            "    while os.getppid() == parent:\n"
            "        time.sleep(1)\n"
            "    os._exit(0)\n"
            "if os.name != 'nt':\n"
            "    threading.Thread(target=_watch, daemon=True).start()\n"
            # libraries are downloaded by the app: a second download here would end half way, with this process
            "from engines.forge import kb, library_online\n"
            "kb._WARNED['shared'] = library_online._STARTED['run'] = True\n") % [x for x in sys.path if x] + code
    p = subprocess.Popen([sys.executable or "python3", "-c", code, str(os.getpid())], cwd=str(Path.home()),
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    try:
        _, err = p.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        p.kill()
        p.communicate()
        raise
    if p.returncode:
        raise RuntimeError((err or b"").decode("utf-8", "replace")[-300:] or f"exit {p.returncode}")
