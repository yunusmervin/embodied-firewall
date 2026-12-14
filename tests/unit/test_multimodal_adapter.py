import json
import struct

import pytest

from gateway.crypto.key_manager import KeyManager, ReplayError
from gateway.proxy.multimodal import MultimodalProxy
from gateway.proxy.multimodal_adapter import (
    BackpressureError,
    MultimodalAdapter,
    MultimodalError,
    PriorityBacklog,
)
from protocols.multimodal import DOWNLINK, END_OF_FRAME, UPLINK


@pytest.fixture
def adapter(tmp_path):
    keys = KeyManager(tmp_path / "keys.db")
    keys.create_key("go2-real", UPLINK)
    keys.create_key("go2-real", DOWNLINK)
    proxy = MultimodalProxy(keys, "go2-real")
    instance = MultimodalAdapter(keys, proxy, "go2-real")
    yield instance
    keys.close()


@pytest.mark.parametrize("stream_id,payload", [
    ("camera/front", b"\xff\xd8jpeg-frame\xff\xd9"),
    ("image/front", b"\x89PNG\r\n\x1a\nimage"),
    ("pointcloud/front", struct.pack("<ffffff", 1.0, 2.0, 3.0, 4.0, 5.0, 6.0)),
    ("map", b"P5\n2 1\n255\n\x00\xff"),
    ("localization", b'{"x":1.25,"y":-2.5,"yaw":0.5}'),
    ("status", b'{"state":"standing"}'),
    ("control", b'{"action":"stop"}'),
    ("file/map", b"map-file-contents"),
])
def test_multimodal_chunked_roundtrip(adapter, stream_id, payload):
    packets = adapter.seal_uplink(stream_id, payload, chunk_size=3)
    assert len(packets) > 1
    assert [packet.sequence for packet in packets] == list(range(len(packets)))
    assert all(packet.flags == 0 for packet in packets[:-1])
    assert packets[-1].flags == END_OF_FRAME
    opened = adapter.open(stream_id, packets, UPLINK)
    assert adapter.codec.validate(stream_id, opened) == adapter.codec.validate(stream_id, payload)


def test_downlink_control_is_encrypted_and_chunked(adapter):
    packets = adapter.seal_downlink("control", b'{"action":"stop"}', chunk_size=4)
    assert all(packet.direction == DOWNLINK for packet in packets)
    assert adapter.open("control", packets, DOWNLINK) == b'{"action":"stop"}'


def test_duplicate_chunk_is_rejected(adapter):
    packets = adapter.seal_uplink("file/map", b"contents", chunk_size=2)
    adapter.open("file/map", packets, UPLINK)
    with pytest.raises(ReplayError):
        adapter.open("file/map", packets, UPLINK)


def test_frame_order_and_boundaries_are_enforced(adapter):
    packets = adapter.seal_uplink("file/map", b"contents", chunk_size=3)
    with pytest.raises(MultimodalError):
        adapter.open("file/map", list(reversed(packets)), UPLINK)


def test_backpressure_and_control_priority():
    backlog = PriorityBacklog(2)
    backlog.put(2, "video")
    backlog.put(0, "stop")
    with pytest.raises(BackpressureError, match="full"):
        backlog.put(2, "map")
    assert backlog.get() == "stop"
    backlog.put(2, "pointcloud")
    assert backlog.get() == "video"
    assert backlog.get() == "pointcloud"


def test_invalid_payloads_are_rejected_before_encryption(adapter):
    for stream_id, payload in [
        ("camera/front", b"not-jpeg"),
        ("image/front", b"not-png"),
        ("pointcloud/front", b"123"),
        ("map", b"P6\n"),
        ("localization", b'{"x":NaN,"y":0,"yaw":0}'),
        ("status", b'{"state":1}'),
        ("control", b'{"action":"unknown"}'),
        ("unknown/stream", b"data"),
    ]:
        with pytest.raises(MultimodalError):
            adapter.seal_uplink(stream_id, payload)


def test_json_duplicate_fields_and_invalid_chunk_size_are_rejected(adapter):
    with pytest.raises(MultimodalError):
        adapter.seal_uplink("status", b'{"state":"one","state":"two"}')
    with pytest.raises(MultimodalError):
        adapter.seal_uplink("file/map", b"data", chunk_size=0)
