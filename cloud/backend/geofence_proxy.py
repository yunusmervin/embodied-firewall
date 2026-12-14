"""电子围栏编辑器的后端：由管理中心自己转发围栏、A* 规划、真机防护与仿真控制的接口。

浏览器只访问管理中心（同源，沿用管理中心的令牌与管理员权限），不再需要单独的电子围栏前端服务。
目标服务地址由环境变量配置（默认值对应「191 前端服务」原有的部署方式）：
    EFW_GEOFENCE_REAL_ASTAR   真机 A* 服务（经 SSH 隧道）          默认 http://127.0.0.1:18089
    EFW_GEOFENCE_REAL_GUARD   真机电子围栏防护程序（经 SSH 隧道）  默认 http://127.0.0.1:18094
    EFW_GEOFENCE_REAL_LABEL   真机显示名称                          默认 Go2 真机（192.168.92.107）
    EFW_GEOFENCE_SIM_ASTAR    仿真 A* 服务                          默认 http://127.0.0.1:8765
    EFW_GEOFENCE_SIM_CONTROL  仿真控制服务                          默认 http://127.0.0.1:8770
    EFW_GEOFENCE_SIM_STREAM   仿真推流服务（取单帧快照）            默认 http://127.0.0.1:8771
读接口需要登录，写接口与设备控制需要管理员。
"""

import json
import os
import urllib.error
import urllib.request

from fastapi import HTTPException, Request
from fastapi.responses import Response

ASTAR_GET = {"health", "map_meta", "map.png", "geofence"}
ASTAR_POST = {"geofence", "geofence/remove", "geofence/rename", "geofence/clear"}
GUARD = {("GET", "status"), ("POST", "config")}
SIM_GET = {"pose", "guard", "walk"}
SIM_POST = {"walk", "walk/stop", "guard", "teleop", "teleop/stop", "simulator/start", "debug/god_hand"}
MAX_BODY = 1_000_000


def settings(environ=os.environ):
    def value(name, default):
        return environ.get("EFW_GEOFENCE_" + name, default).rstrip("/")
    return {
        "real_astar": value("REAL_ASTAR", "http://127.0.0.1:18089"),
        "real_guard": value("REAL_GUARD", "http://127.0.0.1:18094"),
        "real_label": value("REAL_LABEL", "Go2 真机（192.168.92.107）"),
        "sim_astar": value("SIM_ASTAR", "http://127.0.0.1:8765"),
        "sim_control": value("SIM_CONTROL", "http://127.0.0.1:8770"),
        "sim_stream": value("SIM_STREAM", "http://127.0.0.1:8771"),
    }


def forward(base, sub, data=None, query="", timeout=15):
    """把请求转给 base/sub，原样返回状态码、类型和内容；连不上时返回 502 与中文原因。"""
    url = f"{base}/{sub}" + (f"?{query}" if query else "")
    request = urllib.request.Request(url, data=data, method="POST" if data is not None else "GET",
                                     headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as reply:
            return Response(reply.read(), reply.status,
                            media_type=reply.headers.get("Content-Type", "application/json"),
                            headers={"Cache-Control": "no-store"})
    except urllib.error.HTTPError as error:
        return Response(error.read(), error.code, media_type=error.headers.get("Content-Type", "application/json"))
    except OSError as error:
        body = json.dumps({"ok": False, "error": f"连不上 {base}：{error}"}, ensure_ascii=False).encode()
        return Response(body, 502, media_type="application/json")


async def raw_body(request):
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw) > MAX_BODY:
            raise HTTPException(413, "请求体过大")
    return bytes(raw) or b"{}"


def attach_geofence(app, authenticate, config=None):
    cfg = config or settings()

    def astar_base(target):
        if target not in ("real", "sim"):
            raise HTTPException(404, "没有这个目标")
        return cfg["real_astar"] if target == "real" else cfg["sim_astar"]

    @app.get("/api/geofence/config")
    def geofence_config(request: Request):
        authenticate(request)
        return {"ok": True, "default": "real", "targets": {
            "real": {"label": cfg["real_label"], "kind": "real"},
            "sim": {"label": "仿真（191）", "kind": "sim"}}}

    @app.get("/api/geofence/{target}/astar/{sub:path}")
    def astar_read(target: str, sub: str, request: Request):
        authenticate(request)
        if sub not in ASTAR_GET:
            raise HTTPException(404, "不提供这个接口")
        return forward(astar_base(target), sub, query=request.url.query)

    @app.post("/api/geofence/{target}/astar/{sub:path}")
    async def astar_write(target: str, sub: str, request: Request):
        authenticate(request, admin=True)
        # 真机不提供路线测试（避免覆盖狗上的导航任务记录）
        if sub not in ASTAR_POST | ({"plan"} if target == "sim" else set()):
            raise HTTPException(404, "不提供这个接口")
        return forward(astar_base(target), sub, data=await raw_body(request))

    @app.get("/api/geofence/real/guard/status")
    def guard_status(request: Request):
        authenticate(request)
        return forward(cfg["real_guard"], "status")

    @app.post("/api/geofence/real/guard/config")
    async def guard_config(request: Request):
        authenticate(request, admin=True)
        return forward(cfg["real_guard"], "config", data=await raw_body(request))

    @app.get("/api/geofence/sim/control/{sub:path}")
    def sim_read(sub: str, request: Request):
        authenticate(request)
        if sub not in SIM_GET:
            raise HTTPException(404, "不提供这个接口")
        return forward(cfg["sim_control"], sub, timeout=8)

    @app.post("/api/geofence/sim/control/{sub:path}")
    async def sim_write(sub: str, request: Request):
        authenticate(request, admin=True)
        if sub not in SIM_POST:
            raise HTTPException(404, "不提供这个接口")
        # 重启仿真器、提交行走需要等仿真服务启动，给足时间
        return forward(cfg["sim_control"], sub, data=await raw_body(request), timeout=60)

    @app.get("/api/geofence/sim/frame")
    def sim_frame(request: Request):
        authenticate(request)
        return forward(cfg["sim_stream"], "snapshot.jpg", timeout=5)
