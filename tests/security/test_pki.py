import subprocess
import tempfile
import unittest
from pathlib import Path

from gateway.crypto.pki import create_ca, issue


class PkiTests(unittest.TestCase):
    def test_roles_chains_and_private_keys(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            ca = root / "ca"
            create_ca(ca)
            self.assertEqual((ca / "ca.key").stat().st_mode & 0o777, 0o600)
            for role, purposes in (("robot", ("sslclient",)), ("cloud", ("sslserver",)),
                                   ("gateway", ("sslclient", "sslserver"))):
                role_dir = root / role
                first = issue(ca, role_dir, role, role)
                second = issue(ca, root / f"{role}-next", role, role)
                self.assertNotEqual(first, second)
                self.assertEqual((role_dir / "key.pem").stat().st_mode & 0o777, 0o600)
                for purpose in purposes:
                    with self.subTest(role=role, purpose=purpose):
                        subprocess.run(
                            ["openssl", "verify", "-CAfile", str(ca / "ca.pem"), "-purpose", purpose,
                             str(role_dir / "cert.pem")], capture_output=True, check=True,
                        )
