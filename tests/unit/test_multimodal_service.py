import base64
import json

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from cloud.backend.multimodal_service import MAX_JSON, MultimodalService, attach_multimodal
from gateway.crypto.key_manager import KeyManager
from protocols.multimodal import DOWNLINK, UPLINK, decode, encode


@pytest.fixture
def client(tmp_path):
    keys = KeyManager(tmp_path / "keys.db")
    service = MultimodalService(keys, "go2-real")
    app = FastAPI()

    def authorize(request, role):
        if request.headers.get("authorization") != "Bearer " + role:
            raise HTTPException(403, "forbidden")

    attach_multimodal(app, service, authorize)
    with TestClient(app) as instance:
        instance.service = service
        yield instance
    keys.close()


def key_action(client, action, direction, key_id=None):
    body = dict(action=action, device_id="go2-real", direction=direction)
    if key_id is not None:
        body["key_id"] = key_id
    response = client.post("/api/multimodal/keys", json=body,
                           headers={"Authorization": "Bearer admin"})
    assert response.status_code == 200, response.text
    return response.json()["key_id"]


def test_authorized_open_and_downlink_seal(client):
    key_action(client, "create", UPLINK)
    key_action(client, "create", DOWNLINK)
    packet = client.service.keys.encrypt("go2-real", UPLINK, "camera/front", b"image")
    response = client.post("/api/multimodal/open", json={
        "device_id": "go2-real", "frame": base64.b64encode(encode(packet)).decode(),
    }, headers={"Authorization": "Bearer reader"})
    assert response.status_code == 200
    assert base64.b64decode(response.json()["plaintext"]) == b"image"
    assert response.json()["sequence"] == packet.sequence

    response = client.post("/api/multimodal/seal", json={
        "device_id": "go2-real", "stream_id": "control",
        "plaintext": base64.b64encode(b"stop").decode(),
    }, headers={"Authorization": "Bearer admin"})
    assert response.status_code == 200
    downlink = decode(base64.b64decode(response.json()["frame"]))
    assert downlink.direction == DOWNLINK
    assert client.service.keys.decrypt("go2-real", DOWNLINK, downlink) == b"stop"


def test_roles_replay_and_events_are_sanitized(client):
    key_action(client, "create", UPLINK)
    packet = client.service.keys.encrypt("go2-real", UPLINK, "status", b"private state")
    body = dict(device_id="go2-real", frame=base64.b64encode(encode(packet)).decode())
    assert client.post("/api/multimodal/open", json=body).status_code == 403
    assert client.post("/api/multimodal/open", json=body,
                       headers={"Authorization": "Bearer viewer"}).status_code == 403
    assert client.post("/api/multimodal/open", json=body,
                       headers={"Authorization": "Bearer reader"}).status_code == 200
    assert client.post("/api/multimodal/open", json=body,
                       headers={"Authorization": "Bearer reader"}).status_code == 409
    response = client.get("/api/multimodal/events", headers={"Authorization": "Bearer viewer"})
    assert response.status_code == 200
    events = json.dumps(response.json())
    assert "private state" not in events and "secret" not in events and "nonce" not in events
    assert response.json()["events"][-1]["result"] == "rejected"


def test_rotation_revocation_and_recovery_through_key_api(client):
    old = key_action(client, "create", UPLINK)
    packet = client.service.keys.encrypt("go2-real", UPLINK, "status", b"old")
    new = key_action(client, "rotate", UPLINK, old)
    key_action(client, "revoke", UPLINK, old)
    response = client.post("/api/multimodal/open", json={
        "device_id": "go2-real", "frame": base64.b64encode(encode(packet)).decode(),
    }, headers={"Authorization": "Bearer reader"})
    assert response.status_code == 422
    key_action(client, "revoke", UPLINK, new)
    recovered = key_action(client, "rotate", UPLINK, new)
    assert recovered not in (old, new)
    packet = client.service.keys.encrypt("go2-real", UPLINK, "status", b"new")
    response = client.post("/api/multimodal/open", json={
        "device_id": "go2-real", "frame": base64.b64encode(encode(packet)).decode(),
    }, headers={"Authorization": "Bearer reader"})
    assert response.status_code == 200
    assert base64.b64decode(response.json()["plaintext"]) == b"new"


def test_invalid_fields_base64_device_and_duplicates_are_rejected(client):
    key_action(client, "create", UPLINK)
    for body in ({"device_id": "go2-real", "frame": "%%%"},
                 {"device_id": "other", "frame": ""},
                 {"device_id": "go2-real", "frame": "", "extra": 1}):
        response = client.post("/api/multimodal/open", json=body,
                               headers={"Authorization": "Bearer reader"})
        assert response.status_code == 422
    response = client.post("/api/multimodal/open", content=b'{"device_id":"go2-real","device_id":"other"}',
                           headers={"Authorization": "Bearer reader", "Content-Type": "application/json"})
    assert response.status_code == 422


def test_request_body_limit(client):
    response = client.post("/api/multimodal/seal", content=b"x" * (MAX_JSON + 1),
                           headers={"Authorization": "Bearer admin", "Content-Type": "application/json"})
    assert response.status_code == 413
