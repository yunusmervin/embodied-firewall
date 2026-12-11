"""Jetson-side request verification and dispatch."""

import sqlite3
import time
from contextlib import closing
from pathlib import Path

from protocols.go2_onboard import authorize


class RequestLedger:
    """Persist admissions across service restarts and serialize duplicate claims."""

    def __init__(self, path):
        self.path = Path(path)
        with closing(sqlite3.connect(str(self.path))) as connection, connection:
            connection.execute(
                "CREATE TABLE IF NOT EXISTS admissions "
                "(request_id TEXT PRIMARY KEY, expires_ms INTEGER NOT NULL)"
            )

    def claim(self, request_id, expires_ms, now_ms):
        with closing(sqlite3.connect(str(self.path))) as connection, connection:
            connection.execute("DELETE FROM admissions WHERE expires_ms <= ?", (now_ms,))
            result = connection.execute(
                "INSERT OR IGNORE INTO admissions VALUES (?, ?)",
                (request_id, max(expires_ms, now_ms + 60_000)),
            )
            return result.rowcount == 1


class ExecutionBoundary:
    def __init__(self, adapter, key, target, ledger, *, clock=time.time):
        self.adapter = adapter
        self.key = key
        self.target = target
        self.ledger = ledger
        self.clock = clock

    def admit(self, request, signature):
        authorize(self.key, request, signature, target=self.target,
                  now_ms=int(self.clock() * 1000), claim=self.ledger.claim)

    def execute(self, request, signature):
        self.admit(request, signature)
        return self.adapter.execute(request["action"], request["params"])
