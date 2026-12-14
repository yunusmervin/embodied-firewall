"""Run the management UI with only the local exercise API writable."""
import hmac
import secrets
import sys
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse

from cloud.backend.hil import Center
from cloud.backend.management import Management, attach
from gateway.crypto.pki import create_ca


def create_lab(directory, token):
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    ca = directory / "pki"
    if not (ca / "ca.pem").exists():
        create_ca(ca)
    management = Management(directory / "management.db", ca / "ca.pem")
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    def authenticate(request, *, admin=False):
        value = request.headers.get("authorization", "").encode()
        if not hmac.compare_digest(value, b"Bearer " + token.encode()):
            raise HTTPException(401, "请使用本次启动的演练令牌")
        return True

    @app.middleware("http")
    async def isolate(request, call_next):
        if request.method != "GET" and request.url.path not in ("/api/security-lab", "/api/security-lab/normal"):
            return JSONResponse({"detail":"离线演练仅开放数据安全与围栏操作"}, status_code=403)
        return await call_next(request)

    attach(app, Center("127.0.0.1"), management, authenticate, security_lab=True)
    return app


if __name__ == "__main__":
    if not sys.stdout.isatty():
        sys.exit("请在交互式终端启动，避免演练令牌进入日志")
    token = secrets.token_urlsafe(32)
    app = create_lab(Path(".run/security-lab"), token)
    print("http://127.0.0.1:8765/  本次演练登录令牌", token)
    uvicorn.run(app, host="127.0.0.1", port=8765, access_log=False)
