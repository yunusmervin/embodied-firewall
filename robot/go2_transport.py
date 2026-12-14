"""Jetson execution listener and RK3588 client for the private Ethernet link."""

import asyncio
import json
from contextlib import suppress

from protocols.go2_onboard import fixed_params, FORBIDDEN_ACTIONS, MAX_ENVELOPE, MOTION_ACTIONS, MOTION_CHECKS, MOTION_FAILURES, MOTION_TIMEOUT, OnboardError, receipt_data, RECEIPT_DOMAIN, sign

from robot.go2_adapter import AdapterError

WIRE_LIMIT = MAX_ENVELOPE + 512
IO_TIMEOUT = 4
READ_ONLY = frozenset(("status", "get_pose", *MOTION_CHECKS))
EXECUTION_ERRORS = frozenset(("sdk_unavailable", "controller_unavailable")) | MOTION_FAILURES


class RemoteUnavailable(OnboardError):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


async def read_message(reader, timeout=IO_TIMEOUT):
    line = await asyncio.wait_for(reader.readline(), timeout)
    if not line.endswith(b"\n") or len(line) > WIRE_LIMIT:
        raise OnboardError("invalid frame length")
    message = json.loads(line)
    if not isinstance(message, dict):
        raise OnboardError("invalid transport message")
    return message


async def write_message(writer, message):
    frame = json.dumps(message, allow_nan=False, separators=(",", ":")).encode() + b"\n"
    if len(frame) > WIRE_LIMIT:
        raise OnboardError("response too large")
    writer.write(frame)
    await asyncio.wait_for(writer.drain(), IO_TIMEOUT)


async def close(writer):
    writer.close()
    try:
        await asyncio.wait_for(writer.wait_closed(), IO_TIMEOUT)
    except (OSError, asyncio.TimeoutError):
        pass


async def listen(host, port, gateway_ip, boundary, *, posture=False, motion=False):
    """Bind one explicit IPv4 address and accept read-only requests from the gateway."""
    posture_actions = frozenset(("stand", "crouch", *(FORBIDDEN_ACTIONS if motion else ()))) if posture else frozenset()
    travel = frozenset(MOTION_ACTIONS) if motion else frozenset()
    stop_actions = {"stop"} if motion else set()
    lock = asyncio.Lock()
    stop_lock = asyncio.Lock()

    async def request_stop():
        async with stop_lock:
            return await asyncio.get_running_loop().run_in_executor(None, boundary.adapter.request_motion_stop)

    async def supervise_motion(reader, request):
        loop = asyncio.get_running_loop()
        execution = loop.run_in_executor(None, boundary.adapter.execute, request["action"], {})
        disconnect = asyncio.create_task(reader.read(1))
        try:
            done, _ = await asyncio.wait((execution, disconnect), return_when=asyncio.FIRST_COMPLETED)
            if disconnect in done and not execution.done():
                await request_stop()
                return None
            return execution.result()
        except asyncio.CancelledError:
            if not execution.done():
                await request_stop()
            raise
        finally:
            disconnect.cancel()
            await asyncio.gather(disconnect, return_exceptions=True)
            if not execution.done():
                with suppress(AdapterError):
                    await asyncio.shield(execution)

    async def dispatch(request, signature):
        return await asyncio.get_running_loop().run_in_executor(None, boundary.execute, request, signature)

    async def handle(reader, writer):
        request = None
        try:
            peer = writer.get_extra_info("peername")
            if peer is None or peer[0] != gateway_ip:
                return
            envelope = await read_message(reader)
            request = envelope["request"]
            if not isinstance(request, dict) or request.get("action") not in READ_ONLY | posture_actions | travel | stop_actions | ({"resume_motion"} if motion else set()):
                return
            try:
                action = request["action"]
                if action in stop_actions:
                    boundary.admit(request, envelope["signature"])
                    if request["params"] != {}:
                        return
                    if lock.locked():
                        result = await request_stop()
                    else:
                        async with lock, stop_lock:
                            try:
                                result = await asyncio.get_running_loop().run_in_executor(None, boundary.adapter.stop_move)
                            except AdapterError:
                                await asyncio.get_running_loop().run_in_executor(None, boundary.adapter.request_motion_stop)
                                raise
                elif action == "resume_motion":
                    if lock.locked():
                        return
                    async with lock, stop_lock:
                        result = await dispatch(request, envelope["signature"])
                elif action in travel:
                    async with lock:
                        boundary.admit(request, envelope["signature"])
                        if request["params"] != fixed_params(action):
                            return
                        result = await supervise_motion(reader, request)
                        if result is None:
                            return
                elif action in posture_actions:
                    async with lock:
                        result = await dispatch(request, envelope["signature"])
                else:
                    async with lock:
                        result = await dispatch(request, envelope["signature"])
            except AdapterError as error:
                if action in travel:
                    print(json.dumps(dict(event="motion_failure", request_id=request["request_id"],
                                          action=action, reason=error.code, **error.diagnostics)), flush=True)
                else:
                    print(json.dumps(dict(event="command_failure", request_id=request["request_id"],
                                          action=action, reason=error.code, **error.diagnostics)), flush=True)
                result = {"error": error.code}
            if action not in READ_ONLY:
                diagnostics = result if action in travel and "error" not in result else {}
                print(json.dumps(dict(event="verified_command_result", request_id=request["request_id"],
                                      subject=request["subject"], action=action, ok="error" not in result,
                                      **diagnostics)), flush=True)
            signature = boundary.key.sign(RECEIPT_DOMAIN, receipt_data(request, result))
            await write_message(writer, {"result": result, "signature": signature})
        except (ValueError, TypeError, KeyError, OSError, RuntimeError, asyncio.TimeoutError) as error:
            request_id = request.get("request_id") if isinstance(request, dict) else None
            print(json.dumps(dict(event="request_rejected", request_id=request_id,
                                  reason=str(error)[:160] or type(error).__name__)), flush=True)
            return
        finally:
            await close(writer)

    if host in ("0.0.0.0", "::", ""):
        raise ValueError("explicit Jetson address required")
    return await asyncio.start_server(handle, host, port, limit=WIRE_LIMIT)


async def query(host, port, source_ip, key, request):
    reader, writer = await asyncio.wait_for(
        asyncio.open_connection(host, port, local_addr=(source_ip, 0), limit=WIRE_LIMIT),
        IO_TIMEOUT,
    )
    try:
        await write_message(writer, {"request": request, "signature": sign(key, request)})
        timeout = MOTION_TIMEOUT + 16 if request["action"] in MOTION_ACTIONS else IO_TIMEOUT + (1 if request["action"] == "stop" else 0)
        response = await read_message(reader, timeout)
        result = response.get("result")
        signature = response.get("signature")
        if not isinstance(result, dict):
            raise OnboardError("invalid Jetson response")
        key.verify(RECEIPT_DOMAIN, "jetson", receipt_data(request, result), signature)
        if set(result) == {"error"} and result["error"] in EXECUTION_ERRORS:
            raise RemoteUnavailable(result["error"])
        return result
    finally:
        await close(writer)
