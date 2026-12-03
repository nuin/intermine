import json
import os
import signal
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from minebuild.postgres import Postgres

root = Path(os.environ["MINE_BUILD_RUN"])
mapping = json.loads(os.environ["MINE_BUILD_DATABASES"])
database = Postgres(json.loads(os.environ["MINE_BUILD_TARGET"]))
action = sys.argv[1]
with (root / "fixture-events").open("a") as events:
    events.write(action + "\n")
if action == "convert":
    database.sql(
        "CREATE TABLE items(id int PRIMARY KEY, symbol text); INSERT INTO items VALUES (1,'ACT1'),(2,'ADE2'),(3,'CDC28');",
        mapping["items"],
    )
    (Path(os.environ["MINE_BUILD_OUTPUT"]) / "converted.txt").write_text("3 items\n")
elif action == "load":
    database.sql(
        "CREATE TABLE genes(id serial PRIMARY KEY, symbol text); INSERT INTO genes(symbol) VALUES ('ACT1');",
        mapping["mine"],
    )
    if (root / "interrupt-load").exists():
        (root / "partial-write").write_text(str(os.getpid()))
        while True:
            time.sleep(0.1)
    database.sql(
        "INSERT INTO genes(symbol) VALUES ('ADE2'),('CDC28'); SELECT lo_from_bytea(18001, decode('001122ff','hex'));",
        mapping["mine"],
    )
elif action == "post":
    database.sql(
        "CREATE TABLE edges(parent int, child int); INSERT INTO edges VALUES (1,2),(1,3);",
        mapping["mine"],
    )
elif action == "bad-validator":
    raise SystemExit(2)
elif action == "mutate-conversion":
    next((root / "attempts").glob("convert-*/output/converted.txt")).write_text(
        "changed"
    )
elif action == "pause":
    (root / "pause.request").touch()
elif action == "kill-parent":
    os.kill(os.getppid(), signal.SIGKILL)
    time.sleep(1)
elif action == "grow":
    database.sql(
        "CREATE TABLE growth AS SELECT md5(i::text) AS value FROM generate_series(1,600000) i",
        mapping["mine"],
    )
    time.sleep(20)
