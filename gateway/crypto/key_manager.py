"""Persistent, device/direction-bound AES keys, nonces and replay claims."""

import hashlib
import os
import re
import sqlite3
import stat
import threading
import uuid
from contextlib import contextmanager
from pathlib import Path

from gateway.crypto.multimodal import MultimodalCipher
from protocols.multimodal import DIRECTIONS, MultimodalError, Packet, STREAM_ID


DEVICE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")


class KeyManagementError(ValueError):
    pass


class ReplayError(KeyManagementError):
    pass


def identity(value, direction=False):
    pattern = DIRECTIONS if direction else DEVICE_ID
    if direction:
        if value not in DIRECTIONS:
            raise KeyManagementError("invalid direction")
        return value
    if not isinstance(value, str) or pattern.fullmatch(value) is None:
        raise KeyManagementError("invalid device ID")
    return value


class KeyManager:
    def __init__(self, path, *, random_bytes=os.urandom):
        self.path = Path(path)
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        flags = os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(self.path, flags, 0o600)
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077:
                raise KeyManagementError("private regular key database required")
        finally:
            os.close(fd)
        self.random_bytes = random_bytes
        self.lock = threading.RLock()
        self.db = sqlite3.connect(str(self.path), check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            PRAGMA journal_mode=OFF;
            PRAGMA synchronous=FULL;
            PRAGMA secure_delete=ON;
            CREATE TABLE IF NOT EXISTS stream_keys(
                device TEXT NOT NULL, direction TEXT NOT NULL, key_id TEXT NOT NULL,
                secret BLOB NOT NULL, fingerprint TEXT NOT NULL UNIQUE,
                status TEXT NOT NULL, nonce_counter INTEGER NOT NULL,
                created INTEGER NOT NULL,
                PRIMARY KEY(device,direction,key_id)
            );
            CREATE TABLE IF NOT EXISTS stream_sequences(
                device TEXT NOT NULL, direction TEXT NOT NULL, key_id TEXT NOT NULL,
                stream TEXT NOT NULL, next_sequence INTEGER NOT NULL,
                PRIMARY KEY(device,direction,key_id,stream)
            );
            CREATE TABLE IF NOT EXISTS replay_claims(
                device TEXT NOT NULL, direction TEXT NOT NULL, key_id TEXT NOT NULL,
                stream TEXT NOT NULL, sequence INTEGER NOT NULL,
                PRIMARY KEY(device,direction,key_id,stream,sequence)
            );
        """)

    def close(self):
        with self.lock:
            self.db.close()

    @contextmanager
    def transaction(self):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
        except Exception:
            self.db.execute("ROLLBACK")
            raise
        self.db.execute("COMMIT")

    def new_secret(self):
        secret = self.random_bytes(32)
        if not isinstance(secret, bytes) or len(secret) != 32:
            raise KeyManagementError("random source must return 32 bytes")
        return secret

    def create_key(self, device, direction):
        identity(device)
        identity(direction, True)
        secret = self.new_secret()
        key_id = uuid.uuid4().hex
        fingerprint = hashlib.sha256(secret).hexdigest()
        with self.lock, self.transaction():
            active = self.db.execute(
                "SELECT 1 FROM stream_keys WHERE device=? AND direction=? AND status='active'",
                (device, direction)).fetchone()
            if active:
                raise KeyManagementError("active key already exists; rotate instead")
            self.db.execute(
                "INSERT INTO stream_keys VALUES(?,?,?,?,?,'active',0,0)",
                (device, direction, key_id, secret, fingerprint))
        return key_id

    def rotate(self, device, direction, previous_key_id):
        identity(device)
        identity(direction, True)
        secret = self.new_secret()
        key_id = uuid.uuid4().hex
        fingerprint = hashlib.sha256(secret).hexdigest()
        with self.lock, self.transaction():
            previous = self.db.execute(
                "SELECT status FROM stream_keys WHERE device=? AND direction=? AND key_id=?",
                (device, direction, previous_key_id)).fetchone()
            if previous is None:
                raise KeyManagementError("previous key not found")
            active = self.db.execute(
                "SELECT key_id FROM stream_keys WHERE device=? AND direction=? AND status='active'",
                (device, direction)).fetchone()
            if active is not None and active["key_id"] != previous_key_id:
                raise KeyManagementError("another active key must be rotated first")
            if previous["status"] == "active":
                self.db.execute(
                    "UPDATE stream_keys SET status='retired' WHERE device=? AND direction=? AND key_id=?",
                    (device, direction, previous_key_id))
            self.db.execute(
                "INSERT INTO stream_keys VALUES(?,?,?,?,?,'active',0,0)",
                (device, direction, key_id, secret, fingerprint))
        return key_id

    def revoke(self, device, direction, key_id):
        identity(device)
        identity(direction, True)
        with self.lock, self.transaction():
            result = self.db.execute(
                "UPDATE stream_keys SET status='revoked' WHERE device=? AND direction=? AND key_id=?",
                (device, direction, key_id))
            if result.rowcount != 1:
                raise KeyManagementError("key not found")

    def nonce(self, device, direction, key_id, secret, counter):
        prefix = hashlib.sha256(
            device.encode("ascii") + b"\0" + direction.encode("ascii") + b"\0"
            + key_id.encode("ascii") + b"\0" + secret).digest()[:4]
        return prefix + counter.to_bytes(8, "big")

    def encrypt(self, device, direction, stream_id, plaintext, *, flags=0):
        identity(device)
        identity(direction, True)
        if not isinstance(stream_id, str) or STREAM_ID.fullmatch(stream_id) is None:
            raise KeyManagementError("invalid stream ID")
        with self.lock, self.transaction():
            row = self.db.execute(
                "SELECT * FROM stream_keys WHERE device=? AND direction=? AND status='active'",
                (device, direction)).fetchone()
            if row is None:
                raise KeyManagementError("no active key")
            counter = row["nonce_counter"] + 1
            if counter >= 2**64:
                raise KeyManagementError("nonce space exhausted; rotate required")
            sequence_row = self.db.execute(
                "SELECT next_sequence FROM stream_sequences WHERE device=? AND direction=? AND key_id=? AND stream=?",
                (device, direction, row["key_id"], stream_id)).fetchone()
            sequence = sequence_row["next_sequence"] if sequence_row else 0
            if sequence >= 2**64:
                raise KeyManagementError("stream sequence exhausted; rotate required")
            self.db.execute(
                "UPDATE stream_keys SET nonce_counter=? WHERE device=? AND direction=? AND key_id=?",
                (counter, device, direction, row["key_id"]))
            self.db.execute(
                "INSERT INTO stream_sequences VALUES(?,?,?,?,?) "
                "ON CONFLICT(device,direction,key_id,stream) DO UPDATE SET next_sequence=excluded.next_sequence",
                (device, direction, row["key_id"], stream_id, sequence + 1))
        nonce = self.nonce(device, direction, row["key_id"], row["secret"], counter)
        return MultimodalCipher(row["secret"]).seal(
            key_id=row["key_id"], direction=direction, stream_id=stream_id,
            sequence=sequence, nonce=nonce, plaintext=plaintext, flags=flags)

    def decrypt(self, device, direction, packet):
        identity(device)
        identity(direction, True)
        if not isinstance(packet, Packet) or packet.direction != direction:
            raise KeyManagementError("packet direction mismatch")
        with self.lock, self.transaction():
            row = self.db.execute(
                "SELECT * FROM stream_keys WHERE device=? AND direction=? AND key_id=?",
                (device, direction, packet.key_id)).fetchone()
            if row is None or row["status"] not in ("active", "retired"):
                raise KeyManagementError("key revoked or unknown")
            try:
                plaintext = MultimodalCipher(row["secret"]).open(packet)
            except MultimodalError as error:
                raise KeyManagementError("packet authentication failed") from error
            try:
                self.db.execute(
                    "INSERT INTO replay_claims VALUES(?,?,?,?,?)",
                    (device, direction, packet.key_id, packet.stream_id, packet.sequence))
            except sqlite3.IntegrityError:
                raise ReplayError("replayed multimodal packet") from None
            return plaintext
