"""Read-only Go2 localization probe. Run on Jetson with python -m robot.geo_adapter."""

import argparse
import json

from robot.go2_adapter import AdapterError, Go2Adapter


class GeoAdapter:
    """Read one SDK sample without assuming that SDK axes match a SLAM map."""

    def __init__(self, go2):
        self.go2 = go2

    def sample(self):
        pose = self.go2.pose(timeout=3)
        return {
            "source": "go2-cur-pos",
            "frame_id": None,
            "map_id": None,
            "position_m": [pose[key] for key in ("x_m", "y_m", "z_m")],
            "attitude_deg": [pose[key] for key in ("roll_deg", "pitch_deg", "yaw_deg")],
            "state_age_ms": pose["state_age_ms"],
            "marker": pose["marker"],
        }

    def probe(self):
        # A successful cur_pos read says nothing about navigation or task feedback.
        capabilities = dict.fromkeys((
            "slam", "map_frame", "pause", "cancel", "astar", "voice", "task_feedback",
        ), "unverified")
        try:
            sample = self.sample()
        except AdapterError as error:
            capabilities.update(position="unavailable", attitude="unavailable")
            return {"capabilities": capabilities, "error": error.code, "map_ready": False}
        capabilities.update(position="observed", attitude="observed")
        return {"capabilities": capabilities, "state_age_ms": sample["state_age_ms"],
                "map_ready": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True)
    parser.add_argument("--interface", required=True)
    args = parser.parse_args()
    report = GeoAdapter(Go2Adapter(args.root, args.interface)).probe()
    print(json.dumps(report, sort_keys=True))
    return int("error" in report)


if __name__ == "__main__":
    raise SystemExit(main())
