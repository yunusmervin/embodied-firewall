"""Gazebo demonstration controls driven by the simulation ROS 2 interface."""

import argparse
import json
import subprocess
import sys
import tempfile
import time
import tkinter as tk
from contextlib import ExitStack
from pathlib import Path
from tkinter import ttk

import rclpy
import yaml
from geometry_msgs.msg import Twist
from std_srvs.srv import Trigger

ROOT = Path("/simulation")


def play_steps(elapsed):
    command = Twist()
    if elapsed < 2.4:
        command.linear.x = 0.28
    elif elapsed < 4.0:
        command.angular.z = -0.8
    return command


def show_panel(window, node, processes, autoplay, go2):
    title = "Unitree Go2 controls" if go2 else "Quadruped controls"
    window.title(title)
    window.geometry("370x210+20+30")

    body = ttk.Frame(window, padding=16)
    body.pack(fill="both", expand=True)
    ttk.Label(body, text="Unitree Go2 · Warehouse" if go2 else "Quadruped simulation", font=("Sans", 14, "bold")).pack(anchor="w")

    publisher = node.create_publisher(Twist, "/efw/sim/velocity", 1)
    clients = {name: node.create_client(Trigger, f"/efw/sim/{name}") for name in ("stand", "stop", "status")}
    telemetry = tk.StringVar(value="Waiting for Gazebo state…")
    activity = tk.StringVar(value="Ready")
    buttons = ttk.Frame(body, padding=(0, 12))
    buttons.pack(fill="x")
    started, status_request, poll_at = None, None, 0.0

    def send(name):
        client = clients[name]
        if client.service_is_ready():
            client.call_async(Trigger.Request())
            return True
        activity.set("Controller is starting")
        return False

    def stop():
        nonlocal started
        started = None
        publisher.publish(Twist())
        send("stop")
        activity.set("Stopped")

    def play():
        nonlocal started
        if send("stand"):
            started = time.monotonic() + 0.6
            activity.set("Demo running")

    ttk.Button(buttons, text="Stand", command=lambda: send("stand")).pack(side="left")
    ttk.Button(buttons, text="Play demo", command=play).pack(side="left", padx=8)
    ttk.Button(buttons, text="Stop", command=stop).pack(side="left")
    ttk.Label(body, textvariable=telemetry).pack(anchor="w")
    ttk.Label(body, textvariable=activity, padding=(0, 8)).pack(anchor="w")

    def tick():
        nonlocal started, status_request, poll_at, autoplay
        if any(process.poll() is not None for process in processes):
            window.destroy()
            return
        rclpy.spin_once(node, timeout_sec=0)
        now = time.monotonic()
        if started is not None and now >= started:
            if now - started < 4.0:
                publisher.publish(play_steps(now - started))
            else:
                stop()
        if status_request is not None and status_request.done():
            result = status_request.result()
            status_request = None
            if result.success:
                state = json.loads(result.message)
                pos, vel = state["position_m"], state["velocity_mps"]
                telemetry.set(f"X {pos['x']:.2f} m    Y {pos['y']:.2f} m\nForward {vel['x']:.2f} m/s")
                if autoplay and clients["stand"].service_is_ready():
                    autoplay = False
                    window.after(1100, play)
            else:
                telemetry.set("Waiting for Gazebo state…")
        if now >= poll_at and status_request is None and clients["status"].service_is_ready():
            status_request = clients["status"].call_async(Trigger.Request())
            poll_at = now + 0.25
        window.after(45, tick)

    def close():
        stop()
        window.destroy()

    window.protocol("WM_DELETE_WINDOW", close)
    tick()


def finish(process):
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--play", action="store_true")
    parser.add_argument("--simple", action="store_true")
    parser.add_argument("--gazebo", action="store_true")
    args = parser.parse_args()
    with ExitStack() as cleanup:
        go2 = not args.simple
        world = ROOT / "worlds/quadruped.sdf"
        bridge = ROOT / "ros2_ws/bridge.yaml"
        commands = []
        if go2:
            sys.path.insert(0, str(ROOT / "models"))
            from go2_world import create_bridge, create_world

            generated = Path(cleanup.enter_context(tempfile.TemporaryDirectory(prefix="go2-")))
            world = create_world(Path("/go2-assets"), generated)
            bridge = create_bridge(bridge, generated)
            commands.append(["python3", str(ROOT / "models/go2_drive.py")])
        if go2 and not args.gazebo:
            (Path.home() / ".rviz2").mkdir(exist_ok=True)
            params = generated / "robot-state.yaml"
            params.write_text(yaml.safe_dump({
                "robot_state_publisher": {
                    "ros__parameters": {"robot_description": (generated / "go2.urdf").read_text(), "publish_frequency": 30.0},
                },
            }))
            commands.extend((
                ["gz", "sim", "-s", "-r", str(world)],
                ["python3", str(ROOT / "gui/rviz_scene.py"), str(world)],
                ["ros2", "run", "robot_state_publisher", "robot_state_publisher", "--ros-args", "--params-file", str(params)],
                ["rviz2", "-d", str(ROOT / "gui/go2.rviz")],
            ))
        else:
            commands.append(["gz", "sim", "-r", "--gui-config", str(ROOT / "gui/view.config"), str(world)])
        commands.extend((
            ["ros2", "run", "ros_gz_bridge", "parameter_bridge", "--ros-args", "-p", f"config_file:={bridge}"],
            ["python3", str(ROOT / "ros2_ws/sim_control.py")],
        ))
        processes = []
        for command in commands:
            process = subprocess.Popen(command)
            processes.append(process)
            cleanup.callback(finish, process)
        rclpy.init()
        cleanup.callback(rclpy.try_shutdown)
        node = rclpy.create_node("efw_gui")
        cleanup.callback(node.destroy_node)
        window = tk.Tk()
        show_panel(window, node, processes, args.play, go2)
        window.mainloop()


if __name__ == "__main__":
    main()
