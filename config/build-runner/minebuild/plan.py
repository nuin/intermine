import hashlib
import json
import re
from pathlib import Path

from .files import encoded, inventory

NAME = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,79}\Z")


def name(value):
    if not isinstance(value, str) or not NAME.fullmatch(value) or ".." in value:
        raise ValueError("Invalid name: " + repr(value))
    return value


def command(value):
    if not isinstance(value, list) or not value:
        raise ValueError("Command must be a nonempty argument array")
    if any(not isinstance(arg, str) or not arg or "\0" in arg for arg in value):
        raise ValueError("Invalid command argument")


class Plan:
    def __init__(self, value):
        self.value = value
        self.validate()

    @classmethod
    def load(cls, path):
        return cls(json.loads(Path(path).read_text()))

    @property
    def stages(self):
        return self.value["stages"]

    def validate(self):
        if self.value["version"] != 1:
            raise ValueError("Unsupported plan version")
        if "gradle_properties" in self.value:
            from .gradle import validate_policy

            policy = self.value["gradle_properties"]
            validate_policy(policy)
            if policy["target"] != self.value["target"]:
                raise ValueError("Gradle target must match the owned database cluster")
        target = self.value["target"]
        if target["host"] not in ("127.0.0.1", "localhost", "database"):
            raise ValueError("Only a local dedicated build cluster is supported")
        if not isinstance(target["port"], int) or not 1 <= target["port"] <= 65535:
            raise ValueError("Invalid PostgreSQL port")
        name(target["user"])
        if set(target) != {"host", "port", "user"}:
            raise ValueError(
                "Target accepts host, port and user; use PGPASSFILE for secrets"
            )
        aliases = self.value["databases"]
        if not aliases or len(set(aliases)) != len(aliases):
            raise ValueError("Database aliases must be nonempty and unique")
        for alias in aliases:
            name(alias)
            if len(alias) > 16:
                raise ValueError("Database alias is too long")
        seen = set()
        if not self.stages:
            raise ValueError("Plan has no stages")
        for stage in self.stages:
            key = name(stage["name"])
            if key in seen:
                raise ValueError("Duplicate stage: " + key)
            seen.add(key)
            timeout = stage.get("timeout_seconds", 28800)
            if (
                not isinstance(timeout, int)
                or isinstance(timeout, bool)
                or timeout <= 0
            ):
                raise ValueError("Stage timeout must be a positive integer")
            command(stage["command"])
            for validator in stage.get("validators", []):
                command(validator)
            if stage["effect"] not in ("database", "files"):
                raise ValueError("Undeclared/unsupported side effect: " + key)
            if stage.get("live", False) and stage["effect"] != "database":
                raise ValueError("Live extraction must declare database writes")
        for path in self.value["inputs"]:
            if not Path(path).is_absolute():
                raise ValueError("Input paths must be absolute")
        storage = self.value["storage"]
        for field in ("reserve_bytes", "budget_bytes"):
            if not isinstance(storage[field], int) or storage[field] <= 0:
                raise ValueError("Storage limits must be positive integer bytes")

    def fingerprint(self):
        semantic = {key: value for key, value in self.value.items() if key != "storage"}
        payload = {"plan": semantic, "inputs": inventory(self.value["inputs"])}
        return hashlib.sha256(encoded(payload)).hexdigest()
