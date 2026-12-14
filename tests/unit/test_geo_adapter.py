import subprocess
from unittest.mock import Mock

import pytest

from robot.geo_adapter import GeoAdapter, Go2Adapter


POSITION = (
    "POSITION available=1 x_m=1 y_m=-2 z_m=.3 roll_deg=4 pitch_deg=-5 yaw_deg=60 "
    "vx_mps=0 vy_mps=0 vz_mps=0 yaw_rate_radps=0 marker=100 state_age_ms=2"
)


def make_adapter(output=POSITION):
    run = Mock(return_value=subprocess.CompletedProcess([], 0, output, ""))
    return GeoAdapter(Go2Adapter("/tools", "eth0", run=run)), run


def test_read_only_sample_preserves_axes_and_unknown_frame():
    adapter, run = make_adapter()
    assert adapter.sample() == {
        "source": "go2-cur-pos", "position_m": [1, -2, .3], "attitude_deg": [4, -5, 60],
        "state_age_ms": 2, "marker": 100, "frame_id": None, "map_id": None,
    }
    run.assert_called_once_with(["/tools/go2-cur-pos/build/cur_pos", "eth0"],
                                timeout=3, capture_output=True, text=True, check=False)


def test_probe_does_not_publish_coordinates_or_infer_navigation():
    adapter, run = make_adapter()
    report = adapter.probe()
    assert set(report) == {"capabilities", "map_ready", "state_age_ms"}
    assert report["map_ready"] is False
    capabilities = report["capabilities"]
    assert capabilities.pop("position") == capabilities.pop("attitude") == "observed"
    assert capabilities == dict.fromkeys(
        ("slam", "map_frame", "pause", "cancel", "astar", "voice", "task_feedback"),
        "unverified")
    assert run.call_count == 1


@pytest.mark.parametrize("field", ["x_m=nan", "yaw_deg=inf", "state_age_ms=501",
                                   "marker=-1", "available=0"])
def test_invalid_sample(field):
    key = field.split("=")[0]
    output = " ".join(field if item.startswith(key + "=") else item for item in POSITION.split())
    adapter, _ = make_adapter(output)
    report = adapter.probe()
    assert report["capabilities"]["position"] == "unavailable"
    assert not report["map_ready"] and "error" in report


def test_timeout_does_not_reuse_last_sample():
    adapter, run = make_adapter()
    assert adapter.probe()["capabilities"]["position"] == "observed"
    run.side_effect = subprocess.TimeoutExpired("cur_pos", 3)
    report = adapter.probe()
    assert report["error"] == "sdk_unavailable"
    assert "state_age_ms" not in report
