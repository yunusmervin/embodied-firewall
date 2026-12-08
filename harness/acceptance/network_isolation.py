"""Exercise nftables in disposable network namespaces, with no host rule changes."""

import argparse
import os
import subprocess
import sys
import time
from contextlib import ExitStack

SERVER = """
import socket, sys, threading
def listen(port):
    with socket.socket() as server:
        server.bind((sys.argv[1], port))
        server.listen()
        while True:
            sock, _ = server.accept()
            with sock:
                sock.sendall(b'efw-nft-check')
for port in map(int, sys.argv[2:]):
    threading.Thread(target=listen, args=(port,), daemon=True).start()
threading.Event().wait()
"""
CLIENT = """
import socket, sys
try:
    with socket.create_connection((sys.argv[1], int(sys.argv[2])), timeout=.7) as connection:
        assert connection.recv(16) == b'efw-nft-check'
except TimeoutError:
    sys.exit(3)
"""


def run(*args):
    subprocess.run(args, check=True, stdout=subprocess.DEVNULL)


def stop(process):
    process.terminate()
    process.wait(timeout=3)


def start(cleanup, *argv):
    process = subprocess.Popen(argv)
    cleanup.callback(stop, process)
    return process


def segment(cleanup, name, local, peer):
    process = start(cleanup, "unshare", "-n", "sleep", "45")
    enter = ("nsenter", "-t", str(process.pid), "-n")
    for _ in range(40):
        if os.readlink(f"/proc/{process.pid}/ns/net") != os.readlink("/proc/self/ns/net"):
            break
        time.sleep(.025)
    else:
        raise RuntimeError("peer network namespace did not start")
    run("ip", "link", "add", name, "type", "veth", "peer", "name", "peer0")
    run("ip", "link", "set", "peer0", "netns", str(process.pid))
    run("ip", "addr", "add", local + "/24", "dev", name)
    run("ip", "link", "set", name, "up")
    run(*enter, "ip", "addr", "add", peer + "/24", "dev", "peer0")
    run(*enter, "ip", "link", "set", "peer0", "up")
    run(*enter, "ip", "route", "add", "default", "via", local)
    return enter


def check(description, namespace, addr, port, expected):
    args = (*namespace, sys.executable, "-c", CLIENT, addr, str(port))
    result = subprocess.run(args, check=False).returncode
    if result != expected:
        raise RuntimeError(f"{description}: observed exit {result}, expected {expected}")
    print(f"PASS {description}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("policy")
    args = parser.parse_args()
    with ExitStack() as cleanup:
        robot = segment(cleanup, "robot0", "192.0.2.1", "192.0.2.2")
        cloud = segment(cleanup, "uplink0", "198.51.100.1", "198.51.100.2")
        run("ip", "link", "set", "lo", "up")
        run("sysctl", "-w", "net.ipv4.ip_forward=1")
        start(cleanup, sys.executable, "-c", SERVER, "192.0.2.1", "9443", "9555")
        start(cleanup, *cloud, sys.executable, "-c", SERVER, "198.51.100.2", "48438")
        time.sleep(.2)
        check("baseline cross-interface route", robot, "198.51.100.2", 48438, 0)
        run("nft", "-c", "-f", args.policy)
        run("nft", "-f", args.policy)
        check("robot can reach gateway control port", robot, "192.0.2.1", 9443, 0)
        check("gateway can reach cloud port", (), "198.51.100.2", 48438, 0)
        check("robot cannot reach unrelated local listener", robot, "192.0.2.1", 9555, 3)
        check("robot cannot route directly to cloud", robot, "198.51.100.2", 48438, 3)


if __name__ == "__main__":
    main()
