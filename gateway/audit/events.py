"""Structured security events without private key material or payload bodies."""

import json
import logging
from datetime import datetime, timezone

LOG = logging.getLogger("efw.audit")


def event(name, **fields):
    record = {"ts": datetime.now(timezone.utc).isoformat(), "event": name, **fields}
    LOG.info(json.dumps(record, separators=(",", ":"), allow_nan=False))
