"""Capture local PostgreSQL counters around a bounded biological API workload."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STATE = ROOT / "intermine/build/yeastmine-test"


def run(label, baseline):
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", label):
        raise ValueError(
            "Use only letters, digits, underscores or hyphens in the label"
        )
    output = STATE / "evidence" / label
    output.mkdir(mode=0o700)
    workload = json.loads(
        (ROOT / "config/performance/workloads/yeastmine.json").read_text()
    )
    snapshot_source = json.loads((STATE / "evidence/restore.json").read_text())
    workload["dataset"] = (
        snapshot_source["archive"] + "; SHA-256 " + snapshot_source["sha256"]
    )
    (output / "workload.json").write_text(json.dumps(workload, indent=2) + "\n")
    env_file = dict(
        line.split("=", 1) for line in (STATE / ".env").read_text().splitlines()
    )
    environment = os.environ | {
        "PGHOST": "127.0.0.1",
        "PGPORT": "55496",
        "PGUSER": "testmine",
        "PGPASSWORD": env_file["TESTMINE_DB_PASSWORD"],
        "PGDATABASE": "yeastmine_test",
        "PGSSLMODE": "disable",
    }
    profiler = [sys.executable, str(ROOT / "config/performance/pg-profile.py")]
    snapshot = profiler + ["snapshot", "--database", "yeastmine_test", "--output"]
    subprocess.run(
        snapshot + [str(output / "before.json")], env=environment, check=True
    )
    command = [
        "node",
        str(ROOT / "config/performance/query-benchmark.cjs"),
        "--service",
        "http://127.0.0.1:8096/yeastmine/service",
        "--workload",
        str(output / "workload.json"),
        "--repeat",
        "5",
        "--timeout-ms",
        "60000",
        "--output",
        str(output / "api.json"),
    ]
    if baseline:
        command.extend(["--baseline", str(baseline.resolve())])
    subprocess.run(command, check=True)
    subprocess.run(snapshot + [str(output / "after.json")], env=environment, check=True)
    subprocess.run(
        profiler
        + [
            "compare",
            str(output / "before.json"),
            str(output / "after.json"),
            "--output",
            str(output / "sql-delta.json"),
        ],
        check=True,
    )
