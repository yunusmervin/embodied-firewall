"""Publish the Gazebo warehouse and Go2 telemetry in RViz's odom frame."""

import argparse
import xml.etree.ElementTree as ET
from pathlib import Path

import rclpy
from geometry_msgs.msg import TransformStamped
from nav_msgs.msg import Odometry
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile
from sensor_msgs.msg import JointState
from tf2_ros import TransformBroadcaster
from visualization_msgs.msg import Marker, MarkerArray


def warehouse_markers(world_path):
    world = ET.parse(world_path).getroot().find("world")
    warehouse = world.find("model[@name='warehouse']")
    visuals = warehouse.findall("link/visual")
    if not visuals:
        raise ValueError("warehouse contains no visuals")
    output = MarkerArray()
    for index, visual in enumerate(visuals):
        shape = Marker()
        shape.header.frame_id = "odom"
        shape.ns = "warehouse"
        shape.id = index
        shape.type = Marker.CUBE
        shape.action = Marker.ADD
        x, y, z, roll, pitch, yaw = map(float, visual.findtext("pose").split())
        if roll or pitch or yaw:
            raise ValueError("expected axis-aligned warehouse visual")
        shape.pose.position.x, shape.pose.position.y, shape.pose.position.z = x, y, z
        shape.pose.orientation.w = 1.0
        shape.scale.x, shape.scale.y, shape.scale.z = map(float, visual.findtext("geometry/box/size").split())
        shape.color.r, shape.color.g, shape.color.b, shape.color.a = map(float, visual.findtext("material/diffuse").split())
        output.markers.append(shape)
    return output


class RvizScene(Node):
    def __init__(self, world):
        super().__init__("go2_rviz_scene")
        self.broadcaster = TransformBroadcaster(self)
        self.joints = self.create_publisher(JointState, "/joint_states", 10)
        self.geometry = self.create_publisher(
            MarkerArray, "/efw/rviz/warehouse", QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL),
        )
        self.geometry.publish(warehouse_markers(world))
        self.create_subscription(Odometry, "/efw/gz/odometry", self.odometry, 10)
        self.create_subscription(JointState, "/efw/gz/joints", self.republish_joints, 10)

    def odometry(self, sample):
        transform = TransformStamped()
        transform.header.stamp = self.get_clock().now().to_msg()
        transform.header.frame_id = "odom"
        transform.child_frame_id = "base"
        point = sample.pose.pose.position
        destination = transform.transform.translation
        destination.x, destination.y, destination.z = point.x, point.y, point.z
        transform.transform.rotation = sample.pose.pose.orientation
        self.broadcaster.sendTransform(transform)

    def republish_joints(self, sample):
        sample.header.stamp = self.get_clock().now().to_msg()
        self.joints.publish(sample)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("world", type=Path)
    args = parser.parse_args()
    rclpy.init(args=[])
    node = RvizScene(args.world)
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
