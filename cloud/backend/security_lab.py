"""Isolated local security exercise. No robot transport is imported."""
import base64
import json
import threading
import time
from contextlib import closing

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import HTTPException, Request
from starlette.concurrency import run_in_threadpool

from cloud.backend.warehouse_view import WarehouseMonitor
from cloud.backend.multimodal_service import MultimodalService, read_json
from gateway.geo_runtime import Runtime
from gateway.crypto.key_manager import KeyManager, ReplayError
from gateway.geo import Grid, check, canonical, FixReceiver, validate_draft, issue, authenticate_policy
from gateway.proxy.multimodal_adapter import PayloadCodec
from protocols.multimodal import UPLINK, DOWNLINK, encode, decode


def exercise(path, action):
    device = "lab-robot"
    samples = {"camera/front": b"\xff\xd8\xff\xd9", "image/front": b"\x89PNG\r\n\x1a\n",
               "pointcloud/front": bytes(12), "map": b"P5\n2 2\n255\n1234",
               "file/map": b"grid", "status": b'{"state":"idle"}',
               "localization": b'{"x":1,"y":2,"yaw":0}', "control": b'{"action":"stop"}'}
    with closing(KeyManager(path)) as keys:
        service = MultimodalService(keys, device)
        for direction in (UPLINK, DOWNLINK):
            active = keys.db.execute("SELECT key_id FROM stream_keys WHERE device=? AND direction=? "
                                     "AND status='active'", (device, direction)).fetchone()
            if active and action in ("rotate", "revoke"):
                service.key_action(action, direction, active[0])
            elif not active and action != "revoke":
                service.key_action("create", direction)
        if action == "revoke":
            return dict(streams=[], blocked=0, action=action, total=len(samples))
        started = time.perf_counter()
        streams = []
        blocked = 0
        for name, raw in samples.items():
            payload = PayloadCodec().validate(name, raw)
            down = name == "control"
            packet = service.seal(name, payload) if down else keys.encrypt(device, UPLINK, name, payload)
            wire = encode(packet)

            def receive():
                frame = decode(wire)
                return keys.decrypt(device, DOWNLINK, frame) if down else service.open(frame)

            check(receive() == payload)
            if action != "normal":
                try:
                    receive()
                except ReplayError:
                    blocked += 1
                else:
                    raise ValueError("重放未拒绝")
            streams.append(dict(name=name, direction=packet.direction, sequence=packet.sequence,
                                size=len(wire)))
        return dict(streams=streams, blocked=blocked, action=action, total=len(samples),
                    elapsed_ms=round((time.perf_counter()-started)*1000, 2), stamp=time.time())


def sample_grid():
    return b"P5\n96 64\n255\n" + bytes(
        0 if x in (0, 95) or y in (0, 63) or (x in range(63, 67) and 20 < y < 54)
        else 255 for y in range(64) for x in range(96))


