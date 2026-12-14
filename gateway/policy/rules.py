"""Versioned, default-deny command policy for the gateway."""

import hashlib
import json
import math
import os
import tempfile
import sqlite3
from pathlib import Path
from threading import Lock

from protocols.go2_onboard import FORBIDDEN_ACTIONS, MOTION_ACTIONS, MOTION_CHECKS
from protocols.efw import fields, number, unique_fields, valid_id


class Policies:
    def __init__(self, path, registry=None):
        self.path = Path(path)
        self.registry = registry
        self.version = 0
        self.rules = {}
        self.lock = Lock()

    @staticmethod
    def parse(data):
        config = json.loads(data, object_pairs_hook=unique_fields)
        if not fields(config, ("version", "rules")) or type(config["version"]) is not int or not 1 <= config["version"] < (1 << 53):
            raise ValueError("invalid policy version")
        rules = {}
        if not isinstance(config["rules"], list):
            raise ValueError("policy rules must be a list")
        for rule in config["rules"]:
            if not fields(rule, ("role", "subject", "target", "commands", "max_speed", "max_yaw", "max_duration_ms")):
                raise ValueError("invalid policy rule")
            role, subject, target = (rule[key] for key in ("role", "subject", "target"))
            commands = rule["commands"]
            if not (role in ("cloud", "local") and valid_id(subject) and valid_id(target)
                    and isinstance(commands, list) and all(c in ("stand", "crouch", "stop", "status", "move", "resume_motion", *FORBIDDEN_ACTIONS, *MOTION_CHECKS, *MOTION_ACTIONS) for c in commands)
                    and number(rule["max_speed"], .5) and rule["max_speed"] >= 0
                    and number(rule["max_yaw"], 1.) and rule["max_yaw"] >= 0
                    and type(rule["max_duration_ms"]) is int and 0 <= rule["max_duration_ms"] <= 2000):
                raise ValueError("invalid policy limits")
            key = role, subject, target
            if key in rules:
                raise ValueError("duplicate policy subject and target")
            rules[key] = rule
        return config["version"], rules

    def activate(self, version, rules):
        if version < self.version or (version == self.version and rules != self.rules):
            raise ValueError("policy version rollback or reuse")
        if self.registry is not None and version != self.version:
            canonical = json.dumps(sorted(rules.items()), separators=(",", ":"), sort_keys=True).encode()
            if not self.registry.accept_policy(version, hashlib.sha256(canonical).hexdigest()):
                raise ValueError("persisted policy version rollback or reuse")
        self.version, self.rules = version, rules

    def refresh(self):
        with self.path.open("rb") as stream:
            data = stream.read(16_385)
        if len(data) > 16_384:
            raise ValueError("policy too large")
        self.activate(*self.parse(data))
        return self.version

    def install(self, payload):
        data = json.dumps(payload, separators=(",", ":"), allow_nan=False).encode()
        if len(data) > 6000:
            raise ValueError("policy too large")
        version, rules = self.parse(data)
        with self.lock:
            path = None
            try:
                with tempfile.NamedTemporaryFile(dir=self.path.parent, delete=False) as stream:
                    path = Path(stream.name)
                    stream.write(data)
                    stream.flush()
                    os.fsync(stream.fileno())
                self.activate(version, rules)
                os.replace(path, self.path)
            finally:
                if path is not None:
                    path.unlink(missing_ok=True)
        return version

    def authorize(self, role, subject, frame):
        with self.lock:
            try:
                version = self.refresh()
            except (OSError, ValueError, RecursionError, sqlite3.Error):
                return False, self.version
            rule = self.rules.get((role, subject, frame.device_id))
            action = frame.payload["action"]
            if rule is None or action not in rule["commands"]:
                return False, version
            if action != "move":
                return True, version
            return (
                math.hypot(frame.payload["x"], frame.payload["y"]) <= rule["max_speed"]
                and abs(frame.payload["yaw"]) <= rule["max_yaw"]
                and frame.payload["duration_ms"] <= rule["max_duration_ms"],
                version,
            )
