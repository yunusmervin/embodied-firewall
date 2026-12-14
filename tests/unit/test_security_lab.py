import base64

import pytest
from fastapi.testclient import TestClient

from cloud.backend.security_lab import Lab, sample_grid
from gateway.geo import Grid, canonical
from fastapi import FastAPI, HTTPException
from cloud.backend.management import Management, SCHEMA
from cloud.backend.security_lab import attach_lab
from gateway.identity.registry import Registry


def fixture_app(path):
    app = FastAPI()
    management = Management.__new__(Management)
    management.store = Registry(path / "management.db")
    management.store.initialize()
    with management.store.connection() as db:
        db.executescript(SCHEMA)

    def authenticate(request, admin=False):
        auth = request.headers.get("authorization")
        if auth != "Bearer fixture" and (admin or auth != "Bearer reader"):
            raise HTTPException(403)
        return auth == "Bearer fixture"

    attach_lab(app, management, authenticate)
    return app, management


@pytest.fixture
def lab(tmp_path):
    return Lab(fixture_app(tmp_path)[1])


def test_roles_crypto_and_audit(tmp_path):
    app, management = fixture_app(tmp_path)
    with TestClient(app) as client:
        url = "/api/security-lab"
        assert client.get(url).status_code == 403
        client.headers["authorization"] = "Bearer reader"
        assert client.get(url).status_code == 200
        assert client.post(url, json={"action":"run"}).status_code == 403
        client.headers["authorization"] = "Bearer fixture"
        for action in ("run", "rotate", "revoke"):
            result = client.post(url, json=dict(action=action)).json()["crypto"]
            assert result["blocked"] == (0 if action == "revoke" else 8)
            assert all(set(s) == {"name","direction","size","sequence"} for s in result["streams"])
        assert len(management.audit()) == 3


def test_grid_import_and_restore(lab):
    pgm = b"P5\n# grid\n2 2\n255\n\n\xff\x00\xff"
    body = dict(action="import", pgm=base64.b64encode(pgm), frame="map", scale=.2, x=-1,y=2,angle=90)
    lab.handle(body)
    assert lab.grid.pixels[0] == 10
    assert Lab(lab.management).grid == lab.grid
    for data in (pgm[:-1], pgm+b"0", b"P2", b"P5\n99999 99999\n255\n"):
        with pytest.raises(ValueError):
            Grid.parse(data, 1)


def test_authenticated_location(lab):
    fix = dict(seq=1, time=1, quality=1, yaw=0, point=[2,2], map=lab.grid.meta)
    sign = lambda f: lab.signer.sign(canonical(f))
    for changes in ({"time":0},{"map":{}},{"quality":.5},{"point":[0,0]},{"yaw":200}):
        bad = dict(fix, **changes)
        with pytest.raises(ValueError):
            lab.receiver.receive(bad, sign(bad), 1)
    with pytest.raises(ValueError):
        lab.receiver.receive(fix, bytes(64), 1)
    lab.receiver.receive(fix, sign(fix), 1)
    with pytest.raises(ValueError):
        lab.receiver.receive(fix, sign(fix), 1)


@pytest.mark.parametrize("angle", [0, 90, -45, 180])
def test_coordinates(angle):
    grid = Grid.parse(sample_grid(), 1, scale=.2, x=-3, y=4, angle=angle)
    point = [3.5, 24.8]
    assert grid.transform(grid.transform(point), inverse=True) == pytest.approx(point)
    if angle == 90:
        assert grid.transform([0, 63]) == pytest.approx([-3.2, 4])
    with pytest.raises(ValueError):
        Grid.parse(sample_grid(), 1, scale=0)


def draft(lab, action="draft"):
    return dict(action=action, hash=lab.grid.meta["hash"], draft=dict(
        polygon=[[30,20],[60,20],[60,45],[30,45]], exit=[10,32],
        buffer=.3, limit=120, warning="禁区"))


def test_draft(lab):
    lab.handle(draft(lab))
    for changes in (dict(exit=[45,24]), dict(exit=[65,30]), dict(limit=121),
                    dict(polygon=[[1,1],[4,4],[4,1],[1,4]]),dict(polygon=[[1,1]]*3)):
        body = draft(lab)
        body["draft"].update(changes)
        with pytest.raises(ValueError):
            lab.handle(body)


