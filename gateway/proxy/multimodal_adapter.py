"""Local multimodal payload validation, authenticated chunking and bounded scheduling."""

import itertools
import json
import math
import queue

from protocols.efw import unique_fields
from protocols.multimodal import (
    DOWNLINK,
    END_OF_FRAME,
    MAX_CIPHERTEXT,
    MultimodalError,
    UPLINK,
)


MAX_PAYLOAD = 16 * 1024 * 1024


class BackpressureError(MultimodalError):
    pass


class PayloadCodec:
    JSON_STREAMS = {"localization", "status", "control"}

    def validate(self, stream_id, payload):
        if not isinstance(payload, bytes) or not 1 <= len(payload) <= MAX_PAYLOAD:
            raise MultimodalError("invalid payload size")
        if stream_id == "camera/front":
            if not payload.startswith(b"\xff\xd8") or not payload.endswith(b"\xff\xd9"):
                raise MultimodalError("invalid JPEG payload")
        elif stream_id == "image/front":
            if not payload.startswith(b"\x89PNG\r\n\x1a\n"):
                raise MultimodalError("invalid PNG payload")
        elif stream_id == "pointcloud/front":
            if not payload.startswith(b"# .PCD") and len(payload) % 12:
                raise MultimodalError("invalid XYZ point cloud")
        elif stream_id == "map":
            if not payload.startswith(b"P5\n"):
                raise MultimodalError("invalid PGM map")
        elif stream_id in self.JSON_STREAMS:
            return self.json_payload(stream_id, payload)
        elif stream_id != "file/map":
            raise MultimodalError("unsupported multimodal stream")
        return payload

    def json_payload(self, stream_id, payload):
        if len(payload) > 65536:
            raise MultimodalError("JSON payload too large")
        try:
            doc = json.loads(payload.decode("utf8"), object_pairs_hook=unique_fields)
            encoded = json.dumps(doc, allow_nan=False, sort_keys=True, separators=(",", ":")).encode()
        except (ValueError, TypeError, RecursionError, UnicodeError) as error:
            raise MultimodalError("invalid JSON payload") from error
        if not isinstance(doc, dict):
            raise MultimodalError("JSON object required")
        if stream_id == "localization":
            if set(doc) != {"x", "y", "yaw"}:
                raise MultimodalError("invalid localization fields")
            for value in doc.values():
                if type(value) not in (int, float) or not math.isfinite(value) or abs(value) > 1000000:
                    raise MultimodalError("invalid localization value")
        elif stream_id == "status":
            if set(doc) != {"state"} or not isinstance(doc["state"], str) or not 1 <= len(doc["state"]) <= 64:
                raise MultimodalError("invalid status")
            if not doc["state"].isprintable():
                raise MultimodalError("invalid status text")
        else:
            if set(doc) != {"action"} or doc["action"] not in ("stop", "move", "stand", "crouch"):
                raise MultimodalError("invalid control action")
        return encoded

    def chunks(self, stream_id, payload, chunk_size):
        data = self.validate(stream_id, payload)
        if type(chunk_size) is not int or not 1 <= chunk_size <= MAX_CIPHERTEXT:
            raise MultimodalError("invalid chunk size")
        for offset in range(0, len(data), chunk_size):
            yield data[offset:offset + chunk_size]


class MultimodalAdapter:
    def __init__(self, keys, proxy, device):
        if proxy.device != device:
            raise ValueError("proxy device mismatch")
        self.keys = keys
        self.proxy = proxy
        self.device = device
        self.codec = PayloadCodec()

    def seal_uplink(self, stream_id, payload, *, chunk_size=262144):
        chunks = list(self.codec.chunks(stream_id, payload, chunk_size))
        return [self.keys.encrypt(self.device, UPLINK, stream_id, chunk,
                                  flags=END_OF_FRAME if index == len(chunks) - 1 else 0)
                for index, chunk in enumerate(chunks)]

    def seal_downlink(self, stream_id, payload, *, chunk_size=262144):
        chunks = list(self.codec.chunks(stream_id, payload, chunk_size))
        return [self.proxy.encrypt_downlink(stream_id, chunk,
                                            flags=END_OF_FRAME if index == len(chunks) - 1 else 0)
                for index, chunk in enumerate(chunks)]

    def open(self, stream_id, packets, direction):
        packets = list(packets)
        if not packets:
            raise MultimodalError("empty multimodal frame")
        first = packets[0].sequence
        payload = bytearray()
        for index, packet in enumerate(packets):
            if packet.stream_id != stream_id or packet.direction != direction or packet.sequence != first + index:
                raise MultimodalError("inconsistent multimodal frame")
            expected_flags = END_OF_FRAME if index == len(packets) - 1 else 0
            if packet.flags != expected_flags:
                raise MultimodalError("invalid frame boundary")
            if direction == UPLINK:
                chunk = self.proxy.decrypt_uplink(packet)
            else:
                chunk = self.keys.decrypt(self.device, direction, packet)
            if len(payload) + len(chunk) > MAX_PAYLOAD:
                raise MultimodalError("assembled payload too large")
            payload.extend(chunk)
        return self.codec.validate(stream_id, bytes(payload))


class PriorityBacklog:
    def __init__(self, capacity):
        if type(capacity) is not int or not 1 <= capacity <= 1024:
            raise ValueError("invalid backlog capacity")
        self.queue = queue.PriorityQueue(capacity)
        self.counter = itertools.count()

    def put(self, priority, operation):
        if type(priority) is not int:
            raise ValueError("priority must be an integer")
        try:
            self.queue.put_nowait((priority, next(self.counter), operation))
        except queue.Full:
            raise BackpressureError("multimodal backlog is full") from None

    def get(self):
        try:
            return self.queue.get_nowait()[2]
        except queue.Empty:
            raise BackpressureError("multimodal backlog is empty") from None