class Lab:
    def __init__(self, management):
        self.management = management
        self.path = management.store.path.with_suffix(".lab-keys.db")
        self.lock = threading.Lock()
        self.signer = Ed25519PrivateKey.generate()
        self.crypto = None
        with management.store.connection() as db:
            db.execute("CREATE TABLE IF NOT EXISTS lab_maps(version INTEGER PRIMARY KEY, pgm BLOB, meta TEXT)")
            db.execute("CREATE TABLE IF NOT EXISTS lab_config(name TEXT PRIMARY KEY, value BLOB)")
            db.execute("INSERT OR IGNORE INTO lab_config VALUES('signer',?)",
                       (Ed25519PrivateKey.generate().private_bytes_raw(),))
            self.authority = Ed25519PrivateKey.from_private_bytes(
                db.execute("SELECT value FROM lab_config WHERE name='signer'").fetchone()[0])
            row = db.execute("SELECT pgm,meta FROM lab_maps ORDER BY version DESC LIMIT 1").fetchone()
            if row:
                meta = json.loads(row[1])
                grid = Grid.parse(row[0], **{k: meta[k] for k in ("version","frame","scale","x","y","angle")})
                check(grid.meta == meta)
            else:
                grid = Grid.parse(sample_grid(), 0)
        self.reset(grid)

    def reset(self, grid):
        self.grid = grid
        self.receiver = FixReceiver(grid, self.signer.public_key())
        self.track = []
        self.fix = None
        self.seq = 0
        self.pending = None
        self.version = 0
        self.applied = None
        self.active = None
        self.receipts = []
        with self.management.store.connection() as db:
            row = db.execute("SELECT value FROM lab_config WHERE name='policy'").fetchone()
        if row:
            signed = json.loads(row[0])
            if signed["document"]["map"] == grid.meta:
                try:
                    self.active = authenticate_policy(self.authority.public_key(), grid, signed, 0, time.time())
                    self.applied = signed
                    self.version = self.active["version"]
                    self.receipts = ["已恢复", "已生效"]
                except ValueError:
                    self.receipts = ["恢复失败或已过期"]
                    self.version = signed["document"]["version"]
        self.blocked = set()
        self.runtime = Runtime(grid,self.active) if self.active else None

    def deploy(self, body):
        check(self.pending and body["signature"] == self.pending["signature"]
              and body["draft"] == self.pending["document"]["rules"], "草稿变更，请重签")
        doc = authenticate_policy(self.authority.public_key(), self.grid, self.pending,
                                  self.version, time.time())
        with self.management.store.connection() as db:
            db.execute("INSERT OR REPLACE INTO lab_config VALUES('policy',?)", (canonical(self.pending),))
        self.applied = self.pending
        self.active = doc
        self.blocked = set()
        self.runtime = Runtime(self.grid,doc)
        self.version = doc["version"]
        self.pending = None
        self.receipts = ["已接收", "已生效"]

    def locate(self, p, yaw=0, quality=1):
        self.seq += 1
        fix = dict(point=p, yaw=yaw, quality=quality, seq=self.seq,
                   map=self.grid.meta, time=time.time())
        world = self.receiver.receive(fix, self.signer.sign(canonical(fix)), time.time())
        self.fix = dict(fix, world=world)
        if self.runtime:
            self.runtime.observe(self.fix, time.time())
        self.track.append(p)
        del self.track[:-200]

    def simulate(self, action):
        rt = self.runtime
        check(rt is not None)
        if action == "stop":
            rt.hold("急停")
            return
        if action == "reset":
            self.blocked = set()
            self.runtime = Runtime(self.grid,self.active)
            self.fix = None
            self.track.clear()
            return
        check(rt.state != "急停")
        if action == "offline":
            rt.offline = not rt.offline
            rt.event("断云 · 本地判定" if rt.offline else "恢复云连接")
            return
        if action in ("lost", "mismatch"):
            rt.hold("定位失效" if action == "lost" else "地图异常")
            return
        check(self.fix is not None)
        if action == "enter":
            check(rt.state not in ("撤离中","越界待确认"))
            self.locate(self.fix["point"],self.fix["yaw"])
            return
        check(rt.state in ("越界待确认","撤离中"))
        if rt.deadline <= time.time():
            rt.hold("撤离超时")
            return
        # A new signed simulator sample is generated on each explicit simulation step.
        self.locate(self.fix["point"],self.fix["yaw"])
        if rt.state not in ("越界待确认","撤离中"):
            return
        if action == "confirm":
            check(rt.state == "越界待确认")
            rt.plan(self.fix, time.time())
        elif action == "replan":
            check(rt.route)
            self.blocked.add(tuple(map(int,rt.route[0])))
            rt.plan(self.fix, time.time(), self.blocked)
        elif action == "step":
            point = rt.advance(self.fix,time.time())
            if point:
                self.locate(point)
                rt.finish()

    def handle(self, body):
        with self.lock:
            action = body.get("action", "state")
            rt = self.runtime
            previous = rt.serial if rt else 0
            if rt and action != "stop":
                now = time.time()
                if now >= self.active["expires"]:
                    rt.hold("策略过期")
                elif rt.deadline is not None and now >= rt.deadline:
                    rt.hold("撤离超时")
                if rt.state in ("策略过期","撤离超时") and action in ("step","confirm","replan"):
                    action = "state"
            if rt and action == "reset" and rt.state == "急停":
                check(body.get("acknowledge") is True, "需要确认解除模拟急停")
            if rt and action in ("deploy","import","position"):
                check(rt.state not in ("急停","撤离中","越界待确认"))
                check(not rt.offline or action == "position")
            if action in ("confirm","step","reset","stop","replan","lost","mismatch","enter","offline"):
                self.simulate(action)
            elif action in ("run", "rotate", "revoke"):
                self.crypto = exercise(self.path, action)
            elif action == "import":
                pgm = base64.b64decode(body["pgm"], validate=True)
                grid = Grid.parse(pgm, self.grid.meta["version"]+1, body["frame"], body["scale"],
                                  body["x"], body["y"], body["angle"])
                with self.management.store.connection() as db:
                    db.execute("INSERT INTO lab_maps VALUES(?,?,?)",
                               (grid.meta["version"], pgm, json.dumps(grid.meta)))
                self.reset(grid)
            elif action == "deploy":
                self.deploy(body)
            elif action == "sign":
                check(body["hash"] == self.grid.meta["hash"])
                self.pending = issue(self.authority, self.grid, body["draft"], self.version+1, time.time())
            elif action == "draft":
                check(body["hash"] == self.grid.meta["hash"])
                validate_draft(self.grid, body["draft"])
            elif action == "position":
                check(body["hash"] == self.grid.meta["hash"])
                self.locate(body["point"], body.get("yaw", 0), body.get("quality", 1))
            elif action != "state":
                raise ValueError("未知操作")
            if self.runtime:
                for event in self.runtime.events:
                    if self.runtime is not rt or event["id"] > previous:
                        self.management.record("geo_simulation", mode="simulation",
                                               version=self.version, action=event["text"],
                                               state=event["state"], receipt=event["id"])
            if action not in ("state","step","position"):
                self.management.record("security_lab", mode="simulation", action=action,
                                       map_version=self.grid.meta["version"])
            return dict(runtime=self.runtime.snapshot(time.time()) if self.runtime else None,
                        active=self.active, applied=self.applied, receipts=self.receipts, pending=self.pending,
                        meta=self.grid.meta, pixels=base64.b64encode(self.grid.pixels).decode(),
                        crypto=self.crypto, track=self.track[:], fix=self.fix)


