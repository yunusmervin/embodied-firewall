"""Acceptance probes executed in an isolated ROS 2 / Gazebo container."""

import argparse
import contextlib
import json
import os
import subprocess
import tempfile
import time
from pathlib import Path


class Probes:
    def __init__(self, resources, logs):
        self.resources = resources
        self.logs = Path(logs)

    def start(self, label, *command):
        path = self.logs / f"{label}.txt"
        with path.open("wb") as output:
            process = subprocess.Popen(command, stdout=output, stderr=subprocess.STDOUT)
        self.resources.callback(self.stop, process)
        return process, path

    @staticmethod
    def stop(process):
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()

    @staticmethod
    def wait_for(marker, process, log, timeout=18):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            output = log.read_text(errors="replace")
            for line in output.splitlines():
                if marker in line:
                    print(line, flush=True)
                    return
            if process.poll() is not None:
                break
            time.sleep(0.2)
        raise RuntimeError(f"{log.stem} did not emit {marker!r}")


def check_ros(probes):
    print(f"ROS_DISTRO={os.environ['ROS_DISTRO']}", flush=True)
    listener, log = probes.start("listener", "ros2", "run", "demo_nodes_cpp", "listener")
    probes.start("talker", "ros2", "run", "demo_nodes_cpp", "talker")
    probes.wait_for("I heard: [Hello World:", listener, log)


def check_gazebo(probes):
    subprocess.run(["gz", "sim", "--version"], check=True, timeout=10)
    gazebo, _ = probes.start("gazebo", "gz", "sim", "-s", "-r", "/empty.sdf")
    probes.start(
        "bridge", "ros2", "run", "ros_gz_bridge", "parameter_bridge",
        "/clock@rosgraph_msgs/msg/Clock[gz.msgs.Clock",
        "/efw_bridge_probe@geometry_msgs/msg/Twist]gz.msgs.Twist",
    )
    clock, log = probes.start("ros-clock", "ros2", "topic", "echo", "/clock", "rosgraph_msgs/msg/Clock")
    probes.wait_for("nanosec:", clock, log, timeout=24)
    if gazebo.poll() is not None:
        raise RuntimeError("Gazebo process stopped")
    echo, log = probes.start("gazebo-echo", "gz", "topic", "-e", "-t", "/efw_bridge_probe")
    probes.start(
        "ros-publisher", "ros2", "topic", "pub", "-r", "4",
        "/efw_bridge_probe", "geometry_msgs/msg/Twist", "{linear: {x: 0.125}}",
    )
    probes.wait_for("x: 0.125", echo, log)



def start_model(probes, *, world="/quadruped.sdf", bridge="/bridge.yaml"):
    probes.start("gazebo", "gz", "sim", "-s", "-r", str(world))
    probes.start(
        "bridge", "ros2", "run", "ros_gz_bridge", "parameter_bridge",
        "--ros-args", "-p", f"config_file:={bridge}",
    )


def check_model(probes):
    import rclpy
    from geometry_msgs.msg import Twist
    from nav_msgs.msg import Odometry
    from sensor_msgs.msg import JointState
    from std_msgs.msg import Float64

    start_model(probes)
    rclpy.init()
    probes.resources.callback(rclpy.try_shutdown)
    node = rclpy.create_node("efw_model_probe")
    probes.resources.callback(node.destroy_node)
    latest = {}
    node.create_subscription(JointState, "/efw/gz/joints", lambda msg: latest.update(joints=msg), 5)
    node.create_subscription(Odometry, "/efw/gz/odometry", lambda msg: latest.update(odom=msg), 5)
    leg = node.create_publisher(Float64, "/efw/gz/leg_target", 5)
    velocity = node.create_publisher(Twist, "/efw/gz/cmd_vel", 5)
    deadline = time.monotonic() + 16
    while time.monotonic() < deadline:
        leg.publish(Float64(data=0.25))
        command = Twist()
        command.linear.x = 0.2
        velocity.publish(command)
        rclpy.spin_once(node, timeout_sec=0.1)
        joints = latest.get("joints")
        odom = latest.get("odom")
        if (joints and len(joints.position) == 4 and
                all(abs(position - 0.25) < 0.06 for position in joints.position)
                and odom and odom.pose.pose.position.x > 0.08):
            velocity.publish(Twist())
            print(f"Gazebo joint positions: {list(joints.position)}")
            print(f"Gazebo odometry x: {odom.pose.pose.position.x:.3f} m")
            return
    raise RuntimeError(f"joint target or translation not observed (received: {sorted(latest)})")



