#!/usr/bin/env bash
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
if [[ $# != 1 || $1 != efw-hil-* ]]; then
    printf 'Usage: %s efw-hil-CONTAINER\n' "$0" >&2
    exit 2
fi
sim=$1
if [[ $(docker inspect -f '{{.State.Running}}' "$sim") != true ]]; then
    printf 'The live Dashboard simulation is unavailable.\n' >&2
    exit 1
fi
wslg=/mnt/wslg/.X11-unix
docker exec "$sim" bash -c 'source /opt/ros/lyrical/setup.bash; exec python3 /simulation/gui/telemetry_stream.py' |
docker run --rm --init -i --name efw-dashboard-rviz --network none \
    --user "$(id -u):$(id -g)" --env HOME=/tmp --env DISPLAY=:0 --env QT_QPA_PLATFORM=xcb \
    --env QT_X11_NO_MITSHM=1 --env LIBGL_ALWAYS_SOFTWARE=1 \
    --env ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST --env PYTHONUNBUFFERED=1 \
    --mount "type=bind,source=$wslg,target=/tmp/.X11-unix,readonly" \
    --mount "type=bind,source=$root/simulation,target=/simulation,readonly" \
    --mount "type=bind,source=$root/.run/go2-assets,target=/go2-assets,readonly" \
    embodied-firewall/simulation:gazebo python3 /simulation/gui/attach_view.py
