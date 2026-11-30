"""Capture local PostgreSQL counters around a bounded biological API workload."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

from local_env import read_settings

ROOT = Path(__file__).resolve().parents[2]
STATE = ROOT / "intermine/build/yeastmine-test"
REFERENCE = Path(__file__).with_name("snapshot-reference.json")


def require_snapshot(digest):
    reference = json.loads(REFERENCE.read_text())
    if digest != reference["archiveSha256"]:
        raise ValueError(
            "Unsupported snapshot; this fixture requires the verified October rc4 archive"
        )
    return reference


def local_environment(password):
    environment = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("PG") and key != "INTERMINE_BENCHMARK_TOKEN"
    }
    environment.update(
        {
            "PGHOST": "127.0.0.1",
            "PGPORT": "55496",
            "PGUSER": "testmine",
            "PGPASSWORD": password,
            "PGDATABASE": "yeastmine_test",
            "PGSSLMODE": "disable",
        }
    )
    return environment


def validate_reference(report, reference):
    expected = {
        query["id"]: (query["rowCount"], query["sha256"])
        for query in reference["queries"]
    }
    observed = {
        query["id"]: (query["rowCount"], query["sha256"]) for query in report["queries"]
    }
    if (
        report["mine"]["modelSha256"] != reference["modelSha256"]
        or observed != expected
    ):
        raise ValueError("Query results differ from the verified snapshot reference")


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
    reference = require_snapshot(snapshot_source["sha256"])
    workload["dataset"] = (
        snapshot_source["archive"] + "; SHA-256 " + snapshot_source["sha256"]
    )
    (output / "workload.json").write_text(json.dumps(workload, indent=2) + "\n")
    environment = local_environment(read_settings(STATE)["TESTMINE_DB_PASSWORD"])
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
        str(output / "api-unverified.json"),
    ]
    if baseline:
        command.extend(["--baseline", str(baseline.resolve())])
    subprocess.run(command, env=environment, check=True)
    report = json.loads((output / "api-unverified.json").read_text())
    validate_reference(report, reference)
    report["snapshotReferenceVerified"] = True
    with (output / "api.json").open("x") as verified:
        json.dump(report, verified, indent=2)
        verified.write("\n")
    (output / "api.json").chmod(0o600)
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
        env=environment,
    )
