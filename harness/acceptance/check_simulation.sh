#!/usr/bin/env bash
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
mode=${1:-}
case "$mode" in
    ros|gazebo|model|controls|go2) ;;
    *)
        printf 'Usage: check_simulation.sh {ros|gazebo|model|controls|go2}\n' >&2
        exit 2
        ;;
esac
image="embodied-firewall/simulation:gazebo"
if [[ "$mode" == ros ]]; then
    image="embodied-firewall/simulation:ros"
fi
go2=()
if [[ "$mode" == go2 ]]; then
    python3 "$root/simulation/models/fetch_go2.py"
    go2=(--mount "type=bind,source=$root/.run/go2-assets,target=/go2-assets,readonly")
fi
docker image inspect "$image" --format 'Acceptance image: {{.Id}}'
docker run --rm --network none \
    --env ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST \
    --env PYTHONUNBUFFERED=1 \
    --mount "type=bind,source=$root/harness/acceptance/simulation_smoke.py,target=/probe.py,readonly" \
    --mount "type=bind,source=$root/simulation/worlds/empty.sdf,target=/empty.sdf,readonly" \
    --mount "type=bind,source=$root/simulation/worlds/quadruped.sdf,target=/quadruped.sdf,readonly" \
    --mount "type=bind,source=$root/simulation/ros2_ws/sim_control.py,target=/sim_control.py,readonly" \
    --mount "type=bind,source=$root/simulation/ros2_ws/bridge.yaml,target=/bridge.yaml,readonly" \
    --mount "type=bind,source=$root/simulation/models,target=/go2-model,readonly" \
    --env PYTHONPATH=/go2-model "${go2[@]}" \
    "$image" python3 /probe.py "$mode"
