"""Consume the forwarded Jetson MJPEG stream and publish the latest JPEG atomically."""

import argparse
import os
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

MAX_FRAME = 2_000_000
START, END = b"\xff\xd8", b"\xff\xd9"


def jpeg_frames(stream):
    buffer = bytearray()
    while True:
        chunk = stream.read1(16384)
        if not chunk:
            return
        buffer.extend(chunk)
        while buffer:
            start = buffer.find(START)
            if start < 0:
                del buffer[:-1]
                break
            if start:
                del buffer[:start]
            end = buffer.find(END, len(START))
            if end < 0:
                if len(buffer) > MAX_FRAME:
                    del buffer[:-1]
                break
            size = end + len(END)
            if size <= MAX_FRAME:
                yield bytes(buffer[:size])
            del buffer[:size]


def write_frame(path, frame):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        staging = Path(stream.name)
        try:
            stream.write(frame)
            stream.close()
            os.replace(staging, path)
        finally:
            if staging.exists():
                staging.unlink()


def consume(url, output, *, once=False):
    parts = urlsplit(url)
    if parts.scheme != "http" or parts.hostname not in ("127.0.0.1", "::1") or parts.username:
        raise ValueError("expected the local SSH camera forward")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    while True:
        try:
            with opener.open(url, timeout=3) as response:
                if urlsplit(response.url).netloc != parts.netloc:
                    raise ValueError("unexpected camera redirect")
                if response.headers.get_content_type() != "multipart/x-mixed-replace":
                    raise ValueError("expected a multipart JPEG stream")
                for frame in jpeg_frames(response):
                    write_frame(output, frame)
                    if once:
                        return
            if once:
                raise EOFError("camera stream provided no frame")
        except (OSError, urllib.error.URLError):
            if once:
                raise
        time.sleep(1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    consume(args.url, args.output, once=args.once)


if __name__ == "__main__":
    main()
