"""Compare a real Gradle load interrupted after a committed batch with a control."""

import json
import signal
import subprocess
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from minebuild.files import atomic_write, encoded
from minebuild.journal import Journal
from minebuild.postgres import Postgres, identifier

RUNNER = Path(__file__).resolve().parents[2] / "mine-build.py"


def observe_batch(root, process, database, total):
    deadline = time.monotonic() + 1800
    while process.poll() is None:
        if time.monotonic() > deadline:
            raise TimeoutError("No committed partial load within the pilot time limit")
        if list((root / "attempts").glob("load-gff-*/process.json")):
            mapping = json.loads((root / "current/databases.json").read_text())
            count = int(
                database.sql("SELECT count(*) FROM intermineobject", mapping["mine"])
            )
            if 500000 <= count < total:
                with Journal(root / "journal.sqlite", readonly=True) as journal:
                    snapshot = journal.snapshot()
                if snapshot["completed"] != 2 or snapshot["state"] != "running":
                    raise AssertionError("Fault missed the running load stage")
                atomic_write(
                    root.with_suffix(".fault.json"),
                    encoded(
                        {
                            "observed_committed_objects": count,
                            "time": datetime.now(timezone.utc).isoformat(),
                            "journal_before_interrupt": snapshot,
                        }
                    ),
                )
                process.send_signal(signal.SIGTERM)
                process.wait(timeout=30)
                if process.returncode == 0:
                    raise AssertionError("Interrupted runner reported success")
                with Journal(root / "journal.sqlite", readonly=True) as journal:
                    if journal.snapshot()["completed"] != 2:
                        raise AssertionError("Partial load was marked complete")
                return count
        time.sleep(1)
    raise AssertionError("Load ended without observing a committed partial batch")


def run(plan, root, interrupt):
    value = json.loads(plan.read_text())
    database = Postgres(value["target"])
    log_path = root.with_suffix(".log")
    started = time.monotonic()
    partial = None
    with log_path.open("x") as log:
        with subprocess.Popen(
            [sys.executable, str(RUNNER), "start", "--plan", str(plan), str(root)],
            stdout=log,
            stderr=log,
        ) as process:
            try:
                if interrupt:
                    partial = observe_batch(
                        root,
                        process,
                        database,
                        value["gradle_properties"]["minimum_counts"]["intermineobject"],
                    )
                elif process.wait(timeout=1800) != 0:
                    raise AssertionError("Control failed; see " + str(log_path))
            finally:
                if process.poll() is None:
                    process.terminate()
                    process.wait(timeout=30)
        if interrupt:
            subprocess.run(
                [sys.executable, str(RUNNER), "resume", str(root)],
                stdout=log,
                stderr=log,
                check=True,
                timeout=1800,
            )
    result = summarize(root, database)
    result.update(
        elapsed_seconds=time.monotonic() - started, interrupted_at_objects=partial
    )
    if interrupt and result["attempt_counts"] != {
        "0": 1,
        "1": 1,
        "2": 1,
        "3": 2,
        "4": 1,
        "5": 1,
    }:
        raise AssertionError(
            "Recovery repeated completed stages or skipped the failed load"
        )
    atomic_write(root.with_suffix(".result.json"), encoded(result))
    print(json.dumps(result, sort_keys=True), flush=True)


def summarize(root, database):
    with Journal(root / "journal.sqlite", readonly=True) as journal:
        snapshot = journal.snapshot()
        if snapshot["state"] != "finished":
            raise AssertionError("Run has not finished")
        attempts = journal.attempts()
        checkpoint_keys = [row[0] for row in journal.checkpoints()]
    mapping = json.loads((root / "current/databases.json").read_text())
    plan = json.loads((root / "plan.json").read_text())
    expected = plan["gradle_properties"]["minimum_counts"]["gene"]
    verify_fixture(database, mapping["mine"], expected)
    rows = {}
    for table in (
        "gene",
        "location",
        "chromosome",
        "organism",
        "datasource",
        "dataset",
        "intermineobject",
    ):
        rows[table] = database.sql(
            "SELECT count(*), md5(string_agg(md5(row_to_json(t)::text),'' ORDER BY id)) FROM "
            + identifier(table)
            + " t",
            mapping["mine"],
        )
    checkpoints = [
        json.loads((root / "checkpoints" / key / "manifest.json").read_text())
        for key in checkpoint_keys
    ]
    return {
        "state": snapshot["state"],
        "rows_and_checksums": rows,
        "attempt_counts": dict(Counter(str(stage) for _, stage, _, _ in attempts)),
        "retained_capture_seconds": [entry["capture_seconds"] for entry in checkpoints],
        "database_contents": checkpoints[-1]["databases"]["mine"]["contents"],
        "verified_genes_and_locations": expected,
    }


def verify_fixture(database, mine, expected):
    counts = database.sql(
        "SELECT (SELECT count(*) FROM gene), (SELECT count(*) FROM location)", mine
    )
    if counts != f"{expected}|{expected}":
        raise AssertionError(
            "Fixture has missing or duplicated genes/locations: " + counts
        )
    matches = database.sql(
        f"SELECT count(*), count(DISTINCT g.primaryidentifier) FROM generate_series(1,{expected}) n "
        "JOIN gene g ON g.primaryidentifier='G'||lpad(n::text,7,'0') "
        "JOIN location l ON l.featureid=g.id AND g.chromosomelocationid=l.id "
        "JOIN chromosome c ON c.id=l.locatedonid AND g.chromosomeid=c.id "
        "WHERE l.intermine_start=n*100 AND l.intermine_end=n*100+49 "
        "AND l.strand='1' AND c.primaryidentifier='chrI'",
        mine,
    )
    if matches != f"{expected}|{expected}":
        raise AssertionError(
            "Fixture identifiers, coordinates or relationships differ: " + matches
        )


def compare(control, recovered):
    left, right = (json.loads(path.read_text()) for path in (control, recovered))
    for key in (
        "rows_and_checksums",
        "database_contents",
        "verified_genes_and_locations",
    ):
        if left[key] != right[key]:
            raise AssertionError("Recovered result differs from control: " + key)
    print(
        "Recovered biological rows, IDs, relationships, schema and sequences match control."
    )


if __name__ == "__main__":
    action = sys.argv[1]
    if action == "compare":
        compare(Path(sys.argv[2]), Path(sys.argv[3]))
    elif action == "inspect":
        root = Path(sys.argv[2])
        plan = json.loads((root / "plan.json").read_text())
        print(json.dumps(summarize(root, Postgres(plan["target"])), sort_keys=True))
    elif action in ("control", "interrupt"):
        run(Path(sys.argv[2]), Path(sys.argv[3]), action == "interrupt")
    else:
        raise SystemExit("Expected control, interrupt, inspect or compare")
