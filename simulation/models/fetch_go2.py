"""Download and verify the pinned Unitree Go2 URDF and seven COLLADA meshes."""

import hashlib
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

REVISION = "de7f712acbe0b9dde77ca4e1c35183396c2a9b82"
UPSTREAM = f"https://raw.githubusercontent.com/unitreerobotics/unitree_ros/{REVISION}/"
DESTINATION = Path(__file__).resolve().parents[2] / ".run/go2-assets"
CHECKSUMS = {
    "LICENSE": "84aac59fd3246e3ddc49d1387644e8fcf43b0def4f0b9fe687f372e90446df2d",
    "urdf/go2_description.urdf": "7d19fe48e2e689ee1a032ab99f2a4a8b671d87e73de48d3e65811682a5b48b9e",
    "dae/base.dae": "e52bebbb5c7ff1f6aedee620c9b5b349f6e965360ecc63a9bb743eeff2d0be64",
    "dae/calf.dae": "29872fa1a435b92bc2b395fdfa7f0aee26101db3c494681896bd4ef24ee7883c",
    "dae/calf_mirror.dae": "79c66be7ed06760bd5001c067a1fb0ac517f639d8b1a5f89be471903b3f359e1",
    "dae/foot.dae": "ffbd95fd641866ce9bd277aa249b92dafc9148d70131fa2c52709a35ce5b710b",
    "dae/hip.dae": "8735e10617afe252cef0844c1d139d15bc6d4c653660d742fea9fe05c2704d8f",
    "dae/thigh.dae": "a622381ae308897ff143b8bbf02f075457c342b22984205040424a5a983246fa",
    "dae/thigh_mirror.dae": "c7bae0b0565c2aa4b7cc15a538d795e9153e0f10c821cc18429e92693172bdc6",
}


def matches(path, expected):
    return path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == expected


def fetch(relative):
    path = DESTINATION / relative
    expected = CHECKSUMS[relative]
    if matches(path, expected):
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    upstream = relative if relative == "LICENSE" else f"robots/go2_description/{relative}"
    with tempfile.TemporaryDirectory(dir=path.parent) as temp:
        candidate = Path(temp) / path.name
        subprocess.run([
            "curl", "--fail", "--silent", "--show-error", "--location",
            "--retry", "2", "--max-time", "45", "-o", str(candidate), UPSTREAM + upstream,
        ], check=True)
        if not matches(candidate, expected):
            raise RuntimeError(f"checksum mismatch: {relative}")
        candidate.replace(path)


def main():
    with ThreadPoolExecutor(max_workers=4) as pool:
        for _ in pool.map(fetch, CHECKSUMS):
            pass
    print(f"Verified official Unitree Go2 assets at {REVISION}: {DESTINATION}")


if __name__ == "__main__":
    main()
