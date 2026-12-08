"""Convert Unitree's Go2 URDF and build a Gazebo warehouse demonstration world."""

import argparse
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

LEGS = ("FL", "FR", "RL", "RR")
JOINTS = tuple(f"{leg}_{axis}_joint" for leg in LEGS for axis in ("hip", "thigh", "calf"))
JOINT_TOPIC = "/efw/go2/joint/"
WALL = "0.61 0.64 0.66 1"
STEEL = "0.10 0.24 0.38 1"
CARDBOARD = "0.48 0.32 0.18 1"
YELLOW = "0.94 0.69 0.12 1"


def element(parent, tag, text=None, **attrs):
    node = ET.SubElement(parent, tag, attrs)
    node.text = text
    return node


def plugin(parent, filename, name, **fields):
    node = element(parent, "plugin", filename=f"gz-sim-{filename}-system", name=f"gz::sim::systems::{name}")
    for tag, value in fields.items():
        element(node, tag, str(value))


def box(link, name, center, size, color):
    visual = element(link, "visual", name=name)
    element(visual, "pose", " ".join(map(str, (*center, 0, 0, 0))))
    shape = element(element(visual, "geometry"), "box")
    element(shape, "size", " ".join(map(str, size)))
    material = element(visual, "material")
    element(material, "ambient", color)
    element(material, "diffuse", color)


