"""ROS 2 command and state interface for the project-only Gazebo model."""

import json
import math
import time

import rclpy
from geometry_msgs.msg import Twist
from nav_msgs.msg import Odometry
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from sensor_msgs.msg import JointState
from std_msgs.msg import Float64
from std_srvs.srv import Trigger

COMMAND_TIMEOUT = 0.6
STATE_TIMEOUT = 1.0


class SimulationControl(Node):
    def __init__(self):
        super().__init__("efw_simulation_control")
        self.command = Twist()
        self.command_time = 0.0
        self.leg_target = 0.25
        self.odometry = None
        self.joints = None

        self.motion = self.create_publisher(Twist, "/efw/gz/cmd_vel", 5)
        self.legs = self.create_publisher(Float64, "/efw/gz/leg_target", 5)
        self.create_subscription(Twist, "/efw/sim/velocity", self.set_velocity, 1)
        self.create_subscription(Odometry, "/efw/gz/odometry", self.receive_odometry, 5)
        self.create_subscription(JointState, "/efw/gz/joints", self.receive_joints, 5)
        self.create_service(Trigger, "/efw/sim/stand", self.stand)
        self.create_service(Trigger, "/efw/sim/crouch", self.crouch)
        self.create_service(Trigger, "/efw/sim/stop", self.stop)
        self.create_service(Trigger, "/efw/sim/status", self.status)
        self.create_timer(0.05, self.publish_targets)

    def set_velocity(self, message):
        linear, angular = message.linear, message.angular
        if (
            math.hypot(linear.x, linear.y) <= 0.5
            and abs(angular.z) <= 1.0
            and linear.z == angular.x == angular.y == 0.0
        ):
            self.command = message
            self.command_time = time.monotonic()
        else:
            self.clear_velocity()
            self.get_logger().warning("Rejected out-of-range simulation velocity")

    def publish_targets(self):
        if time.monotonic() - self.command_time > COMMAND_TIMEOUT:
            self.command = Twist()
        self.motion.publish(self.command)
        self.legs.publish(Float64(data=self.leg_target))

    def clear_velocity(self):
        self.command = Twist()
        self.command_time = 0.0
        self.motion.publish(self.command)

    def receive_odometry(self, message):
        self.odometry = time.monotonic(), message

    def receive_joints(self, message):
        self.joints = time.monotonic(), message

    def stand(self, _request, response):
        self.clear_velocity()
        self.leg_target = 0.0
        response.success = True
        response.message = "Neutral leg position requested"
        return response

    def crouch(self, _request, response):
        self.clear_velocity()
        self.leg_target = 0.7
        response.success = True
        response.message = "Folded leg position requested"
        return response

    def stop(self, _request, response):
        self.clear_velocity()
        response.success = True
        response.message = "Zero velocity requested"
        return response

    def status(self, _request, response):
        now = time.monotonic()
        if not self.odometry or not self.joints or any(
            now - sample[0] > STATE_TIMEOUT for sample in (self.odometry, self.joints)
        ):
            response.message = "Waiting for fresh Gazebo odometry and joint state"
            return response
        pose = self.odometry[1].pose.pose
        velocity = self.odometry[1].twist.twist
        joints = self.joints[1]
        response.success = True
        response.message = json.dumps({
            "position_m": {"x": pose.position.x, "y": pose.position.y},
            "velocity_mps": {"x": velocity.linear.x, "y": velocity.linear.y},
            "yaw_rate_radps": velocity.angular.z,
            "joint_positions_rad": dict(zip(joints.name, joints.position)),
        })
        return response


def main():
    rclpy.init()
    node = SimulationControl()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
