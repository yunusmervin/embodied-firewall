"""Submit one application command as the invoking Linux user on the RK3588."""
import argparse
import json
import os
import socket
import time
import uuid


def submit(action):
    request_id = uuid.uuid4().hex
    frame = dict(v=1, type="command", device_id="go2-real", request_id=request_id,
                 deadline_ms=time.time_ns() // 1_000_000 + 4000, payload={"action": action})
    with socket.socket(socket.AF_UNIX) as client:
        client.settimeout(30)
        client.connect("\0efw.go2." + str(os.getuid()))
        client.sendall(json.dumps(frame).encode() + b"\n")
        with client.makefile("rb") as stream:
            reply = json.loads(stream.readline(8193))
    if reply.get("request_id") != request_id or reply.get("type") != "result":
        raise RuntimeError("unexpected local gateway reply")
    return reply


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action")
    print(json.dumps(submit(parser.parse_args().action)))
