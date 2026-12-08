"""Run an isolated Go2 simulator with an outbound P2 lab adapter."""

import argparse
import os
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

SIM = Path("/simulation")
sys.path.insert(0, str(SIM / "models"))
from go2_world import create_bridge, create_world


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("gateway_ip")
    parser.add_argument("gateway_port", type=int)
    parser.add_argument("--secure", action="store_true")
    args = parser.parse_args()
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    children = []
    try:
        with tempfile.TemporaryDirectory(prefix="efw-hil-") as temp:
            directory = Path(temp)
            world = create_world(Path("/go2-assets"), directory)
            bridge = create_bridge(SIM / "ros2_ws/bridge.yaml", directory)
            security = ["--tls-dir", "/efw-tls"] if args.secure else ["--lab-plaintext"]
            commands = (
                ["gz", "sim", "-s", "-r", str(world)],
                ["ros2", "run", "ros_gz_bridge", "parameter_bridge", "--ros-args", "-p", f"config_file:={bridge}"],
                [sys.executable, str(SIM / "models/go2_drive.py")],
                [sys.executable, str(SIM / "ros2_ws/sim_control.py")],
                [sys.executable, "-m", "simulation.robot_adapter.service", *security,
                 "--gateway-ip", args.gateway_ip, "--gateway-port", str(args.gateway_port)],
            )
            for command in commands:
                children.append(subprocess.Popen(command, start_new_session=True))
            rotated = False
            while True:
                if not rotated and Path("/efw-rotation/switch").is_file():
                    adapter = children[-1]
                    if adapter.poll() is None:
                        os.killpg(adapter.pid, signal.SIGTERM)
                        adapter.wait(timeout=4)
                    command = ["/efw-tls-next" if arg == "/efw-tls" else arg for arg in commands[-1]]
                    children[-1] = subprocess.Popen(command, start_new_session=True)
                    rotated = True
                for child in children:
                    if child.poll() is not None:
                        raise RuntimeError(f"simulation component exited ({child.returncode}): {child.args[0]}")
                time.sleep(.2)
    finally:
        for child in reversed(children):
            if child.poll() is None:
                os.killpg(child.pid, signal.SIGTERM)
        for child in reversed(children):
            try:
                child.wait(timeout=2)
            except subprocess.TimeoutExpired:
                os.killpg(child.pid, signal.SIGKILL)
                child.wait()


if __name__ == "__main__":
    main()
