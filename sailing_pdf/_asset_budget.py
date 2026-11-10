# SPDX-License-Identifier: Apache-2.0
"""Private transactional pixel/image reservations shared by export workers."""

from contextlib import closing
import json
import sqlite3
import threading
import time


class SharedAssetBudget:
    """One short transaction per reservation, outside the output directory.

    Counters are cumulative exported pixels/visited images, not process memory.
    SQLite releases a worker's lock if that worker is killed. No connection or
    lock is inherited/pickled: workers open the parent's private state file.
    """

    @staticmethod
    def create(path, *, pixels, images):
        with closing(sqlite3.connect(path)) as connection:
            connection.execute("CREATE TABLE quota (id INTEGER PRIMARY KEY CHECK(id=1), state TEXT NOT NULL)")
            state = dict(used=dict(pixels=0, images=0), limits=dict(pixels=pixels, images=images))
            connection.execute("INSERT INTO quota VALUES (1, ?)", (json.dumps(state),))
            connection.commit()

    def __init__(self, path, *, deadline=None):
        # A short busy timeout lets the shared worker deadline be checked while
        # waiting for another process, rather than sleeping SQLite's default 5s.
        self.connection = sqlite3.connect(path, timeout=.05, isolation_level=None,
                                          check_same_thread=False)
        self.deadline = deadline
        self._lock = threading.RLock()

    def _check(self):
        if self.deadline is not None and time.monotonic() >= self.deadline:
            raise TimeoutError("worker_timeout")

    def reserve(self, kind, count):
        if kind not in ("pixels", "images") or type(count) is not int:
            raise ValueError("invalid_asset_reservation")
        with self._lock:
            while True:
                self._check()
                try:
                    self.connection.execute("BEGIN IMMEDIATE")
                    break
                except sqlite3.OperationalError as error:
                    # Numeric SQLite BUSY/LOCKED codes are stable. The named
                    # constants and sqlite_errorcode attribute are not exposed
                    # on every supported older CPython build.
                    code = getattr(error, "sqlite_errorcode", None)
                    busy = code in (5, 6) or (code is None and str(error).startswith(
                        ("database is locked", "database table is locked")))
                    if not busy:
                        raise RuntimeError("asset_budget_unavailable") from error
            try:
                state = json.loads(self.connection.execute("SELECT state FROM quota WHERE id=1").fetchone()[0])
                value = state["used"][kind] + count
                if value < 0:
                    raise ValueError("invalid_asset_reservation")
                if value > state["limits"][kind]:
                    raise ValueError("total_pixel_limit_exceeded" if kind == "pixels" else "image_limit_exceeded")
                state["used"][kind] = value
                self.connection.execute("UPDATE quota SET state=? WHERE id=1", (json.dumps(state),))
                self.connection.commit()
            except BaseException:
                self.connection.rollback()
                raise

    def snapshot(self):
        with self._lock:
            return json.loads(self.connection.execute("SELECT state FROM quota WHERE id=1").fetchone()[0])

    def close(self):
        with self._lock:
            if self.connection is not None:
                self.connection.close()
                self.connection = None
