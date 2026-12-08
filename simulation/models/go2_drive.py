"""Map simulation stance and velocity to a synchronized 12-joint Go2 demo gait."""

import math
import time

import rclpy
from geometry_msgs.msg import Twist
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from std_msgs.msg import Float64

from go2_world import JOINT_TOPIC, LEGS


class Go2Drive(Node):
    def __init__(self):
        super().__init__("go2_kinematic_drive")
        self.crouch = 0.25
        self.command = Twist()
        self.last_command = 0.0
        self.phase = 0.0
        self.targets = {
            leg: [self.create_publisher(Float64, f"{JOINT_TOPIC}{leg}_{axis}_joint", 1)
                  for axis in ("hip", "thigh", "calf")]
            for leg in LEGS
        }
        self.create_subscription(Float64, "/efw/gz/leg_target", self.stance, 1)
        self.create_subscription(Twist, "/efw/gz/cmd_vel", self.velocity, 1)
        self.create_timer(0.025, self.step)

    def stance(self, message):
        if math.isfinite(message.data):
            self.crouch = min(0.7, max(0.0, message.data))

    def velocity(self, message):
        self.command = message
        self.last_command = time.monotonic()

    def step(self):
        fresh = time.monotonic() - self.last_command < 0.25
        x = self.command.linear.x if fresh else 0.0
        yaw = self.command.angular.z if fresh else 0.0
        amplitude = min(1.0, abs(x) / 0.28 + abs(yaw) / 0.85)
        if amplitude > 0.02:
            self.phase = (self.phase + math.tau * 1.8 * 0.025) % math.tau
        for leg, publishers in self.targets.items():
            angle = self.phase + (math.pi if leg in ("FR", "RL") else 0.0)
            left = leg.endswith("L")
            swing = max(0.0, math.sin(angle)) * amplitude
            stride = min(1.0, max(-1.0, (x + (-0.12 if left else 0.12) * yaw) / 0.28))
            values = (
                (0.07 if left else -0.07) + 0.035 * yaw * math.sin(angle),
                0.75 + self.crouch * 0.5 + 0.22 * stride * math.cos(angle) + 0.22 * swing,
                -1.48 - self.crouch - 0.44 * swing,
            )
            for publisher, target in zip(publishers, values):
                publisher.publish(Float64(data=target))


def main():
    rclpy.init()
    node = Go2Drive()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
