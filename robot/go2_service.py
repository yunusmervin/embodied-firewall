"""Run the read-only GO2TOOLS service on Jetson's private Ethernet address."""

import argparse
import asyncio
import ipaddress
import time
from pathlib import Path

from protocols.go2_onboard import NodeKeys
from robot.go2_adapter import Go2Adapter
from robot.go2_execution import ExecutionBoundary, RequestLedger
from robot.go2_transport import listen


class SessionClock:
    def __init__(self, path, initial_offset_ms):
        self.path = path
        self.initial_offset_ms = initial_offset_ms

    def __call__(self):
        offset = self.initial_offset_ms
        if self.path is not None:
            try:
                candidate = int(self.path.read_text().strip())
                if abs(candidate) <= 300000:
                    offset = candidate
            except (OSError, ValueError):
                pass
        return time.time() - offset / 1000


async def serve(args, key):
    adapter = Go2Adapter(args.tools, args.interface)
    boundary = ExecutionBoundary(adapter, key, "go2-real", RequestLedger(args.ledger),
                                 clock=SessionClock(args.gateway_clock_offset_file, args.gateway_clock_offset_ms))
    server = await listen(str(args.bind), args.port, str(args.gateway), boundary, posture=args.posture, motion=args.motion)
    print(f"Go2 execution listening on {args.bind}:{args.port}", flush=True)
    async with server:
        await server.serve_forever()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bind", type=ipaddress.IPv4Address, required=True)
    parser.add_argument("--gateway", type=ipaddress.IPv4Address, required=True)
    parser.add_argument("--port", type=int, default=48440)
    parser.add_argument("--tools", type=Path, required=True)
    parser.add_argument("--interface", required=True)
    parser.add_argument("--key", type=Path, required=True)
    parser.add_argument("--gateway-signers", type=Path, required=True)
    parser.add_argument("--ledger", type=Path, required=True)
    parser.add_argument("--gateway-clock-offset-ms", type=int, default=0,
                        help="session-calibrated Jetson-minus-gateway epoch offset")
    parser.add_argument("--gateway-clock-offset-file", type=Path,
                        help="periodically refreshed session clock offset")
    parser.add_argument("--posture", action="store_true", help="enable supervised stand and crouch")
    parser.add_argument("--motion", action="store_true", help="enable supervised fixed motion and stop")
    args = parser.parse_args()
    if abs(args.gateway_clock_offset_ms) > 300000:
        parser.error("gateway clock offset must not exceed 5 minutes")
    key = NodeKeys(args.key, args.gateway_signers)
    asyncio.run(serve(args, key))


if __name__ == "__main__":
    main()
