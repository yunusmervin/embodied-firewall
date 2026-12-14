import json

import pytest

from gateway.crypto.key_manager import KeyManagementError, KeyManager, ReplayError
from gateway.proxy.multimodal import MultimodalProxy
from protocols.multimodal import DOWNLINK, MultimodalError, UPLINK, encode


@pytest.fixture
def proxy(tmp_path):
    keys = KeyManager(tmp_path / "keys.db")
    keys.create_key("go2-real", UPLINK)
    keys.create_key("go2-real", DOWNLINK)
    instance = MultimodalProxy(keys, "go2-real")
    yield instance
    keys.close()


def test_bidirectional_crypto_and_policy_roundtrip(proxy):
    uplink = proxy.keys.encrypt("go2-real", UPLINK, "camera/front", b"image")
    assert proxy.decrypt_uplink(uplink) == b"image"
    downlink = proxy.encrypt_downlink("control", b"stop")
    assert downlink.direction == DOWNLINK
    assert proxy.keys.decrypt("go2-real", DOWNLINK, downlink) == b"stop"
    assert encode(downlink).startswith(b"EFWM")


def test_unknown_stream_and_plaintext_fallback_are_rejected(proxy):
    packet = proxy.keys.encrypt("go2-real", UPLINK, "unknown/stream", b"denied")
    with pytest.raises(KeyManagementError, match="stream denied"):
        proxy.decrypt_uplink(packet)
    with pytest.raises(KeyManagementError, match="stream denied"):
        proxy.encrypt_downlink("unknown/stream", b"denied")
    with pytest.raises(MultimodalError, match="plaintext forwarding is disabled"):
        proxy.forward_plaintext(UPLINK, b"plaintext")


def test_replay_is_rejected_at_proxy(proxy):
    packet = proxy.keys.encrypt("go2-real", UPLINK, "status", b"state")
    assert proxy.decrypt_uplink(packet) == b"state"
    with pytest.raises(ReplayError):
        proxy.decrypt_uplink(packet)


def test_control_and_stop_precede_bulk_video(proxy):
    camera = proxy.keys.encrypt("go2-real", UPLINK, "camera/front", b"video")
    status = proxy.keys.encrypt("go2-real", UPLINK, "status", b"state")
    control = proxy.keys.encrypt("go2-real", UPLINK, "control", b"command")
    operations = [
        ("decrypt_uplink", camera),
        ("decrypt_uplink", status),
        ("encrypt_downlink", ("stop", b"stop")),
        ("decrypt_uplink", control),
    ]
    results = proxy.process(operations)
    assert results[0].direction == DOWNLINK
    assert results[1] == b"command"
    assert results[2:] == [b"state", b"video"]
    assert proxy.keys.decrypt("go2-real", DOWNLINK, results[0]) == b"stop"
    assert [event["stream"] for event in proxy.events] == ["stop", "control", "status", "camera/front"]


def test_events_never_contain_key_material_or_plaintext(proxy):
    packet = proxy.keys.encrypt("go2-real", UPLINK, "status", b"secret payload")
    proxy.decrypt_uplink(packet)
    proxy.encrypt_downlink("control", b"private command")
    with pytest.raises(ReplayError):
        proxy.decrypt_uplink(packet)
    events = json.dumps(proxy.events)
    assert "secret payload" not in events and "private command" not in events
    assert "secret" not in events and "nonce" not in events
    assert all(event["result"] in ("opened", "sealed", "rejected") for event in proxy.events)
