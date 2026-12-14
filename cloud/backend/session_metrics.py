"""Business frames observed at the authenticated cloud end of a gateway session."""
from collections import Counter
import time


class SessionMetrics:
    def __init__(self):
        self.counts = Counter()
        self.updated = {}
        self.last_reply_ms = None

    def observe(self, kind):
        self.counts[kind] += 1
        self.updated[kind] = time.time()

    def snapshot(self, link):
        session = link.writer.get_extra_info("ssl_object") if link else None
        if not session or session.version() != "TLSv1.3":
            return None
        cipher = session.cipher()
        return dict(cipher=cipher[0] if cipher else None, frames=dict(self.counts),
                    updated=dict(self.updated), last_reply_ms=self.last_reply_ms)
