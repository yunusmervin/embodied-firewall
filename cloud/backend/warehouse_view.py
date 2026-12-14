"""Read-only fence overlay for the Go2 Gazebo warehouse, in odometry metres."""
from collections import deque
import math
import sqlite3
import logging

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from gateway.geo import Grid, authenticate_policy, distance, issue


class WarehouseView:
    # Rectangle around the six storage bays in simulation/models/go2_world.py.
    boundary = [[-3.95, 1.45], [5.65, 1.45], [5.65, 2.65], [-3.95, 2.65]]

    def __init__(self, authority, now):
        # Rasterize the warehouse walls, storage bays and pallet at 10 cm/cell.
        def shade(x, y):
            if abs(x-5.8) < .07 or abs(y-5.8) < .07:
                return 0
            if 1.715 <= y <= 2.365 and any(abs(x-(-3+i*1.55)) < .725 for i in range(6)):
                return 0
            if 2.84 <= x <= 3.28 and -2.08 <= y <= -1.44:
                return 0
            return 255

        pixels = bytes(shade((col-69.5)/10, (69.5-row)/10)
                       for row in range(140) for col in range(140))
        self.grid = Grid.parse(b"P5\n140 140\n255\n" + pixels, 1,
                               frame="go2_warehouse", scale=.1, x=-7, y=-7)
        rules = dict(polygon=[self.grid.transform(p, inverse=True) for p in self.boundary],
                     exit=[70,70], buffer=.3, limit=120, warning="货架区")
        self.signed = issue(authority, self.grid, rules, 1, now)
        self.public = authority.public_key()
        self.track = deque(maxlen=250)
        self.last = None

    def read(self, position, stamp, now):
        policy = authenticate_policy(self.public, self.grid, self.signed, 0, now)
        rules = policy["rules"]
        result = dict(boundary=[self.grid.transform(point) for point in rules["polygon"]],
                      frame=self.grid.meta["frame"], map_version=self.grid.meta["version"],
                      buffer=rules["buffer"], version=policy["version"],
                      position=None, distance=None, status="等待定位", track=[])
        if not position or stamp is None or not 0 <= now-stamp <= .5:
            self.track.clear()
            self.last = None
            return result
        point = [position.get(axis) for axis in ("x", "y")]
        if not all(type(x) in (int,float) and math.isfinite(x) and -7 <= x < 7 for x in point):
            result["status"] = "定位超出地图"
            self.track.clear()
            return result
        if self.last is not None and stamp-self.last > 2:
            self.track.clear()
        self.last = stamp
        if not self.track or math.dist(point, self.track[-1]) > .005:
            self.track.append(point)
        gap = distance(self.grid.transform(point, inverse=True), rules["polygon"])*self.grid.meta["scale"]
        status = "禁区内" if gap <= 0 else "缓冲区" if gap <= rules["buffer"] else "安全区内"
        return dict(result, status=status, position=point, distance=gap, track=list(self.track))


class WarehouseMonitor:
    """Observe each received state once, independently of browser polling."""

    def __init__(self, record, now):
        self.record = record
        self.authority = Ed25519PrivateKey.generate()
        self.view = WarehouseView(self.authority, now)
        self.clear()

    def clear(self):
        self.view.track.clear()
        self.view.last = None
        self.last = None
        self.value = None
        self.zone = None

    def observe(self, position, now):
        try:
            if now >= self.view.signed["document"]["expires"]:
                self.view = WarehouseView(self.authority, now)
                self.clear()
            value = self.view.read(position, now, now)
            self.last, self.value = now, value
            if value["status"] != self.zone:
                self.record("warehouse_zone", device_id="go2-sim", action=value["status"],
                            version=value["version"], mode="simulation")
                self.zone = value["status"]
        except (ValueError, sqlite3.Error):
            self.clear()
            logging.getLogger(__name__).warning("warehouse observation unavailable")

    def snapshot(self, now):
        if self.last is None or not 0 <= now-self.last <= .5:
            return None
        return dict(self.value, received_at=self.last)
