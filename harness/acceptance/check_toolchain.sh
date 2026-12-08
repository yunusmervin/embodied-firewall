#!/usr/bin/env bash
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
env_dir="$root/.venv"

git --version
cc --version | sed -n '1p'
make --version | sed -n '1p'
"$env_dir/bin/cmake" --version | sed -n '1p'
"$env_dir/bin/python" --version
"$env_dir/bin/python" -m pytest --version

work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
cat > "$work/CMakeLists.txt" <<'CMAKE'
cmake_minimum_required(VERSION 3.18)
project(efw_toolchain_smoke LANGUAGES C)
add_executable(efw_smoke main.c)
CMAKE
cat > "$work/main.c" <<'C'
#include <stdio.h>

int main(void) {
    puts("CMake-built smoke program OK");
    return 0;
}
C
"$env_dir/bin/cmake" -S "$work" -B "$work/build"
"$env_dir/bin/cmake" --build "$work/build"
"$work/build/efw_smoke"
cd "$root"
"$env_dir/bin/python" -m pytest tests/unit
