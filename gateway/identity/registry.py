"""Local device registration and certificate fingerprint bindings."""

import hashlib
import os
import re
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

from protocols.efw import ROLES, valid_fingerprint, valid_id

SCHEMA = """
CREATE TABLE IF NOT EXISTS identities (
    role TEXT NOT NULL, id TEXT NOT NULL, fingerprint TEXT UNIQUE NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 1 CHECK(enabled IN (0, 1)),
    PRIMARY KEY(role, id)
);
CREATE TABLE IF NOT EXISTS policy_version (
    slot INTEGER PRIMARY KEY CHECK(slot = 1), version INTEGER NOT NULL, digest TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS replay (
    role TEXT NOT NULL, id TEXT NOT NULL, request_id TEXT NOT NULL, expires_ms INTEGER NOT NULL,
    PRIMARY KEY(role, id, request_id)
);
"""


def subject_dns(role, device_id):
    if role not in ROLES or not valid_id(device_id):
        raise ValueError("invalid certificate identity")
    return f"{hashlib.sha256(device_id.encode('ascii')).hexdigest()[:48]}.{role}.efw.invalid"


class Registry:
    def __init__(self, path):
        self.path = Path(path)

    @contextmanager
    def connection(self):
        with closing(sqlite3.connect(self.path, timeout=1.0)) as db, db:
            yield db

    def initialize(self):
        flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
        try:
            fd = os.open(self.path, flags, 0o600)
        except FileExistsError:
            if not self.path.is_file() or self.path.stat().st_mode & 0o077:
                raise ValueError("identity database must be private")
        else:
            os.close(fd)
        with self.connection() as db:
            db.executescript(SCHEMA)

    def bind(self, role, device_id, fingerprint):
        subject_dns(role, device_id)
        if not re.fullmatch(r"[0-9a-f]{64}", fingerprint):
            raise ValueError("invalid SHA-256 fingerprint")
        with self.connection() as db:
            db.execute(
                "INSERT INTO identities(role,id,fingerprint) VALUES (?,?,?) "
                "ON CONFLICT(role,id) DO UPDATE SET fingerprint=excluded.fingerprint",
                (role, device_id, fingerprint),
            )

    def enable(self, role, device_id, enabled):
        with self.connection() as db:
            cursor = db.execute("UPDATE identities SET enabled=? WHERE role=? AND id=?",
                                (int(enabled), role, device_id))
            if cursor.rowcount != 1:
                raise ValueError("device is not registered")

    def identity(self, role, device_id):
        with self.connection() as db:
            row = db.execute("SELECT fingerprint, enabled FROM identities WHERE role=? AND id=?",
                             (role, device_id)).fetchone()
        return {"fingerprint": row[0], "enabled": bool(row[1])} if row else None

    def configure(self, role, device_id, fingerprint, enabled):
        subject_dns(role, device_id)
        if not valid_fingerprint(fingerprint) or type(enabled) is not bool:
            raise ValueError("invalid device configuration")
        with self.connection() as db:
            cursor = db.execute("UPDATE identities SET fingerprint=?, enabled=? WHERE role=? AND id=?",
                                (fingerprint, int(enabled), role, device_id))
            if cursor.rowcount != 1:
                raise ValueError("device is not registered")

    def permits(self, role, device_id, fingerprint):
        with self.connection() as db:
            return db.execute(
                "SELECT 1 FROM identities WHERE role=? AND id=? AND fingerprint=? AND enabled=1",
                (role, device_id, fingerprint),
            ).fetchone() is not None

    def claim(self, role, device_id, request_id, deadline_ms, now_ms):
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM replay WHERE expires_ms < ?", (now_ms,))
            if db.execute("SELECT count(*) FROM replay").fetchone()[0] >= 4096:
                return False
            return db.execute(
                "INSERT OR IGNORE INTO replay VALUES (?,?,?,?)",
                (role, device_id, request_id, deadline_ms),
            ).rowcount == 1

    def accept_policy(self, version, digest):
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            active = db.execute("SELECT version, digest FROM policy_version WHERE slot=1").fetchone()
            if active is not None:
                if version < active[0]:
                    return False
                if version == active[0]:
                    return digest == active[1]
            db.execute("INSERT OR REPLACE INTO policy_version VALUES (1, ?, ?)", (version, digest))
            return True
