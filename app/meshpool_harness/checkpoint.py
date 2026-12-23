"""Resumable engine builds: a journal of finished steps in the job folder (docs/dev/RESUME_DESIGN.md).

Each engine job folder gets `.checkpoint/`:

- meta.json: what the build was started with (engine, request and inputs fingerprint, model, time already spent). A
  resume with another fingerprint starts fresh.
- steps.jsonl: one line per finished step, appended and fsynced. A step counts only once its line is written, so a
  step killed halfway is done again and never read half-written.
- <step>.json: the step's payload, written whole (temporary file, then os.replace).

Engines always write checkpoints (it is cheap) and read them only when MH_RESUME=1, which the job runner sets when it
restarts an engine the computer stopped. A normal build is unchanged.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from pathlib import Path
from typing import Any, Callable

DIR = ".checkpoint"


def resuming() -> bool:
    return os.environ.get("MH_RESUME") == "1"


def fingerprint(*parts: Any) -> str:
    return hashlib.sha256(json.dumps(parts, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:16]


def _safe(step: str) -> str:
    return re.sub(r"[^\w.-]+", "_", str(step))[:80] or "step"


def has_journal(out: str | Path) -> bool:
    """A job folder holds at least one finished step."""
    try:
        f = Path(out) / DIR / "steps.jsonl"
        return f.is_file() and f.stat().st_size > 0
    except OSError:
        return False


def summary(out: str | Path) -> tuple[int, str]:
    """(finished steps, the last one's name) of a job folder, for the chat's progress line."""
    steps = Checkpoint(out, read=True).steps()
    return len(steps), (steps[-1] if steps else "")


class Checkpoint:
    """The journal of one job folder. read=None: read checkpoints only when resuming (MH_RESUME=1)."""

    def __init__(self, out: str | Path, read: bool | None = None, fp: str = ""):
        self.dir = Path(out) / DIR
        self.read = resuming() if read is None else read
        self._done: dict | None = None
        if fp:
            self.bind(fp)

    # -- meta -------------------------------------------------------------------------------------------------------
    def meta(self) -> dict:
        try:
            return json.loads((self.dir / "meta.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def set_meta(self, **kw) -> None:
        m = self.meta()
        m.update(kw)
        self._write(self.dir / "meta.json", m)

    def bind(self, fp: str, **meta) -> bool:
        """Tie the journal to what this build was asked: another request or other inputs in the same folder clear it.
        True when the kept steps belong to this build and are read."""
        m = self.meta()
        if m.get("fp") and m.get("fp") != fp:
            self.clear()
            m = {}
        if not m:
            self._write(self.dir / "meta.json", {"fp": fp, "started": time.time(), **meta})
        elif meta:
            self.set_meta(**{k: v for k, v in meta.items() if k not in m})
        return self.read and bool(self.steps())

    def clear(self) -> None:
        """Everything in the journal, folders (kept workbook copies) included. Each entry on its own: one that would not
        go stopped the loop, and on macOS a folder listed before steps.jsonl left the old request's steps in place, so
        another request in the same folder was answered from the last one's work."""
        import shutil
        for f in list(self.dir.glob("*")) if self.dir.is_dir() else []:
            try:
                if f.is_dir() and not f.is_symlink():
                    shutil.rmtree(f, ignore_errors=True)
                else:
                    f.unlink()
            except OSError:
                continue
        self._done = None

    # -- steps ------------------------------------------------------------------------------------------------------
    def _journal(self) -> dict:
        if self._done is None:
            done: dict = {}
            try:
                for ln in (self.dir / "steps.jsonl").read_text(encoding="utf-8").splitlines():
                    try:
                        r = json.loads(ln)
                    except ValueError:
                        continue                 # the last line of a kill mid-write: that step is done again
                    done[r["step"]] = r
            except OSError:
                pass
            self._done = done
        return self._done

    def steps(self) -> list[str]:
        return list(self._journal())

    def has(self, step: str) -> bool:
        return self.read and step in self._journal()

    def get(self, step: str, default: Any = None) -> Any:
        """The step's payload when resuming and the step finished, else default. Files it named must still exist."""
        if not self.has(step):
            return default
        r = self._journal()[step]
        for f in r.get("files") or []:
            if not Path(f).exists():
                return default
        try:
            return json.loads((self.dir / f"{_safe(step)}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return default

    def put(self, step: str, payload: Any = None, files: tuple | list = ()) -> None:
        """Record a finished step. Never raises: a full disk costs the resume, not the build."""
        try:
            self._write(self.dir / f"{_safe(step)}.json", payload)
            rec = {"step": step, "ts": time.time(), "files": [str(f) for f in files]}
            self.dir.mkdir(parents=True, exist_ok=True)
            with open(self.dir / "steps.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps(rec) + "\n")
                f.flush()
                os.fsync(f.fileno())
            self._journal()[step] = rec
        except (OSError, TypeError, ValueError) as e:
            _note(e, "checkpoint.put")
        try:
            from meshpool_harness import heartbeat as HB
            HB.step(step)
        except Exception:  # noqa: BLE001, S110
            pass

    def forget_from(self, first: str) -> int:
        """Take this step and every one after it out of the journal, so that they are done again. How many went."""
        names = self.steps()
        if first not in names:
            return 0
        gone = names[names.index(first):]
        done = {k: r for k, r in self._journal().items() if k not in gone}
        try:
            tmp = self.dir / f".steps.{os.getpid()}.tmp"
            tmp.write_text("".join(json.dumps(r) + "\n" for r in done.values()), encoding="utf-8")
            os.replace(tmp, self.dir / "steps.jsonl")
        except OSError as e:
            _note(e, "checkpoint.forget_from")
            return 0
        self._done = done
        return len(gone)

    def step(self, step: str, fn: Callable[[], Any], files: tuple | list = ()) -> Any:
        """fn's result, from the journal when resuming and it finished, else run and recorded."""
        got = self.get(step, _MISSING)
        if got is not _MISSING:
            return got
        val = fn()
        self.put(step, val, files)
        return val

    def kept(self, prefix: str) -> list[str]:
        return [s for s in self.steps() if s.startswith(prefix)] if self.read else []

    # -- time -------------------------------------------------------------------------------------------------------
    def spent(self) -> float:
        """Seconds the earlier runs of this build already used (a resume does not get a second full budget)."""
        try:
            return float(self.meta().get("spent") or 0.0) if self.read else 0.0
        except (TypeError, ValueError):
            return 0.0

    def add_spent(self, seconds: float) -> None:
        try:
            self.set_meta(spent=round(float(self.meta().get("spent") or 0.0) + max(0.0, seconds), 1))
        except (OSError, TypeError, ValueError) as e:
            _note(e, "checkpoint.add_spent")

    @staticmethod
    def _write(path: Path, obj: Any) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
        tmp.write_text(json.dumps(obj, default=str), encoding="utf-8")
        os.replace(tmp, path)


_MISSING = object()


def _note(e: BaseException, where: str) -> None:
    try:
        from meshpool_harness.core.swallowed import swallowed
        swallowed(e, where)
    except Exception:  # noqa: BLE001, S110
        pass
