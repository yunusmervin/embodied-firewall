"""Import sanitized test records via the local WSL security-event-hub. No probes."""

import argparse
import json
from pathlib import Path
import stat
import sys
from urllib.error import URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from cloud.backend.demo_hub import MAX_BODY, validate_report
from protocols.efw import unique_fields


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def send(port, token_file, report, mode="history"):
    permissions = token_file.stat().st_mode
    if not stat.S_ISREG(permissions) or permissions & 0o077:
        raise ValueError("private reporter credential file required")
    token = token_file.read_text().strip()
    if not token or not token.isascii() or not token.isprintable():
        raise ValueError("invalid credential file")
    opener = build_opener(ProxyHandler({}), NoRedirect())
    with report.open("rb") as stream:
        while raw := stream.readline(MAX_BODY + 1):
            if len(raw) > MAX_BODY:
                raise ValueError("record too large")
            event = json.loads(raw.decode("utf8"), object_pairs_hook=unique_fields)
            validate_report(event)
            if event["data_mode"] != mode:
                raise ValueError("source mode mismatch")
            req = Request(f"http://127.0.0.1:{port}/api/demo/report", raw,
                          {"Content-Type": "application/json", "Authorization": "Bearer " + token})
            with opener.open(req, timeout=5) as response:
                saved = json.load(response)
                print(saved["demo_run_id"], saved["event_id"], saved["data_mode"])


def main():
    parser = argparse.ArgumentParser(prog="test-reporter", description=__doc__)
    parser.add_argument("--port", required=True, type=int)
    parser.add_argument("--token-file", required=True, type=Path)
    parser.add_argument("--mode", choices=("history", "replay", "live"), default="history")
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    try:
        send(args.port, args.token_file, args.report, args.mode)
    except (ValueError, OSError, URLError, RecursionError, OverflowError):
        print("Report rejected or hub unavailable. Check record, mode and credentials.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
