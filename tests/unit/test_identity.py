import sqlite3
import tempfile
import unittest
from pathlib import Path

from gateway.identity.registry import Registry


class IdentityTests(unittest.TestCase):
    def test_registration_disable_and_rotation(self):
        with tempfile.TemporaryDirectory() as temp:
            db = Registry(Path(temp) / "identity.db")
            db.initialize()
            self.assertFalse(db.permits("robot", "go2", "a" * 64))
            db.bind("robot", "go2", "a" * 64)
            self.assertTrue(db.permits("robot", "go2", "a" * 64))
            with self.assertRaises(sqlite3.IntegrityError):
                db.bind("gateway", "other", "a" * 64)
            db.enable("robot", "go2", False)
            db.bind("robot", "go2", "b" * 64)
            self.assertFalse(db.permits("robot", "go2", "b" * 64))
            db.enable("robot", "go2", True)
            self.assertFalse(db.permits("robot", "go2", "a" * 64))
            self.assertTrue(db.permits("robot", "go2", "b" * 64))