def check_controls(probes, *, go2=False):
    import rclpy
    from geometry_msgs.msg import Twist
    from std_srvs.srv import Trigger

    expected_joints = None
    if go2:
        from go2_world import JOINTS, create_bridge, create_world

        expected_joints = set(JOINTS)
        world = create_world(Path("/go2-assets"), probes.logs)
        bridge = create_bridge(Path("/bridge.yaml"), probes.logs)
        start_model(probes, world=world, bridge=bridge)
        probes.start("go2-drive", "python3", "/go2-model/go2_drive.py")
    else:
        start_model(probes)
    probes.start("simulation-control", "python3", "/sim_control.py")
    rclpy.init()
    probes.resources.callback(rclpy.try_shutdown)
    node = rclpy.create_node("efw_control_probe")
    probes.resources.callback(node.destroy_node)

    clients = {name: node.create_client(Trigger, f"/efw/sim/{name}") for name in ("status", "stand", "stop")}
    for name, client in clients.items():
        if not client.wait_for_service(timeout_sec=12):
            raise RuntimeError(f"simulation service unavailable: {name}")

    def call(name):
        future = clients[name].call_async(Trigger.Request())
        rclpy.spin_until_future_complete(node, future, timeout_sec=1)
        if not future.done():
            clients[name].remove_pending_request(future)
            raise RuntimeError(f"simulation service timed out: {name}")
        return future.result()

    def wait_for_state(description, predicate, command=None):
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            if command is not None:
                publisher.publish(command)
            result = call("status")
            if result.success:
                sample = json.loads(result.message)
                if predicate(sample):
                    print(f"PASS {description} — {result.message}", flush=True)
                    return sample
            time.sleep(0.08)
        raise RuntimeError(f"simulation state did not match: {description}")

    def leg_pose(sample, goal):
        joints = sample["joint_positions_rad"]
        if not go2:
            return len(joints) == 4 and all(abs(value - goal) < 0.05 for value in joints.values())
        if set(joints) != expected_joints:
            return False
        return all(
            abs(value - (0.75 + goal * 0.5)) < 0.07 if name.endswith("_thigh_joint")
            else abs(value - (-1.48 - goal)) < 0.07 if name.endswith("_calf_joint")
            else abs(abs(value) - 0.07) < 0.035
            for name, value in joints.items()
        )

    def gait(sample):
        return any(
            abs(value - 0.75) > 0.07
            for name, value in sample["joint_positions_rad"].items()
            if name.endswith("_thigh_joint")
        )

    def stopped(sample):
        return abs(sample["velocity_mps"]["x"]) < 0.02 and abs(sample["yaw_rate_radps"]) < 0.05

    publisher = node.create_publisher(Twist, "/efw/sim/velocity", 1)
    initial = wait_for_state("状态查询 / 初始姿态", lambda state: leg_pose(state, 0.25))
    if not call("stand").success:
        raise RuntimeError("stand service rejected request")
    wait_for_state("站立目标实际到位", lambda state: leg_pose(state, 0.0))

    motion = Twist()
    motion.linear.x = 0.2
    wait_for_state("速度指令产生实际位移", lambda state: (
        state["position_m"]["x"] > initial["position_m"]["x"] + 0.08
        and state["velocity_mps"]["x"] > 0.1
    ), motion)
    if go2:
        wait_for_state("Go2 步态改变了官方模型关节角", gait, motion)
        turn = Twist()
        turn.angular.z = 0.5
        wait_for_state("Go2 转向指令产生实际角速度", lambda state: state["yaw_rate_radps"] > 0.25, turn)
    if not call("stop").success:
        raise RuntimeError("stop service rejected request")
    wait_for_state("停止后速度归零", stopped)

    def moving(sample):
        return sample["velocity_mps"]["x"] > 0.1

    wait_for_state("恢复运动", moving, motion)
    invalid = Twist()
    invalid.linear.x = 1.0
    wait_for_state("越界速度使仿真停止", stopped, invalid)
    wait_for_state("看门狗前的运动", moving, motion)
    time.sleep(0.8)
    wait_for_state("速度指令超时自动停止", stopped)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("ros", "gazebo", "model", "controls", "go2"))
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as logs, contextlib.ExitStack() as resources:
        probes = Probes(resources, logs)
        try:
            if args.mode == "go2":
                check_controls(probes, go2=True)
            else:
                check = {"ros": check_ros, "gazebo": check_gazebo, "model": check_model, "controls": check_controls}
                check[args.mode](probes)
        except (OSError, RuntimeError, subprocess.SubprocessError):
            for path in sorted(Path(logs).glob("*.txt")):
                print(f"--- {path.stem} ---\n{path.read_text(errors='replace')[-2500:]}", flush=True)
            raise
        print(f"PASS {args.mode} smoke", flush=True)


if __name__ == "__main__":
    main()
