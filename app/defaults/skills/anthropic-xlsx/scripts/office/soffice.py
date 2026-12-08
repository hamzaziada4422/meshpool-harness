"""Forwards to the `soffice` on PATH, which on Meshpool is its shared LibreOffice (changed from Anthropic's original, which
started its own). Same two functions the skill scripts import."""
import os
import shutil
import subprocess
import sys
from typing import Iterable


def get_soffice_env() -> dict:
    return dict(os.environ)


def run_soffice(args: Iterable[str], **kwargs) -> subprocess.CompletedProcess:
    exe = shutil.which("soffice") or shutil.which("libreoffice")
    if not exe:
        return subprocess.CompletedProcess(["soffice", *args], 127, "", "soffice not found on PATH; LibreOffice is required")
    kwargs.setdefault("env", get_soffice_env())
    return subprocess.run([exe, *args], **kwargs)


if __name__ == "__main__":
    sys.exit(run_soffice(sys.argv[1:]).returncode)
