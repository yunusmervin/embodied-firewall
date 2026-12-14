"""Local occupancy grid, authenticated fixes and signed exclusion policies."""
import hashlib
import json
import math
import re
from dataclasses import dataclass

from cryptography.exceptions import InvalidSignature


def check(condition, message="参数无效"):
    if not condition:
        raise ValueError(message)


def number(value, low, high):
    check(type(value) in (int, float) and low <= value <= high)
    return value


def canonical(doc):
    return json.dumps(doc, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()


def verify(public, doc, signature):
    try:
        public.verify(signature, canonical(doc))
    except (InvalidSignature, TypeError, ValueError) as error:
        raise ValueError("签名无效") from error


@dataclass
class Grid:
    pixels: bytes
    meta: dict

    @classmethod
    def parse(cls, pgm, version, frame="map", scale=0.1, x=0, y=0, angle=0):
        check(isinstance(frame, str) and re.fullmatch(r"[\w/-]{1,48}", frame))
        number(scale, .001, 100)
        number(x, -1e6, 1e6)
        number(y, -1e6, 1e6)
        number(angle, -360, 360)
        header = re.match(rb"P5(?:\s+|#[^\n]*\n)", pgm)
        check(header, "需要 P5 格式 PGM")
        pos = header.end()
        values = []
        for _ in range(3):
            while True:
                gap = re.compile(rb"\s+|#[^\n]*\n").match(pgm, pos)
                if not gap:
                    break
                pos = gap.end()
            token = re.compile(rb"(\d{1,5})(?:\r\n|\s)").match(pgm, pos)
            check(token, "PGM 头无效")
            values.append(int(token[1]))
            pos = token.end()
        w, h, maximum = values
        pixels = pgm[pos:]
        check(2 <= w <= 2048 and 2 <= h <= 2048 and maximum == 255
              and len(pixels) == w*h, "尺寸或灰度无效")
        meta = dict(w=w, h=h, version=version, frame=frame, scale=scale, x=x, y=y, angle=angle)
        meta["hash"] = hashlib.sha256(canonical(meta) + pixels).hexdigest()
        return cls(pixels, meta)

    def transform(self, point, inverse=False):
        m = self.meta
        a = math.radians(m["angle"])
        c, s, r = math.cos(a), math.sin(a), m["scale"]
        x, y = point
        if inverse:
            x, y = x-m["x"], y-m["y"]
            return [(x*c+y*s)/r, m["h"]-(-x*s+y*c)/r]
        y = m["h"]-y
        return [m["x"]+r*(x*c-y*s), m["y"]+r*(x*s+y*c)]

    def point(self, p):
        check(isinstance(p, list) and len(p) == 2)
        for v, axis in zip(p, ("w", "h")):
            number(v, 0, self.meta[axis]-1e-6)
        return p

    def free(self, p):
        x, y = p
        w, h = self.meta["w"], self.meta["h"]
        return 0 <= x < w and 0 <= y < h and self.pixels[int(y)*w+int(x)] >= 250


class FixReceiver:
    def __init__(self, grid, public):
        self.grid, self.public, self.seq = grid, public, -1

    def receive(self, fix, signature, now):
        verify(self.public, fix, signature)
        check(fix["map"] == self.grid.meta and type(fix["seq"]) is int and fix["seq"] > self.seq,
              "地图不匹配或定位重复")
        number(fix["time"], now-.5, now)
        number(fix["quality"], .8, 1)
        number(fix["yaw"], -180, 180)
        p = self.grid.point(fix["point"])
        check(self.grid.free(p), "位置不可通行")
        self.seq = fix["seq"]
        return self.grid.transform(p)


def edges(points):
    return zip(points, points[1:] + points[:1])


def cross(a, b, c):
    return (b[0]-a[0])*(c[1]-a[1]) - (b[1]-a[1])*(c[0]-a[0])


def intersects(a, b, c, d):
    for axis in (0, 1):
        if max(min(a[axis], b[axis]), min(c[axis], d[axis])) > min(
                max(a[axis], b[axis]), max(c[axis], d[axis])):
            return False
    return cross(a,b,c)*cross(a,b,d) <= 0 and cross(c,d,a)*cross(c,d,b) <= 0


def distance(point, polygon):
    """Signed pixel distance, negative inside the exclusion polygon."""
    x, y = point
    best = math.inf
    inside = False
    for (ax, ay), (bx, by) in edges(polygon):
        dx, dy = bx-ax, by-ay
        t = min(1, max(0, ((x-ax)*dx+(y-ay)*dy)/(dx*dx+dy*dy)))
        best = min(best, math.hypot(x-ax-t*dx, y-ay-t*dy))
        if (ay > y) != (by > y) and x < ax + dx*(y-ay)/dy:
            inside = not inside
    return -best if inside else best


def validate_draft(grid, draft):
    check(isinstance(draft, dict) and set(draft) == {"polygon","exit","buffer","limit","warning"})
    points = draft["polygon"]
    check(isinstance(points, list) and 3 <= len(points) <= 64)
    for i,p in enumerate(points):
        grid.point(p)
        check(abs(cross(points[i-2],points[i-1],p)) > 1e-8, "重复或共线顶点")
    for i,(a,b) in enumerate(edges(points)):
        for j,(c,d) in enumerate(edges(points)):
            if j > i+1 and (i,j) != (0,len(points)-1):
                check(not intersects(a,b,c,d), "围栏自交")
    number(draft["buffer"], 0, 100)
    number(draft["limit"], 1, 120)
    text = draft["warning"]
    check(isinstance(text,str) and text.strip() and text.isprintable() and len(text)<=80)
    goal = grid.point(draft["exit"])
    check(grid.free(goal) and distance(goal,points)*grid.meta["scale"] > draft["buffer"],
          "撤离点应在缓冲区外的通行区域")


def issue(authority, grid, draft, version, now):
    validate_draft(grid, draft)
    doc = dict(map=grid.meta, rules=draft, version=version, issued=now, expires=now+86400,
               target="lab-robot", coordinates="pixel-top-left")
    return dict(document=doc, signature=authority.sign(canonical(doc)).hex())


def authenticate_policy(public, grid, signed, minimum, now):
    doc = signed["document"]
    verify(public, doc, bytes.fromhex(signed["signature"]))
    check(doc["map"] == grid.meta and doc["target"] == "lab-robot"
          and doc["coordinates"] == "pixel-top-left")
    check(type(doc["version"]) is int and doc["version"] > minimum, "旧策略版本")
    check(doc["issued"] <= now < doc["expires"], "策略过期")
    validate_draft(grid, doc["rules"])
    return doc
