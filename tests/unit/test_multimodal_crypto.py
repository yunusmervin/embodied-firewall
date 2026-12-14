import json
import time
from dataclasses import replace

import pytest

from gateway.crypto.multimodal import MultimodalCipher
from protocols.multimodal import DOWNLINK, MultimodalError, UPLINK


KEY = bytes(range(32))
NONCE = bytes(range(12))


def seal(cipher=None, **changes):
    cipher = cipher or MultimodalCipher(KEY)
    values = dict(key_id="go2-real:uplink:v1", direction=UPLINK,
                  stream_id="camera/front", sequence=7, nonce=NONCE,
                  plaintext=b"multimodal plaintext")
    values.update(changes)
    return cipher.seal(**values)


def test_roundtrip_uses_aes_256_gcm_and_binary_protocol():
    cipher = MultimodalCipher(KEY)
    packet = seal(cipher)
    assert len(packet.ciphertext) == len(b"multimodal plaintext")
    assert packet.ciphertext != b"multimodal plaintext"
    assert len(packet.tag) == 16
    assert cipher.open(packet) == b"multimodal plaintext"


@pytest.mark.parametrize("size", [0, 15, 31, 33])
def test_invalid_key_length_is_rejected(size):
    with pytest.raises(ValueError):
        MultimodalCipher(b"k" * size)


@pytest.mark.parametrize("changes", [
    {"key_id": "go2-real:uplink:v2"},
    {"direction": DOWNLINK},
    {"stream_id": "camera/rear"},
    {"sequence": 8},
    {"nonce": bytes(reversed(range(12)))},
    {"ciphertext": b"tampered ciphertext"},
    {"tag": b"X" * 16},
    {"flags": 1},
])
def test_metadata_ciphertext_and_tag_tampering_is_rejected(changes):
    packet = seal()
    with pytest.raises(MultimodalError, match="authentication failed"):
        MultimodalCipher(KEY).open(replace(packet, **changes))


def test_wrong_key_never_returns_plaintext():
    with pytest.raises(MultimodalError, match="authentication failed"):
        MultimodalCipher(bytes(reversed(range(32)))).open(seal())


def test_chunked_parallel_roundtrip_preserves_order_and_reports_latency():
    cipher = MultimodalCipher(KEY)
    chunks = [bytes([index]) * (16 * 1024) for index in range(32)]
    nonces = []

    def nonce(sequence):
        nonces.append(sequence)
        return sequence.to_bytes(12, "big")

    started = time.perf_counter()
    packets = list(cipher.seal_chunks(
        iter(chunks), key_id="go2-real:uplink:v1", direction=UPLINK,
        stream_id="pointcloud/front", start_sequence=100,
        nonce_factory=nonce, workers=4,
    ))
    seal_ms = (time.perf_counter() - started) * 1000
    started = time.perf_counter()
    opened = list(cipher.open_chunks(iter(packets), workers=4))
    open_ms = (time.perf_counter() - started) * 1000
    assert opened == chunks
    assert [packet.sequence for packet in packets] == list(range(100, 132))
    assert nonces == list(range(100, 132))
    assert seal_ms >= 0 and open_ms >= 0
    print(json.dumps({"timing": {"chunks": len(chunks), "bytes_per_chunk": len(chunks[0]),
                                 "workers": 4, "seal_ms": round(seal_ms, 3),
                                 "open_ms": round(open_ms, 3)}}))


def test_chunk_sealing_has_bounded_read_ahead():
    cipher = MultimodalCipher(KEY)
    consumed = []

    def chunks():
        for index in range(10):
            consumed.append(index)
            yield bytes([index])

    packets = cipher.seal_chunks(
        chunks(), key_id="go2-real:uplink:v1", direction=UPLINK,
        stream_id="status", start_sequence=0,
        nonce_factory=lambda sequence: sequence.to_bytes(12, "big"), workers=3,
    )
    assert next(packets).sequence == 0
    assert consumed == [0, 1, 2]
    packets.close()


def test_one_bad_chunk_fails_the_authenticated_stream():
    cipher = MultimodalCipher(KEY)
    packets = list(cipher.seal_chunks(
        [b"one", b"two"], key_id="go2-real:uplink:v1", direction=UPLINK,
        stream_id="file/map", start_sequence=0,
        nonce_factory=lambda sequence: sequence.to_bytes(12, "big"), workers=2,
    ))
    packets[1] = replace(packets[1], tag=b"X" * 16)
    with pytest.raises(MultimodalError):
        list(cipher.open_chunks(iter(packets), workers=2))
