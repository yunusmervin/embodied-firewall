"""Authorized service-center multimodal crypto API with sanitized events."""

import asyncio
import base64
import json
import sqlite3
import threading
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import HTTPException, Request

from gateway.crypto.key_manager import KeyManagementError, ReplayError
from protocols.efw import unique_fields
from protocols.multimodal import DOWNLINK, UPLINK, MultimodalError, decode, encode


MAX_JSON = 6 * 1024 * 1024


def binary(value, limit):
    if not isinstance(value, str) or not value.isascii() or len(value) > (limit + 2) * 4 // 3 + 4:
        raise ValueError("invalid base64")
    return base64.b64decode(value, validate=True)


def encoded(value):
    return base64.b64encode(value).decode("ascii")


async def read_json(request):
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_JSON:
            raise HTTPException(413, "request too large")
        body.extend(chunk)
    value = json.loads(body.decode("utf8"), object_pairs_hook=unique_fields)
    if not isinstance(value, dict):
        raise ValueError("object required")
    return value


class MultimodalService:
    def __init__(self, keys, device):
        self.keys = keys
        self.device = device
        self.events = []
        self.lock = threading.Lock()

    def record(self, operation, direction, result, *, stream=None, key_id=None, sequence=None):
        with self.lock:
            self.events.append(dict(event_id=uuid4().hex, timestamp=datetime.now(timezone.utc).isoformat(),
                                    operation=operation, device_id=self.device, direction=direction,
                                    stream_id=stream, key_id=key_id, sequence=sequence, result=result))
            del self.events[:-200]

    def open(self, packet):
        try:
            plaintext = self.keys.decrypt(self.device, UPLINK, packet)
        except Exception:
            self.record("open", UPLINK, "rejected", stream=packet.stream_id,
                        key_id=packet.key_id, sequence=packet.sequence)
            raise
        self.record("open", UPLINK, "opened", stream=packet.stream_id,
                    key_id=packet.key_id, sequence=packet.sequence)
        return plaintext

    def seal(self, stream_id, plaintext):
        try:
            packet = self.keys.encrypt(self.device, DOWNLINK, stream_id, plaintext)
        except Exception:
            self.record("seal", DOWNLINK, "rejected", stream=stream_id)
            raise
        self.record("seal", DOWNLINK, "sealed", stream=stream_id,
                    key_id=packet.key_id, sequence=packet.sequence)
        return packet

    def key_action(self, action, direction, key_id=None):
        if action == "create":
            result = self.keys.create_key(self.device, direction)
        elif action == "rotate":
            result = self.keys.rotate(self.device, direction, key_id)
        elif action == "revoke":
            self.keys.revoke(self.device, direction, key_id)
            result = key_id
        else:
            raise KeyManagementError("unknown key action")
        self.record(action, direction, "completed", key_id=result)
        return result


def attach_multimodal(app, service, authorize):
    def failure(error):
        if isinstance(error, ReplayError):
            return HTTPException(409, "replayed packet")
        if isinstance(error, sqlite3.Error):
            return HTTPException(503, "key store unavailable")
        return HTTPException(422, "invalid or rejected multimodal request")

    @app.post("/api/multimodal/open")
    async def open_packet(request: Request):
        authorize(request, "reader")
        try:
            doc = await asyncio.wait_for(read_json(request), 4)
            if set(doc) != {"device_id", "frame"} or doc["device_id"] != service.device:
                raise ValueError("invalid open fields")
            packet = decode(binary(doc["frame"], 4 * 1024 * 1024 + 256))
            plaintext = await asyncio.to_thread(service.open, packet)
            return dict(device_id=service.device, stream_id=packet.stream_id,
                        key_id=packet.key_id, sequence=packet.sequence,
                        plaintext=encoded(plaintext))
        except Exception as error:
            if isinstance(error, HTTPException):
                raise
            raise failure(error) from None

    @app.post("/api/multimodal/seal")
    async def seal_packet(request: Request):
        authorize(request, "admin")
        try:
            doc = await asyncio.wait_for(read_json(request), 4)
            if set(doc) != {"device_id", "stream_id", "plaintext"} or doc["device_id"] != service.device:
                raise ValueError("invalid seal fields")
            plaintext = binary(doc["plaintext"], 4 * 1024 * 1024)
            packet = await asyncio.to_thread(service.seal, doc["stream_id"], plaintext)
            return dict(device_id=service.device, stream_id=packet.stream_id,
                        key_id=packet.key_id, sequence=packet.sequence,
                        frame=encoded(encode(packet)))
        except Exception as error:
            if isinstance(error, HTTPException):
                raise
            raise failure(error) from None

    @app.post("/api/multimodal/keys")
    async def keys(request: Request):
        authorize(request, "admin")
        try:
            doc = await asyncio.wait_for(read_json(request), 4)
            action = doc.get("action")
            required = {"create": {"action", "device_id", "direction"},
                        "rotate": {"action", "device_id", "direction", "key_id"},
                        "revoke": {"action", "device_id", "direction", "key_id"}}.get(action)
            if required is None or set(doc) != required or doc["device_id"] != service.device:
                raise ValueError("invalid key operation")
            result = await asyncio.to_thread(service.key_action, action, doc["direction"], doc.get("key_id"))
            return dict(action=action, device_id=service.device,
                        direction=doc["direction"], key_id=result)
        except Exception as error:
            if isinstance(error, HTTPException):
                raise
            raise failure(error) from None

    @app.get("/api/multimodal/events")
    def events(request: Request):
        authorize(request, "viewer")
        with service.lock:
            return dict(device_id=service.device, events=list(service.events))
