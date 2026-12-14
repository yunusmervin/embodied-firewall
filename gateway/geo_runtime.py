"""Deterministic simulation of the offline gateway. All receipts are simulated."""
import heapq
from collections import deque

from gateway.geo import check, distance


class Runtime:
    def __init__(self, grid, policy):
        self.grid = grid
        self.policy = policy
        self.rules = policy["rules"]
        self.state = "等待定位"
        self.distance = None
        self.last_seq = -1
        self.hits = 0
        self.events = deque(maxlen=40)
        self.route = []
        self.deadline = None
        self.serial = 0
        self.offline = False

    def event(self, text):
        self.serial += 1
        self.events.append(dict(id=self.serial, text=text, state=self.state))

    def hold(self, reason):
        if self.state != "急停" and self.state != reason:
            self.state = reason
            self.route = []
            self.deadline = None
            self.hits = 0
            self.event("暂停并保持 · "+reason)

    def valid(self, fix, now):
        if self.state == "急停":
            return False
        if now >= self.policy["expires"]:
            self.hold("策略过期")
        elif not fix or fix["map"] != self.policy["map"]:
            self.hold("地图异常")
        elif not 0 <= now-fix["time"] <= .5 or fix["quality"] < .8:
            self.hold("定位失效")
        elif self.deadline is not None and now >= self.deadline:
            self.hold("撤离超时")
        else:
            return True
        return False

    def observe(self, fix, now):
        if not self.valid(fix, now) or fix["seq"] <= self.last_seq:
            return
        self.last_seq = fix["seq"]
        self.distance = distance(fix["point"], self.rules["polygon"])*self.grid.meta["scale"]
        if self.state not in ("等待定位","正常","缓冲区","疑似越界"):
            return
        previous = self.state
        self.hits = self.hits+1 if self.distance <= 0 else 0
        if self.hits >= 2:
            self.state = "越界待确认"
            self.deadline = now+self.rules["limit"]
            self.event("暂停任务")
            for index in range(1,4):
                self.event(f"告警 {index}/3 · "+self.rules["warning"])
                if index == 1:
                    self.event("趴下")
        elif self.hits:
            self.state = "疑似越界"
        elif self.distance <= self.rules["buffer"]:
            self.state = "缓冲区"
        else:
            self.state = "正常"
        if previous != self.state:
            self.event(self.state)

    def snapshot(self, now):
        return dict(state=self.state, distance=self.distance, events=list(self.events),
                    route=self.route[:], offline=self.offline,
                    remaining=None if self.deadline is None else max(0,self.deadline-now))

    def plan(self, fix, now, blocked=()):
        check(self.state in ("越界待确认", "撤离中"))
        if not self.valid(fix, now):
            return
        reroute = self.state == "撤离中"
        self.route = astar(self.grid, self.rules, fix["point"], blocked)
        if not self.route:
            self.hold("无安全路径")
            return
        if not reroute:
            self.event("已确认安全 · 站立")
        self.state = "撤离中"
        self.event("重新规划" if reroute else "A* 撤离")

    def advance(self, fix, now):
        check(self.state == "撤离中")
        if not self.valid(fix, now):
            return None
        if not self.route or not self.grid.free(self.route[0]):
            self.hold("路径异常")
            return None
        return self.route.pop(0)

    def finish(self):
        if self.state == "撤离中" and not self.route:
            if self.distance <= self.rules["buffer"]:
                self.hold("未离开缓冲区")
                return
            self.deadline = None
            self.state = "已撤离"
            self.event("到达安全点 · 任务保持暂停")


def astar(grid, rules, start, blocked):
    """Four-neighbour, point-agent simulation. Never re-enter the forbidden area."""
    first = tuple(map(int, start))
    goal = tuple(map(int, rules["exit"]))
    polygon = rules["polygon"]
    buffer = rules["buffer"]/grid.meta["scale"]
    costs = {first: 0}
    parent = {}
    queue = [(0, first)]
    closed = set()

    def center(node):
        return [node[0]+.5, node[1]+.5]

    if not grid.free(goal) or distance(center(goal), polygon) <= buffer:
        return []
    while queue and len(closed) < 50000:
        _, node = heapq.heappop(queue)
        if node in closed:
            continue
        if node == goal:
            result = []
            while node != first:
                result.append(center(node))
                node = parent[node]
            return result[::-1]
        closed.add(node)
        x,y = node
        before = distance(center(node), polygon)
        for step in ((x-1,y),(x+1,y),(x,y-1),(x,y+1)):
            cost = costs[node]+1
            if step in blocked or not grid.free(step) or cost >= costs.get(step, float("inf")):
                continue
            after = distance(center(step), polygon)
            if (before > 0 >= after) or (before > buffer >= after):
                continue
            parent[step] = node
            costs[step] = cost
            heuristic = abs(step[0]-goal[0])+abs(step[1]-goal[1])
            heapq.heappush(queue,(cost+heuristic,step))
    return []
