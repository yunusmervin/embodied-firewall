import io
from dataclasses import replace

import pytest

from protocols.multimodal import (
    ALGORITHM,
    DOWNLINK,
    END_OF_FRAME,
    HEADER_SIZE,
    MAX_CIPHERTEXT,
    MultimodalError,
    Packet,
    UPLINK,
    decode,
    encode,
    read_packet,
    write_packet,
)


def packet(**changes):
    base = Packet(
        key_id="go2-real:uplink:v1",
        direction=UPLINK,
        stream_id="camera/front",
        sequence=42,
        nonce=bytes(range(12)),
        ciphertext=bytes(range(256)),
        tag=bytes(range(16)),
        flags=END_OF_FRAME,
    )
    return replace(base, **changes)


def test_roundtrip_preserves_all_fields():
    original = packet()
    data = encode(original)
    assert data[:4] == b"EFWM"
    assert decode(data) == original
    assert HEADER_SIZE == 28


def test_stream_reads_two_self_delimited_packets():
    first = packet()
    second = packet(direction=DOWNLINK, stream_id="status", sequence=43, ciphertext=b"")
    stream = io.BytesIO()
    assert write_packet(stream, first) == len(encode(first))
    assert write_packet(stream, second) == len(encode(second))
    stream.seek(0)
    assert read_packet(stream) == first
    assert read_packet(stream) == second


@pytest.mark.parametrize("changes", [
    {"version": 2},
    {"algorithm": "AES-128-GCM"},
    {"direction": "sideways"},
    {"key_id": ""},
    {"key_id": "密钥"},
    {"stream_id": ""},
    {"sequence": -1},
    {"sequence": 2**64},
    {"flags": 2},
    {"nonce": b"x" * 11},
    {"tag": b"x" * 15},
])
def test_invalid_fields_are_rejected_before_encoding(changes):
    with pytest.raises(MultimodalError):
        encode(packet(**changes))


def test_ciphertext_limit_is_enforced():
    with pytest.raises(MultimodalError):
        encode(packet(ciphertext=b"x" * (MAX_CIPHERTEXT + 1)))


def test_reserved_version_and_algorithm_header_changes_are_rejected():
    for offset, value in ((4, 2), (5, 2), (6, 9), (14, 1)):
        data = bytearray(encode(packet()))
        data[offset] = value
        with pytest.raises(MultimodalError):
            decode(bytes(data))


def test_truncation_trailing_data_and_oversized_frame_are_rejected():
    data = encode(packet())
    for invalid in (data[:-1], data + b"x", data[:HEADER_SIZE - 1], b""):
        with pytest.raises(MultimodalError):
            decode(invalid)
    oversized = bytearray(data)
    oversized[24:28] = (MAX_CIPHERTEXT + 1).to_bytes(4, "big")
    with pytest.raises(MultimodalError):
        read_packet(io.BytesIO(oversized))


def test_short_stream_reads_and_non_ascii_identifiers_are_rejected():
    data = encode(packet())
    with pytest.raises(MultimodalError):
        read_packet(io.BytesIO(data[:-1]))
    key_size = len(packet().key_id)
    invalid = bytearray(data)
    invalid[HEADER_SIZE:HEADER_SIZE + key_size] = b"\xff" * key_size
    with pytest.raises(MultimodalError):
        decode(bytes(invalid))


def test_protocol_does_not_claim_tag_authentication():
    assert ALGORITHM == "AES-256-GCM"
    modified = bytearray(encode(packet()))
    modified[-1] ^= 1
    assert decode(bytes(modified)) != packet()
