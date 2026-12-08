#!/usr/bin/env bash
set -euo pipefail
sim=$1
frames=$2
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)

docker exec "$sim" bash -c 'source /opt/ros/lyrical/setup.bash; exec python3 /simulation/gui/telemetry_stream.py' |
docker run --rm --init -i --name "${sim}-rviz-stream" --network none \
    --user "$(id -u):$(id -g)" --env HOME=/tmp --env QT_QPA_PLATFORM=xcb \
    --env QT_X11_NO_MITSHM=1 --env LIBGL_ALWAYS_SOFTWARE=1 \
    --env ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST --env PYTHONUNBUFFERED=1 \
    --mount "type=bind,source=$root/simulation,target=/simulation,readonly" \
    --mount "type=bind,source=$root/.run/go2-assets,target=/go2-assets,readonly" \
    --mount "type=bind,source=$frames,target=/frames" \
    embodied-firewall/rviz-stream:local \
    xvfb-run -a -s '-screen 0 1360x860x24 -nolisten tcp' \
    bash -c '
      ffmpeg -y -nostdin -loglevel error -f x11grab -draw_mouse 0 -framerate 8 \
        -video_size 864x690 -i "${DISPLAY}+447,105" -vf scale=800:-2 \
        -threads 1 -q:v 5 -f image2 -update 1 -atomic_writing 1 /frames/rviz.jpg &
      capture=$!
      trap "kill $capture 2>/dev/null || true" EXIT
      python3 /simulation/gui/attach_view.py
    '
