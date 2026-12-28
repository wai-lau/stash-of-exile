"""What each trade bucket has used, kept on disk so every run knows it.

The limits are per IP, not per process. A `sox price` that starts knowing
nothing sends its first request blind, and live on 2026-12-28 a row of them did
just that: the window already stood at its last safe hit, two blind requests
went over it, and the search was locked for half an hour. Now a run
starts where the last one stopped, a lockout included, and two running at once
count each other.

Only times and counts are stored. Without a readable, writable file each run
paces itself alone.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

try:
    import fcntl
except ImportError:         # no file locks on Windows; two runs may then race
    fcntl = None


class PaceFile:
    def __init__(self, path: Path) -> None:
        self._path = path

    @contextmanager
    def bucket(self, name: str) -> Iterator[dict]:
        """One bucket's state, locked against other runs, saved on the way out."""
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            handle = self._path.open("a+", encoding="utf-8")
        except OSError:
            yield {}
            return
        with handle:
            if fcntl is not None:
                fcntl.flock(handle, fcntl.LOCK_EX)
            handle.seek(0)
            before = handle.read()
            try:
                everything = json.loads(before)
                state = everything.setdefault(name, {})
                state.keys()
            except (ValueError, AttributeError):      # empty, cut short or not ours
                everything = {}
                state = everything.setdefault(name, {})
            yield state
            after = json.dumps(everything)
            if after != before:
                try:
                    handle.seek(0)
                    handle.truncate()
                    handle.write(after)
                    handle.flush()
                except OSError:
                    pass
