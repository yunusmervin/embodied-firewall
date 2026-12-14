"""Control-plane tests, no live agents or robot."""
import json
from unittest.mock import Mock

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from cloud.backend.demo_service import Demo
from deployment.ota_demo import standalone
from gateway.ota_guard import FIXED
from harness.task_board import ROOT, load_cards, graph_text, ledger_text

DOC = dict(FIXED, policy_id="OTA-001", policy_version=1, name="preflight", enabled=True)


@pytest.fixture
def demo(tmp_path):
    obj = Demo(tmp_path, "192.168.0.49")
    obj.nodes.call = Mock(side_effect=ConnectionError())
    yield obj
    obj.close()


def test_control_auth_and_destination(demo):
    with TestClient(standalone(demo,b"admin",b"report")) as client:
        for path in ("policy","check"):
            assert client.post("/api/demo/"+path,json={}).status_code == 401
        assert client.get("/api/demo/state").status_code == 401
        client.headers["Authorization"] = "Bearer admin"
        assert client.post("/api/demo/report", json={}).status_code == 403
        assert client.post("/api/demo/check",json={"kind":"direct"}).status_code == 409
        assert client.post("/api/demo/check",json={"kind":"arbitrary"}).status_code == 422
        for change in [dict(target_port=22),dict(url="https://example.invalid"),dict(auth="none"),
                       dict(default_action="allow"),dict(audit=False),dict(policy_version=True)]:
            assert client.post("/api/demo/policy",json={"operation":"save","policy":dict(DOC,**change)}).status_code == 422
        demo.nodes.call.assert_not_called()


def test_failed_readback(demo):
    with pytest.raises(HTTPException):
        demo.change("deploy",DOC)
    assert demo.change("save",DOC)["status"] == "draft"
    with pytest.raises(HTTPException):
        demo.change("publish",dict(DOC,enabled=False))
    demo.change("publish",DOC)
    demo.nodes.call.side_effect = [(200,dict(status="active",policy=DOC)),TimeoutError(),TimeoutError()]
    with pytest.raises(HTTPException):
        demo.change("deploy",DOC)
    state=demo.state()
    assert not state["guard_online"] and state["policy"] is None
    assert state["policies"][0]["status"]=="failed"


def test_trust_gate(demo):
    demo.nodes.jetson="192.0.2.1"
    demo.change("save",DOC)
    demo.change("publish",DOC)
    with pytest.raises(HTTPException):
        demo.change("deploy",DOC)
    for kind in ["anonymous","unauthorized","authorized"]:
        with pytest.raises(HTTPException):
            demo.check(kind)
    demo.nodes.call.assert_not_called()


def test_source_identity_and_feedback(demo):
    demo.receive("jetson",dict(source="guard",event_type="decision",result="online",
                                details=dict(ota_listening=True,not_allowed="ignore")))
    demo.behavior(dict(device_id="go2-real",action="status",ok=True,request_id="read"))
    snapshot=demo.hub.snapshot(demo.run)
    assert snapshot["latest"]["jetson"]["details"]=={"ota_listening":True}
    assert snapshot["metrics"]["behavior_success"]==1
    assert snapshot["metrics"]["block_rate"] is None


def test_second_batch_manual_gate(tmp_path):
    cards=load_cards()
    assert len([c for c in cards.values() if c["phase"] in ("ENC","GEO")])==19
    assert (ROOT/"TASKS.md").read_text()==ledger_text(cards)
    assert (ROOT/"docs/architecture/task-dependencies.mmd").read_text()==graph_text(cards)
    (tmp_path/"proof").write_text("fixture")
    for name in ["DEMO-WP08","ENC-001","GEO-001"]:
        card=dict(cards[name])
        p=tmp_path/card.pop("path")
        p.parent.mkdir(parents=True,exist_ok=True)
        if name=="DEMO-WP08":
            card.update(dependencies=[],status="DONE",evidence=["proof"],batch_two_approval=None)
        else:
            card.update(status="TODO", evidence=[])
        p.write_text("```json\n"+json.dumps(card)+"\n```\n")
    assert load_cards(tmp_path)["ENC-001"]["status"]=="TODO"
    assert load_cards(tmp_path)["GEO-001"]["status"]=="TODO"
    for name in ["DEMO-WP08","ENC-001","GEO-001"]:
        card=dict(cards[name])
        p=tmp_path/card.pop("path")
        if name=="DEMO-WP08":
            card.update(dependencies=[],status="WAITING_USER",evidence=["proof"],
                        batch_two_approval="proof",hardware_acceptance_deferred=True)
        else:
            card.update(status="TODO", evidence=[])
        p.write_text("```json\n"+json.dumps(card)+"\n```\n")
    assert load_cards(tmp_path)["ENC-001"]["status"]=="READY"
    assert load_cards(tmp_path)["GEO-001"]["status"]=="READY"


def test_integrated_dashboard_bridge(tmp_path, monkeypatch):
    demo = Demo(tmp_path,"192.168.0.49")
    from cloud.backend.hil import Center, create_app
    from cloud.backend.management import Management
    from gateway.crypto.pki import create_ca, issue

    monkeypatch.setenv("EFW_DEMO_PROXY","1")
    monkeypatch.delenv("EFW_REPORTER_FILE",raising=False)
    monkeypatch.setattr("cloud.backend.demo_service.configured_demo",lambda:demo)
    monkeypatch.setattr(demo.nodes,"start",lambda:None)
    ca=tmp_path/"ca"
    create_ca(ca)
    issue(ca,tmp_path/"robot","robot","go2-real")
    store=Management(tmp_path/"management.db",ca/"ca.pem")
    store.bootstrap("go2-real",tmp_path/"robot/cert.pem")
    center=Center("127.0.0.1",robot_id="go2-real")
    app=create_app(center,"127.0.0.1",0,b"op",management=store,admin_token=b"admin")
    with TestClient(app) as client:
        client.headers["Authorization"]="Bearer op"
        assert client.get("/api/dashboard").json()["mode"]=="onboard"
        assert client.post("/api/demo/check",json={"kind":"new_run"}).status_code==403
        center.record("command_result",device_id="go2-real",request_id="local",action="status",ok=True)
        data=client.get("/api/demo/events").json()
        assert data["metrics"]["behavior_success"]==1
        assert client.get("/api/dashboard").json()["events"][0]["request_id"]=="local"