def test_signed_policy(lab):
    from gateway.geo import authenticate_policy
    signed = lab.handle(draft(lab,"sign"))["pending"]
    pub = lab.authority.public_key()
    now = signed["document"]["issued"]
    assert authenticate_policy(pub, lab.grid, signed, 0, now)["version"] == 1
    for grid, minimum, stamp in ((lab.grid,1,now),(Grid.parse(sample_grid(),2),0,now),
                                (lab.grid,0,now+86400)):
        with pytest.raises(ValueError):
            authenticate_policy(pub,grid,signed,minimum,stamp)
    signed["document"]["rules"]["limit"] = 90
    with pytest.raises(ValueError):
        authenticate_policy(pub,lab.grid,signed,0,now)


def deploy(lab):
    signed = lab.handle(draft(lab,"sign"))["pending"]
    body = dict(draft(lab,"deploy"), signature=signed["signature"])
    lab.handle(body)
    return body


def test_deploy_restore(lab):
    body = deploy(lab)
    assert lab.receipts == ["已接收","已生效"]
    with pytest.raises(ValueError):
        lab.handle(body)
    restored = Lab(lab.management)
    assert restored.active == lab.active
    assert restored.receipts == ["已恢复","已生效"]
    signed = restored.handle(draft(restored,"sign"))["pending"]
    body["signature"] = signed["signature"]
    body["draft"]["buffer"] = 1
    with pytest.raises(ValueError):
        restored.handle(body)
    assert restored.version == 1


def test_offline_decisions(lab):
    deploy(lab)
    rt = lab.runtime
    rt.offline = True
    for p, expected in (([10,32],"正常"),([29,32],"缓冲区"),([30,32],"疑似越界"),
                        ([29,32],"缓冲区"),([45,32],"疑似越界"),([45,32],"越界待确认")):
        lab.locate(p)
        assert rt.state == expected
        rt.observe(lab.fix,lab.fix["time"])
        assert rt.state == expected
    assert rt.distance < 0
    assert sum(e["text"].startswith("告警") for e in rt.events) == 3
    rt.observe(lab.fix, lab.fix["time"]+1)
    assert rt.state == "定位失效"


def test_map_and_expiry(lab):
    deploy(lab)
    lab.locate([12,22])
    lab.runtime.observe(dict(lab.fix,map={}), lab.fix["time"])
    assert lab.runtime.state == "地图异常"
    lab.runtime.observe(lab.fix,lab.active["expires"])
    assert lab.runtime.state == "策略过期"


def breach(lab):
    deploy(lab)
    lab.locate([45,32])
    lab.handle(dict(action="enter"))
    assert lab.runtime.state == "越界待确认"


def test_escape(lab):
    breach(lab)
    lab.handle(dict(action="offline"))
    lab.handle(dict(action="confirm"))
    first = lab.runtime.route[0]
    lab.handle(dict(action="replan"))
    assert first not in lab.runtime.route
    for _ in range(100):
        if not lab.runtime.route:
            break
        lab.handle(dict(action="step"))
    assert lab.runtime.state == "已撤离"
    assert lab.runtime.distance > .3


@pytest.mark.parametrize("action", ["lost","mismatch","stop"])
def test_hold(lab,action):
    breach(lab)
    lab.handle(dict(action="confirm"))
    lab.handle(dict(action=action))
    assert not lab.runtime.route
    with pytest.raises(ValueError):
        lab.handle(dict(action="step"))
    if action == "stop":
        with pytest.raises(ValueError):
            lab.handle(dict(action="lost"))
        assert lab.runtime.state == "急停"


def test_timeout_and_no_path(lab):
    breach(lab)
    rt = lab.runtime
    rt.plan(lab.fix, lab.fix["time"], {(44,32),(46,32),(45,31),(45,33)})
    assert rt.state == "无安全路径"
    lab.handle(dict(action="reset"))
    lab.locate([45,32])
    lab.locate([45,32])
    lab.runtime.deadline = 0
    lab.handle(dict(action="confirm"))
    assert lab.runtime.state == "撤离超时"


def test_audit_and_countdown(lab):
    breach(lab)
    rt = lab.runtime
    rt.deadline = 0
    assert lab.handle({})["runtime"]["state"] == "撤离超时"
    records = [row for row in lab.management.audit() if row["event"] == "geo_simulation"]
    assert records[0]["state"] == "撤离超时"
    assert sum(row["action"].startswith("告警") for row in records) == 3
    lab.handle({})
    assert records == [row for row in lab.management.audit() if row["event"] == "geo_simulation"]


