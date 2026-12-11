"""Validate fixed OTA demonstration fixtures in memory."""

import hashlib
import hmac
import json
from enum import StrEnum

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey


class OtaScenario(StrEnum):
    VALID = "valid"
    TAMPERED = "tampered"
    UNTRUSTED = "untrusted"
    ROLLBACK = "rollback"


def verify_update(trusted_key, manifest, signature, payload, current_version):
    try:
        trusted_key.verify(signature, manifest)
    except InvalidSignature:
        return "untrusted_signature"
    metadata = json.loads(manifest)
    if not hmac.compare_digest(metadata["sha256"], hashlib.sha256(payload).hexdigest()):
        return "digest_mismatch"
    if metadata["version"] <= current_version:
        return "version_not_newer"
    return "verified"


def run_scenario(scenario: OtaScenario):
    current = 2
    candidate = 1 if scenario == OtaScenario.ROLLBACK else 3
    payload = b"Go2 OTA validation demonstration data"
    manifest = json.dumps({
        "version": candidate, "sha256": hashlib.sha256(payload).hexdigest()
    }, sort_keys=True).encode()
    trusted = Ed25519PrivateKey.generate()
    signer = Ed25519PrivateKey.generate() if scenario == OtaScenario.UNTRUSTED else trusted
    signature = signer.sign(manifest)
    if scenario == OtaScenario.TAMPERED:
        payload += b" (changed fixture)"
    verdict = verify_update(trusted.public_key(), manifest, signature, payload, current)
    return {
        "scenario": scenario.value, "verdict": verdict, "ok": verdict == "verified",
        "current_version": current, "candidate_version": candidate,
        "installed_version": current,
    }
