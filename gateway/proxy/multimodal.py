"""Policy-bound bidirectional multimodal crypto proxy with control priority."""

import threading

from gateway.crypto.key_manager import KeyManagementError
from protocols.multimodal import DOWNLINK, UPLINK, MultimodalError, Packet, STREAM_ID


DEFAULT_STREAMS = {
    "control": 0,
    "stop": 0,
    "policy": 0,
    "status": 1,
    "localization": 1,
    "camera/front": 2,
    "image/front": 2,
    "audio/front": 2,
    "pointcloud/front": 2,
    "map": 2,
    "file/map": 2,
}


class MultimodalProxy:
    def __init__(self, keys, device, streams=None):
        self.keys = keys
        self.device = device
        self.streams = dict(streams or DEFAULT_STREAMS)
        if not self.streams:
            raise ValueError("at least one stream must be allowed")
        for stream, priority in self.streams.items():
            if not isinstance(stream, str) or STREAM_ID.fullmatch(stream) is None:
                raise ValueError("invalid policy stream")
            if type(priority) is not int or not 0 <= priority <= 100:
                raise ValueError("invalid stream priority")
        self.events = []
        self.lock = threading.Lock()

    def record(self, operation, direction, stream, result, sequence=None):
        with self.lock:
            self.events.append(dict(operation=operation, direction=direction,
                                    stream=stream, result=result, sequence=sequence))
            del self.events[:-200]

    def allowed(self, stream):
        if stream not in self.streams:
            raise KeyManagementError("stream denied by proxy policy")
        return self.streams[stream]

    def decrypt_uplink(self, packet):
        if not isinstance(packet, Packet):
            raise MultimodalError("encrypted packet required")
        try:
            self.allowed(packet.stream_id)
            plaintext = self.keys.decrypt(self.device, UPLINK, packet)
        except Exception:
            self.record("decrypt", UPLINK, packet.stream_id, "rejected", packet.sequence)
            raise
        self.record("decrypt", UPLINK, packet.stream_id, "opened", packet.sequence)
        return plaintext

    def encrypt_downlink(self, stream_id, plaintext, *, flags=0):
        try:
            self.allowed(stream_id)
            packet = self.keys.encrypt(self.device, DOWNLINK, stream_id, plaintext, flags=flags)
        except Exception:
            self.record("encrypt", DOWNLINK, stream_id, "rejected")
            raise
        self.record("encrypt", DOWNLINK, stream_id, "sealed", packet.sequence)
        return packet

    def process(self, operations):
        def priority(item):
            operation, value = item[1]
            stream = value.stream_id if operation == "decrypt_uplink" else value[0]
            return self.allowed(stream), item[0]

        results = []
        for _, (operation, value) in sorted(enumerate(operations), key=priority):
            if operation == "decrypt_uplink":
                results.append(self.decrypt_uplink(value))
            elif operation == "encrypt_downlink":
                stream, plaintext = value
                results.append(self.encrypt_downlink(stream, plaintext))
            else:
                raise MultimodalError("unknown proxy operation")
        return results

    def forward_plaintext(self, direction, plaintext):
        self.record("forward", direction, None, "rejected")
        raise MultimodalError("plaintext forwarding is disabled")
