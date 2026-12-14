import inspect
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import pytest

from gateway.crypto.key_manager import KeyManagementError, KeyManager, ReplayError
from protocols.multimodal import DOWNLINK, UPLINK


def manager(path):
    instance = KeyManager(path)
    return instance


def test_device_and_direction_keys_are_independent(tmp_path):
    store = manager(tmp_path / "keys.db")
    uplink = store.create_key("go2-real", UPLINK)
    downlink = store.create_key("go2-real", DOWNLINK)
    other = store.create_key("other-device", UPLINK)
    assert len({uplink, downlink, other}) == 3
    packets = [
        store.encrypt("go2-real", UPLINK, "camera/front", b"same"),
        store.encrypt("go2-real", DOWNLINK, "camera/front", b"same"),
        store.encrypt("other-device", UPLINK, "camera/front", b"same"),
    ]
    assert len({packet.key_id for packet in packets}) == 3
    assert len({packet.ciphertext for packet in packets}) == 3
    assert store.decrypt("go2-real", UPLINK, packets[0]) == b"same"
    assert store.decrypt("go2-real", DOWNLINK, packets[1]) == b"same"
    assert store.decrypt("other-device", UPLINK, packets[2]) == b"same"
    with pytest.raises(KeyManagementError):
        store.decrypt("go2-real", DOWNLINK, packets[0])
    with pytest.raises(KeyManagementError):
        store.decrypt("other-device", UPLINK, packets[0])
    store.close()


def test_tls_material_cannot_be_imported(tmp_path):
    parameters = inspect.signature(KeyManager.create_key).parameters
    assert "secret" not in parameters and "private_key" not in parameters
    store = manager(tmp_path / "keys.db")
    store.create_key("go2-real", UPLINK)
    store.create_key("go2-real", DOWNLINK)
    rows = store.db.execute("SELECT secret FROM stream_keys").fetchall()
    assert len(rows) == 2 and rows[0]["secret"] != rows[1]["secret"]
    assert all(len(row["secret"]) == 32 for row in rows)
    store.close()


def test_nonce_and_stream_sequence_survive_restart(tmp_path):
    path = tmp_path / "keys.db"
    store = manager(path)
    store.create_key("go2-real", UPLINK)
    first = store.encrypt("go2-real", UPLINK, "camera/front", b"one")
    other_stream = store.encrypt("go2-real", UPLINK, "status", b"two")
    store.close()
    store = manager(path)
    second = store.encrypt("go2-real", UPLINK, "camera/front", b"three")
    assert first.sequence == 0 and other_stream.sequence == 0 and second.sequence == 1
    assert int.from_bytes(first.nonce[4:], "big") == 1
    assert int.from_bytes(other_stream.nonce[4:], "big") == 2
    assert int.from_bytes(second.nonce[4:], "big") == 3
    assert len({first.nonce, other_stream.nonce, second.nonce}) == 3
    store.close()


def test_replay_is_rejected_before_and_after_restart(tmp_path):
    path = tmp_path / "keys.db"
    store = manager(path)
    store.create_key("go2-real", UPLINK)
    packet = store.encrypt("go2-real", UPLINK, "status", b"state")
    assert store.decrypt("go2-real", UPLINK, packet) == b"state"
    with pytest.raises(ReplayError):
        store.decrypt("go2-real", UPLINK, packet)
    store.close()
    store = manager(path)
    with pytest.raises(ReplayError):
        store.decrypt("go2-real", UPLINK, packet)
    store.close()


def test_authentication_failure_does_not_claim_replay_sequence(tmp_path):
    store = manager(tmp_path / "keys.db")
    store.create_key("go2-real", UPLINK)
    packet = store.encrypt("go2-real", UPLINK, "status", b"state")
    with pytest.raises(KeyManagementError, match="authentication failed"):
        store.decrypt("go2-real", UPLINK, replace(packet, tag=b"X" * 16))
    assert store.decrypt("go2-real", UPLINK, packet) == b"state"
    store.close()


def test_rotation_retires_old_key_and_revocation_requires_new_rotation(tmp_path):
    store = manager(tmp_path / "keys.db")
    old = store.create_key("go2-real", UPLINK)
    old_packet = store.encrypt("go2-real", UPLINK, "status", b"old")
    new = store.rotate("go2-real", UPLINK, old)
    assert new != old
    assert store.decrypt("go2-real", UPLINK, old_packet) == b"old"
    new_packet = store.encrypt("go2-real", UPLINK, "status", b"new")
    assert new_packet.key_id == new and new_packet.sequence == 0
    store.revoke("go2-real", UPLINK, old)
    with pytest.raises(KeyManagementError, match="revoked or unknown"):
        store.decrypt("go2-real", UPLINK, old_packet)
    store.revoke("go2-real", UPLINK, new)
    with pytest.raises(KeyManagementError, match="no active key"):
        store.encrypt("go2-real", UPLINK, "status", b"blocked")
    recovered = store.rotate("go2-real", UPLINK, new)
    packet = store.encrypt("go2-real", UPLINK, "status", b"recovered")
    assert packet.key_id == recovered
    assert store.decrypt("go2-real", UPLINK, packet) == b"recovered"
    store.close()


def test_rotation_rejects_another_active_key(tmp_path):
    store = manager(tmp_path / "keys.db")
    first = store.create_key("go2-real", UPLINK)
    second = store.rotate("go2-real", UPLINK, first)
    with pytest.raises(KeyManagementError, match="active key already exists"):
        store.create_key("go2-real", UPLINK)
    with pytest.raises(KeyManagementError, match="previous key"):
        store.rotate("go2-real", UPLINK, "missing")
    with pytest.raises(KeyManagementError, match="another active key"):
        store.rotate("go2-real", UPLINK, first)
    assert store.rotate("go2-real", UPLINK, second) != second
    store.close()


def test_concurrent_instances_never_reuse_nonce(tmp_path):
    path = tmp_path / "keys.db"
    initial = manager(path)
    initial.create_key("go2-real", UPLINK)
    initial.close()

    def encrypt(index):
        store = manager(path)
        try:
            return store.encrypt("go2-real", UPLINK, "camera/front", bytes([index]))
        finally:
            store.close()

    with ThreadPoolExecutor(max_workers=4) as pool:
        packets = list(pool.map(encrypt, range(16)))
    assert len({packet.nonce for packet in packets}) == 16
    assert sorted(packet.sequence for packet in packets) == list(range(16))


def test_key_database_has_private_permissions(tmp_path):
    path = tmp_path / "keys.db"
    store = manager(path)
    assert path.stat().st_mode & 0o077 == 0
    store.close()
