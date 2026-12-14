"""Chunked AES-256-GCM sealing for the multimodal binary protocol."""

from concurrent.futures import ThreadPoolExecutor

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from protocols.multimodal import (
    ALGORITHM,
    MAX_CIPHERTEXT,
    MultimodalError,
    Packet,
    associated_data,
    validate,
)


class MultimodalCipher:
    def __init__(self, key):
        if not isinstance(key, bytes) or len(key) != 32:
            raise ValueError("AES-256 requires exactly 32 bytes")
        self.aes = AESGCM(key)

    def seal(self, *, key_id, direction, stream_id, sequence, nonce, plaintext, flags=0):
        if not isinstance(plaintext, bytes) or len(plaintext) > MAX_CIPHERTEXT:
            raise MultimodalError("invalid plaintext")
        metadata = Packet(key_id, direction, stream_id, sequence, nonce, b"", b"\0" * 16,
                          algorithm=ALGORITHM, flags=flags)
        validate(metadata)
        sealed = self.aes.encrypt(nonce, plaintext, associated_data(metadata, len(plaintext)))
        return Packet(key_id, direction, stream_id, sequence, nonce,
                      sealed[:-16], sealed[-16:], flags=flags)

    def open(self, packet):
        validate(packet)
        try:
            return self.aes.decrypt(packet.nonce, packet.ciphertext + packet.tag,
                                    associated_data(packet))
        except InvalidTag as error:
            raise MultimodalError("multimodal authentication failed") from error

    @staticmethod
    def workers(value):
        if type(value) is not int or not 1 <= value <= 32:
            raise ValueError("workers must be between 1 and 32")
        return value

    def seal_chunks(self, chunks, *, key_id, direction, stream_id, start_sequence,
                    nonce_factory, workers=4):
        concurrency = self.workers(workers)
        with ThreadPoolExecutor(max_workers=concurrency) as pool:
            pending = []
            for sequence, plaintext in enumerate(chunks, start_sequence):
                nonce = nonce_factory(sequence)
                pending.append(pool.submit(
                    self.seal, key_id=key_id, direction=direction, stream_id=stream_id,
                    sequence=sequence, nonce=nonce, plaintext=plaintext,
                ))
                if len(pending) == concurrency:
                    yield pending.pop(0).result()
            while pending:
                yield pending.pop(0).result()

    def open_chunks(self, packets, *, workers=4):
        concurrency = self.workers(workers)
        with ThreadPoolExecutor(max_workers=concurrency) as pool:
            pending = []
            for packet in packets:
                pending.append(pool.submit(self.open, packet))
                if len(pending) == concurrency:
                    yield pending.pop(0).result()
            while pending:
                yield pending.pop(0).result()
