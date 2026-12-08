#!/usr/bin/env bash
set -euo pipefail

if [[ ${1:-} == --help ]]; then
    printf 'Usage: simulation/gui/start.sh [--play] [--gazebo | --simple]\nOpen the RViz WSLg demo. Close the control panel to stop the container.\n'
    exit 0
fi
simple=false
for option in "$@"; do
    case "$option" in
        --simple) simple=true ;;
        --play|--gazebo) ;;
        *) printf 'Unknown option: %s\n' "$option" >&2; exit 2 ;;
    esac
done

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
wslg=/mnt/wslg/.X11-unix
if [[ ! -S "$wslg/X0" ]]; then
    printf 'WSLg X11 socket unavailable at %s/X0.\n' "$wslg" >&2
    exit 1
fi

assets=()
if [[ "$simple" == false ]]; then
    python3 "$root/simulation/models/fetch_go2.py"
    assets=(--mount "type=bind,source=$root/.run/go2-assets,target=/go2-assets,readonly")
fi

exec docker run --rm --init --detach --name efw-gazebo-demo --network none \
    --user "$(id -u):$(id -g)" --env HOME=/tmp \
    --env DISPLAY=:0 --env QT_QPA_PLATFORM=xcb --env QT_X11_NO_MITSHM=1 \
    --env LIBGL_ALWAYS_SOFTWARE=1 --env ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST \
    --env PYTHONUNBUFFERED=1 \
    --mount "type=bind,source=$wslg,target=/tmp/.X11-unix,readonly" \
    --mount "type=bind,source=$root/simulation,target=/simulation,readonly" \
    "${assets[@]}" embodied-firewall/simulation:gazebo python3 /simulation/gui/panel.py "$@"