def test_local_only(tmp_path):
    from deployment.security_lab import create_lab
    with TestClient(create_lab(tmp_path, "fixture")) as client:
        assert client.get("/api/dashboard").status_code == 401
        client.headers["authorization"] = "Bearer fixture"
        assert client.get("/api/dashboard").json()["gateway"]["online"] is False
        assert client.post("/api/devices",json={}).status_code == 403
        assert client.post("/api/security-lab",json=dict(action="run")).status_code == 200


def test_emergency_reset_requires_confirmation(lab):
    breach(lab)
    lab.handle(dict(action="stop"))
    with pytest.raises(ValueError):
        lab.handle(dict(action="reset"))
    assert lab.runtime.state == "急停"
    lab.handle(dict(action="reset",acknowledge=True))
    assert lab.runtime.state == "等待定位"
    assert lab.handle({})["applied"]["document"] == lab.active


def test_normal_batch_without_replay(tmp_path, monkeypatch):
    from gateway.crypto.key_manager import KeyManager
    calls = []
    decrypt = KeyManager.decrypt

    def count(self, *args):
        calls.append(args[2].stream_id)
        return decrypt(self, *args)

    monkeypatch.setattr(KeyManager, "decrypt", count)
    app, _ = fixture_app(tmp_path)
    with TestClient(app) as client:
        url = "/api/security-lab/normal"
        client.headers["authorization"] = "Bearer reader"
        assert client.get(url).json()["crypto"] is None
        assert client.post(url).status_code == 403
        client.headers["authorization"] = "Bearer fixture"
        result = client.post(url).json()["crypto"]
        assert result["total"] == len(set(calls)) == len(calls) == 8
        assert result["elapsed_ms"] > 0
        assert result["blocked"] == 0
        assert client.get(url).json()["crypto"] == result


def test_normal_warehouse_telemetry(lab):
    from cloud.backend.warehouse_view import WarehouseView
    view = WarehouseView(lab.authority, 100)
    first = view.read({"x":0,"y":0}, 100, 100.1)
    assert first["distance"] == pytest.approx(1.45)
    assert first["status"] == "安全区内"
    second = view.read({"x":.3,"y":.1}, 100.4, 100.45)
    assert second["track"] == [[0,0],[.3,.1]]
    stale = view.read({"x":.3,"y":.1}, 100.4, 101)
    assert stale["position"] is None and not stale["track"]
    assert view.read(None,None,101)["status"] == "等待定位"


def test_session_counts_come_from_frames_only():
    from unittest.mock import Mock
    from cloud.backend.session_metrics import SessionMetrics

    link = Mock()
    tls = link.writer.get_extra_info.return_value
    tls.version.return_value = "TLSv1.3"
    tls.cipher.return_value = ("TLS_AES_256_GCM_SHA384", "TLSv1.3", 256)
    metrics = SessionMetrics()
    assert metrics.snapshot(None) is None
    metrics.observe("state")
    metrics.observe("state")
    metrics.observe("command")
    metrics.observe("result")
    snapshot = metrics.snapshot(link)
    assert snapshot["frames"] == {"state":2,"command":1,"result":1}
    assert snapshot["cipher"] == "TLS_AES_256_GCM_SHA384"
    assert metrics.snapshot(link) == snapshot
    assert SessionMetrics().snapshot(link)["frames"] == {}
    link.writer.get_extra_info.return_value = None
    assert metrics.snapshot(link) is None


def test_position_history_is_independent_of_polling():
    from cloud.backend.warehouse_view import WarehouseMonitor
    events = []
    monitor = WarehouseMonitor(lambda name, **values: events.append((name,values)), 100)
    monitor.observe({"x":0,"y":0}, 100.1)
    monitor.observe({"x":.2,"y":0}, 100.5)
    view = monitor.snapshot(100.6)
    assert view["track"] == [[0,0],[.2,0]]
    assert view["map_version"] == 1 and view["frame"] == "go2_warehouse"
    assert monitor.snapshot(100.7) == view
    assert len(events) == 1 and events[0][1]["action"] == "安全区内"
    assert monitor.snapshot(101.1) is None
    monitor.clear()
    assert monitor.snapshot(100.8) is None
