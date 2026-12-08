"""Render the live simulation in RViz without starting a second simulator."""

import base64
import json
import subprocess
import sys
import tempfile
import threading
from contextlib import ExitStack
from pathlib import Path
from queue import Empty, Queue

import rclpy
import yaml
from nav_msgs.msg import Odometry
from rclpy.serialization import deserialize_message
from sensor_msgs.msg import JointState

from rviz_scene import RvizScene

ROOT = Path("/simulation")
sys.path.insert(0, str(ROOT / "models"))
from go2_world import create_world


def stream(queue, ended):
    try:
        for line in sys.stdin.buffer:
            value = json.loads(line)
            if queue.full():
                try:
                    queue.get_nowait()
                except Empty:
                    pass
            queue.put(value)
    finally:
        ended.set()


def stop(child):
    if child.poll() is None:
        child.terminate()
        child.wait(timeout=4)


def main():
    with ExitStack() as cleanup:
        generated = Path(cleanup.enter_context(tempfile.TemporaryDirectory(prefix="efw-rviz-view-")))
        world = create_world(Path("/go2-assets"), generated)
        params = generated / "robot-state.yaml"
        params.write_text(yaml.safe_dump({"robot_state_publisher": {"ros__parameters": {
            "robot_description": (generated / "go2.urdf").read_text(), "publish_frequency": 30.0,
        }}}))
        (Path.home() / ".rviz2").mkdir(exist_ok=True)
        rsp = subprocess.Popen(["ros2", "run", "robot_state_publisher", "robot_state_publisher",
                                "--ros-args", "--params-file", str(params)])
        cleanup.callback(stop, rsp)
        rviz = subprocess.Popen(["rviz2", "-d", str(ROOT / "gui/go2.rviz")])
        cleanup.callback(stop, rviz)
        rclpy.init(args=[])
        cleanup.callback(rclpy.try_shutdown)
        scene = RvizScene(world)
        cleanup.callback(scene.destroy_node)
        handlers = {"pose": (Odometry, scene.odometry), "joints": (JointState, scene.republish_joints)}
        samples = Queue(maxsize=16)
        ended = threading.Event()
        threading.Thread(target=stream, args=(samples, ended), daemon=True).start()
        observed = set()
        while rviz.poll() is None and rsp.poll() is None and not ended.is_set():
            rclpy.spin_once(scene, timeout_sec=0)
            try:
                sample = samples.get(timeout=.04)
            except Empty:
                continue
            kind = sample["kind"]
            message_type, handler = handlers[kind]
            handler(deserialize_message(base64.b64decode(sample["cdr"], validate=True), message_type))
            if kind not in observed:
                observed.add(kind)
                if observed == handlers.keys():
                    print("RViz now displays pose and joints from the live Dashboard simulation", flush=True)


if __name__ == "__main__":
    main()