def attach_lab(app, management, authenticate, *, center=None):
    lab = None
    lock = threading.Lock()

    monitor = WarehouseMonitor(management.record, time.time()) if center else None
    if center:
        center.fence_monitor = monitor
    normal_crypto = None

    def process(body, normal=False):
        nonlocal lab, normal_crypto
        with lock:
            if lab is None:
                lab = Lab(management)
            if normal:
                if body.get("action") == "normal":
                    normal_crypto = exercise(lab.path, "normal")
                    management.record("multimodal_verified", mode="simulation",
                                      action="八路样本加解密通过", count=len(normal_crypto["streams"]))
                return normal_crypto
        return lab.handle(body)

    @app.api_route("/api/security-lab/normal", methods=["GET", "POST"])
    async def normal_view(request: Request):
        run = request.method == "POST"
        authenticate(request, admin=run)
        batch = await run_in_threadpool(process, {"action":"normal"}, True) if run else normal_crypto
        return dict(fence=monitor.snapshot(time.time()) if monitor else None,
                    crypto=batch, session=center.metrics.snapshot(center.link) if center else None)

    @app.api_route("/api/security-lab", methods=["GET", "POST"])
    async def security_lab(request: Request):
        authenticate(request, admin=request.method == "POST")
        try:
            body = await read_json(request) if request.method == "POST" else {}
            return await run_in_threadpool(process, body)
        except (ValueError, TypeError, KeyError, OverflowError, RecursionError) as error:
            raise HTTPException(422, "请检查地图、坐标、策略版本与当前状态") from error
