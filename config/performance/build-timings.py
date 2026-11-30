"""Rank completed project_build action timings without executing a build."""

import argparse
import hashlib
import json
import re
from pathlib import Path


def parse_actions(log):
    actions = []
    seen = set()
    for name, seconds in re.findall(
        r"^action (\S+) took (\d+) seconds$", log, re.MULTILINE
    ):
        if name in seen:
            raise ValueError(f"Duplicate action {name}: use a single completed run")
        seen.add(name)
        actions.append({"name": name, "seconds": int(seconds)})
    totals = re.findall(r"^total\s+(\d+)\s*$", log, re.MULTILINE)
    if not actions or len(totals) != 1:
        raise ValueError("Expected one completed project_build timing summary")
    total = int(totals[0])
    if total <= 0 or sum(action["seconds"] for action in actions) != total:
        raise ValueError("Action durations do not match the reported total")
    for action in actions:
        action["sharePercent"] = round(100 * action["seconds"] / total, 2)
    return {
        "totalSeconds": total,
        "actions": sorted(actions, key=lambda action: action["seconds"], reverse=True),
    }


def read_log(path):
    content = path.read_bytes()
    return {
        "run": path.parent.name,
        "file": path.name,
        "sha256": hashlib.sha256(content).hexdigest(),
        **parse_actions(content.decode("utf-8")),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("logs", type=Path, nargs="+")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = {"schemaVersion": 1, "runs": [read_log(path) for path in args.logs]}
    with args.output.open("x") as output:
        args.output.chmod(0o600)
        json.dump(report, output, indent=2)
        output.write("\n")


if __name__ == "__main__":
    main()