def warehouse(world):
    model = element(world, "model", name="warehouse")
    element(model, "static", "true")
    link = element(model, "link", name="structure")
    for row in range(-3, 4):
        for col in range(-3, 4):
            shade = 0.43 + ((row * 7 + col * 3) % 6) * 0.009
            box(link, f"slab_{row}_{col}", (2 * row, 2 * col, -0.04), (1.99, 1.99, 0.08),
                f"{shade:.3f} {shade + 0.018:.3f} {shade + 0.027:.3f} 1")
    for side in (-1, 1):
        for mark in range(-6, 8):
            box(link, f"lane_{side}_{mark}", (mark * 0.72, side * 0.84, 0.003),
                (0.53, 0.045, 0.006), YELLOW)
    box(link, "end_wall", (5.8, 0, 1.55), (0.13, 12, 3.1), WALL)
    box(link, "side_wall", (0, 5.8, 1.55), (12, 0.13, 3.1), WALL)
    box(link, "loading_door", (5.70, 0, 1.35), (0.08, 2.5, 2.55), STEEL)
    for slat in range(13):
        box(link, f"door_slat_{slat}", (5.65, 0, 0.19 + slat * 0.19), (0.018, 2.48, 0.018),
            "0.35 0.43 0.52 1")
    for bay in range(6):
        x = -3.0 + bay * 1.55
        for dx in (-0.73, 0.73):
            for y in (1.72, 2.36):
                box(link, f"upright_{bay}_{dx}_{y}", (x + dx, y, 0.91), (0.045, 0.05, 1.82), STEEL)
        for level in range(3):
            z = 0.11 + level * 0.57
            box(link, f"rack_{bay}_{level}", (x, 2.04, z), (1.45, 0.65, 0.064), "0.73 0.35 0.09 1")
            for load in range(2):
                h = 0.25 + 0.06 * ((bay + level + load) % 3)
                bx = x + (load - 0.5) * 0.57
                box(link, f"box_{bay}_{level}_{load}", (bx, 2.04, z + 0.032 + h / 2),
                    (0.49, 0.47, h), CARDBOARD)
                box(link, f"label_{bay}_{level}_{load}", (bx + 0.10, 1.803, z + 0.115),
                    (0.096, 0.004, 0.058), "0.83 0.80 0.69 1")
    for n in range(5):
        x = -4 + n * 2
        box(link, f"beam_{n}", (x, 1.7, 2.8), (0.11, 7.5, 0.12), STEEL)
        box(link, f"light_{n}", (x, 0.0, 2.72), (0.06, 1.4, 0.055), "0.85 0.91 1.0 1")
    for n in range(6):
        x = 2.9 + (n % 3) * 0.16
        box(link, f"pallet_{n}", (x, -1.76, 0.036 + (n // 3) * 0.065),
            (0.12, 0.64, 0.044), "0.43 0.31 0.19 1")


def load_go2(assets, directory):
    urdf = ET.parse(assets / "urdf/go2_description.urdf").getroot()
    for mesh in urdf.findall(".//mesh"):
        filename = mesh.get("filename", "")
        prefix = "package://go2_description/dae/"
        if not filename.startswith(prefix):
            raise ValueError(f"unexpected official mesh URI: {filename}")
        path = assets / "dae" / Path(filename).name
        if not path.is_file():
            raise ValueError(f"missing official Go2 mesh: {path.name}")
        mesh.set("filename", path.as_uri())
    source = directory / "go2.urdf"
    ET.ElementTree(urdf).write(source, encoding="utf-8", xml_declaration=True)
    converted = subprocess.run(["gz", "sdf", "-p", str(source)], check=True, capture_output=True, text=True, timeout=25)
    model = ET.fromstring(converted.stdout).find("model")
    if model is None:
        raise RuntimeError("Gazebo URDF conversion returned no model")
    actual = {joint.get("name") for joint in model.findall("joint") if joint.get("type") == "revolute"}
    if actual != set(JOINTS):
        raise RuntimeError(f"unexpected converted joints: {sorted(actual)}")
    model.set("name", "unitree_go2")
    pose = model.find("pose")
    if pose is None:
        pose = ET.Element("pose")
        model.insert(0, pose)
    pose.text = "0 0 0.317 0 0 0"
    for joint in JOINTS:
        plugin(model, "joint-position-controller", "JointPositionController",
               joint_name=joint, topic=JOINT_TOPIC + joint, use_velocity_commands="true", cmd_max=3.0)
    plugin(model, "velocity-control", "VelocityControl", topic="/efw/gz/cmd_vel")
    plugin(model, "odometry-publisher", "OdometryPublisher",
           odom_topic="/efw/gz/odometry", odom_publish_frequency=30, dimensions=3)
    plugin(model, "joint-state-publisher", "JointStatePublisher", topic="/efw/gz/joints", update_rate=30)
    return model


def create_world(assets, directory):
    sdf = ET.Element("sdf", version="1.12")
    world = element(sdf, "world", name="go2_warehouse")
    element(world, "gravity", "0 0 0")
    physics = element(world, "physics", name="demo", type="ignored")
    element(physics, "max_step_size", "0.005")
    element(physics, "real_time_factor", "1")
    scene = element(world, "scene")
    element(scene, "ambient", "0.62 0.63 0.67 1")
    element(scene, "grid", "false")
    light = element(world, "light", name="warehouse_daylight", type="directional")
    element(light, "diffuse", "0.94 0.93 0.89 1")
    element(light, "specular", "0.30 0.32 0.38 1")
    element(light, "direction", "-0.25 0.36 -0.90")
    plugin(world, "physics", "Physics")
    plugin(world, "scene-broadcaster", "SceneBroadcaster")
    warehouse(world)
    world.append(load_go2(assets, directory))
    path = directory / "go2-warehouse.sdf"
    ET.indent(sdf, space="  ")
    ET.ElementTree(sdf).write(path, encoding="utf-8", xml_declaration=True)
    return path


def create_bridge(base, directory):
    # The Go2 drive node consumes the generic scalar stance target within ROS.
    import yaml

    bridge = [entry for entry in yaml.safe_load(base.read_text())
              if entry["ros_topic_name"] != "/efw/gz/leg_target"]
    for joint in JOINTS:
        topic = JOINT_TOPIC + joint
        bridge.append({
            "ros_topic_name": topic,
            "gz_topic_name": topic,
            "ros_type_name": "std_msgs/msg/Float64",
            "gz_type_name": "gz.msgs.Double",
            "direction": "ROS_TO_GZ",
        })
    path = directory / "go2-bridge.yaml"
    path.write_text(yaml.safe_dump(bridge, sort_keys=False))
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("assets", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    print(create_world(args.assets.resolve(), args.output))


if __name__ == "__main__":
    main()
