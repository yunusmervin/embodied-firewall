"""Versioned binary framing for encrypted multimodal streams (Python 3.8+)."""

import re
import struct
from dataclasses import dataclass


MAGIC = b"EFWM"
VERSION = 1
ALGORITHM = "AES-256-GCM"
ALGORITHM_ID = 1
UPLINK = "uplink"
DOWNLINK = "downlink"
DIRECTIONS = {UPLINK: 1, DOWNLINK: 2}
DIRECTION_NAMES = {value: name for name, value in DIRECTIONS.items()}
END_OF_FRAME = 1
NONCE_SIZE = 12
TAG_SIZE = 16
MAX_CIPHERTEXT = 4 * 1024 * 1024
HEADER = struct.Struct(">4sBBBBHHBBHQI")
HEADER_SIZE = HEADER.size
MAX_PACKET = HEADER_SIZE + 64 + 64 + NONCE_SIZE + MAX_CIPHERTEXT + TAG_SIZE
KEY_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}")
STREAM_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:/-]{0,63}")


class MultimodalError(ValueError):
    pass


@dataclass(frozen=True)
class Packet:
    key_id: str
    direction: str
    stream_id: str
    sequence: int
    nonce: bytes
    ciphertext: bytes
    tag: bytes
    version: int = VERSION
    algorithm: str = ALGORITHM
    flags: int = 0


def validate(packet):
    if not isinstance(packet, Packet):
        raise MultimodalError("packet object required")
    if packet.version != VERSION or type(packet.version) is not int:
        raise MultimodalError("unsupported version")
    if packet.algorithm != ALGORITHM:
        raise MultimodalError("unsupported algorithm")
    if packet.direction not in DIRECTIONS:
        raise MultimodalError("invalid direction")
    if not isinstance(packet.key_id, str) or KEY_ID.fullmatch(packet.key_id) is None:
        raise MultimodalError("invalid key ID")
    if not isinstance(packet.stream_id, str) or STREAM_ID.fullmatch(packet.stream_id) is None:
        raise MultimodalError("invalid stream ID")
    if type(packet.sequence) is not int or not 0 <= packet.sequence < 2**64:
        raise MultimodalError("invalid sequence")
    if type(packet.flags) is not int or not 0 <= packet.flags <= END_OF_FRAME:
        raise MultimodalError("invalid flags")
    if not isinstance(packet.nonce, bytes) or len(packet.nonce) != NONCE_SIZE:
        raise MultimodalError("invalid nonce")
    if not isinstance(packet.ciphertext, bytes) or len(packet.ciphertext) > MAX_CIPHERTEXT:
        raise MultimodalError("invalid ciphertext")
    if not isinstance(packet.tag, bytes) or len(packet.tag) != TAG_SIZE:
        raise MultimodalError("invalid authentication tag")


def associated_data(packet, ciphertext_size=None):
    validate(packet)
    if ciphertext_size is None:
        ciphertext_size = len(packet.ciphertext)
    if type(ciphertext_size) is not int or not 0 <= ciphertext_size <= MAX_CIPHERTEXT:
        raise MultimodalError("invalid ciphertext length")
    key_id = packet.key_id.encode("ascii")
    stream_id = packet.stream_id.encode("ascii")
    header = HEADER.pack(
        MAGIC, packet.version, ALGORITHM_ID, DIRECTIONS[packet.direction], packet.flags,
        len(key_id), len(stream_id), NONCE_SIZE, TAG_SIZE, 0,
        packet.sequence, ciphertext_size,
    )
    return header + key_id + stream_id


def encode(packet):
    return associated_data(packet) + packet.nonce + packet.ciphertext + packet.tag


def parse_header(header):
    if len(header) != HEADER_SIZE:
        raise MultimodalError("truncated header")
    (magic, version, algorithm, direction, flags, key_size, stream_size,
     nonce_size, tag_size, reserved, sequence, ciphertext_size) = HEADER.unpack(header)
    if magic != MAGIC or version != VERSION or algorithm != ALGORITHM_ID:
        raise MultimodalError("unsupported packet header")
    if direction not in DIRECTION_NAMES or not 0 <= flags <= END_OF_FRAME or reserved != 0:
        raise MultimodalError("invalid packet header")
    if not 1 <= key_size <= 64 or not 1 <= stream_size <= 64:
        raise MultimodalError("invalid identifier length")
    if nonce_size != NONCE_SIZE or tag_size != TAG_SIZE:
        raise MultimodalError("invalid cryptographic field length")
    if ciphertext_size > MAX_CIPHERTEXT:
        raise MultimodalError("ciphertext too large")
    return direction, flags, key_size, stream_size, nonce_size, tag_size, sequence, ciphertext_size


def decode(data):
    if not isinstance(data, bytes) or not HEADER_SIZE <= len(data) <= MAX_PACKET:
        raise MultimodalError("invalid packet size")
    (direction, flags, key_size, stream_size, nonce_size, tag_size,
     sequence, ciphertext_size) = parse_header(data[:HEADER_SIZE])
    expected = HEADER_SIZE + key_size + stream_size + nonce_size + ciphertext_size + tag_size
    if len(data) != expected:
        raise MultimodalError("truncated packet or trailing data")
    offset = HEADER_SIZE
    try:
        key_id = data[offset:offset + key_size].decode("ascii")
        offset += key_size
        stream_id = data[offset:offset + stream_size].decode("ascii")
    except UnicodeDecodeError as error:
        raise MultimodalError("non-ASCII identifier") from error
    offset += stream_size
    nonce = data[offset:offset + nonce_size]
    offset += nonce_size
    ciphertext = data[offset:offset + ciphertext_size]
    offset += ciphertext_size
    tag = data[offset:offset + tag_size]
    packet = Packet(key_id, DIRECTION_NAMES[direction], stream_id, sequence,
                    nonce, ciphertext, tag, flags=flags)
    validate(packet)
    return packet


def read_exact(stream, size):
    chunks = []
    remaining = size
    while remaining:
        chunk = stream.read(remaining)
        if not chunk:
            raise MultimodalError("unexpected end of stream")
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def read_packet(stream):
    header = read_exact(stream, HEADER_SIZE)
    _, _, key_size, stream_size, nonce_size, tag_size, _, ciphertext_size = parse_header(header)
    body_size = key_size + stream_size + nonce_size + ciphertext_size + tag_size
    return decode(header + read_exact(stream, body_size))


def write_packet(stream, packet):
    data = encode(packet)
    stream.write(data)
    return len(data)
