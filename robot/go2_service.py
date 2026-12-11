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


async def serve(args, key):
    adapter = Go2Adapter(args.tools, args.interface)
    boundary = ExecutionBoundary(adapter, key, "go2-real", RequestLedger(args.ledger),
                                 clock=lambda: time.time() - args.gateway_clock_offset_ms / 1000)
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
    parser.add_argument("--posture", action="store_true", help="enable supervised stand and crouch")
    parser.add_argument("--motion", action="store_true", help="enable supervised fixed motion and stop")
    args = parser.parse_args()
    if abs(args.gateway_clock_offset_ms) > 300000:
        parser.error("gateway clock offset must not exceed 5 minutes")
    key = NodeKeys(args.key, args.gateway_signers)
    asyncio.run(serve(args, key))


if __name__ == "__main__":
    main()
