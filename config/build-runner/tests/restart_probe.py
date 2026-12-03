"""Two-phase probe run on either side of a PostgreSQL container restart."""

import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from minebuild.journal import Journal
from minebuild.postgres import Postgres
from test_contract import example_plan

base = Path(sys.argv[2])
root = base / "run"
suite = Path(__file__).resolve().parents[1]
if sys.argv[1] == "prepare":
    base.mkdir()
    (base / "input").write_text("restart fixture")
    plan = example_plan(base)
    plan["target"]["port"] = 5432
    plan["storage"]["budget_bytes"] = 1024**3
    plan["stages"] = [
        {
            "name": action,
            "command": [sys.executable, str(suite / "tests/fixture_stage.py"), action],
            "effect": "database",
        }
        for action in ("convert", "load", "post")
    ]
    plan["stages"][0]["validators"] = [
        [sys.executable, str(suite / "tests/fixture_stage.py"), "pause"]
    ]
    (base / "plan.json").write_text(json.dumps(plan))
    subprocess.run(
        [
            sys.executable,
            str(suite / "mine-build.py"),
            "start",
            "--plan",
            str(base / "plan.json"),
            str(root),
        ],
        check=True,
    )
else:
    subprocess.run(
        [sys.executable, str(suite / "mine-build.py"), "resume", str(root)], check=True
    )
    plan = json.loads((base / "plan.json").read_text())
    database = Postgres(plan["target"])
    mapping = json.loads((root / "current/databases.json").read_text())
    rows = database.sql(
        "SELECT string_agg(id::text||':'||symbol, ',' ORDER BY id) FROM genes",
        mapping["mine"],
    )
    if rows != "1:ACT1,2:ADE2,3:CDC28":
        raise AssertionError(rows)
    with Journal(root / "journal.sqlite") as journal:
        for _, generation in journal.generations():
            for name in generation.values():
                database.drop(name, journal.snapshot()["run_id"])
    timings = [
        json.loads(path.read_text())["capture_seconds"]
        for path in (root / "checkpoints").glob("*/manifest.json")
    ]
    print(
        json.dumps(
            {"restart_recovery": "passed", "rows": rows, "capture_seconds": timings}
        )
    )
