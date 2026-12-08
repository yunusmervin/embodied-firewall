"""Stream Gazebo odometry and joint samples from the existing ROS environment."""

import base64
import json

import rclpy
from nav_msgs.msg import Odometry
from sensor_msgs.msg import JointState
from rclpy.serialization import serialize_message


def send(kind, message):
    data = base64.b64encode(serialize_message(message)).decode("ascii")
    print(json.dumps({"kind": kind, "cdr": data}, separators=(",", ":")), flush=True)


def main():
    rclpy.init(args=[])
    node = rclpy.create_node("efw_live_view_sender")
    node.create_subscription(Odometry, "/efw/gz/odometry", lambda msg: send("pose", msg), 5)
    node.create_subscription(JointState, "/efw/gz/joints", lambda msg: send("joints", msg), 5)
    try:
        rclpy.spin(node)
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
