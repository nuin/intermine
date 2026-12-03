import json
import sqlite3
from datetime import datetime, timezone


class Journal:
    def __init__(self, path, readonly=False):
        if readonly:
            self.connection = sqlite3.connect(
                path.resolve().as_uri() + "?mode=ro", uri=True, timeout=5
            )
            return
        self.connection = sqlite3.connect(path, timeout=5)
        self.connection.execute("PRAGMA synchronous=FULL")
        self.connection.executescript(
            "CREATE TABLE IF NOT EXISTS run (id INTEGER PRIMARY KEY CHECK(id=1), data TEXT);"
            "CREATE TABLE IF NOT EXISTS attempts (id TEXT PRIMARY KEY, stage INTEGER, state TEXT, time TEXT);"
            "CREATE TABLE IF NOT EXISTS checkpoints (name TEXT PRIMARY KEY, stage INTEGER, hash TEXT, pinned INTEGER DEFAULT 0);"
            "CREATE TABLE IF NOT EXISTS generations (name TEXT PRIMARY KEY, mapping TEXT);"
        )

    def __enter__(self):
        return self

    def __exit__(self, *error):
        self.connection.close()

    def initialize(self, run_id, fingerprint, cluster=None):
        record = {
            "run_id": run_id,
            "fingerprint": fingerprint,
            "completed": -1,
            "checkpoint": None,
            "state": "pending",
            "cluster": cluster,
        }
        with self.connection:
            self.connection.execute(
                "INSERT INTO run VALUES (1, ?)", (json.dumps(record),)
            )

    def snapshot(self):
        row = self.connection.execute("SELECT data FROM run WHERE id=1").fetchone()
        if row is None:
            raise ValueError("Run initialization is incomplete; create a new run")
        return json.loads(row[0])

    def _update(self, **changes):
        record = {**self.snapshot(), **changes}
        self.connection.execute(
            "UPDATE run SET data=? WHERE id=1", (json.dumps(record),)
        )

    def state(self, state):
        with self.connection:
            self._update(state=state)

    def begin(self, stage, attempt):
        with self.connection:
            self.connection.execute(
                "INSERT INTO attempts VALUES (?, ?, 'running', ?)",
                (attempt, stage, datetime.now(timezone.utc).isoformat()),
            )
            self._update(state="running", stage=stage, attempt=attempt)

    def complete(self, stage, checkpoint, manifest_hash):
        previous = self.snapshot()
        if stage not in (-1, previous["completed"] + 1):
            raise ValueError("Completion cannot skip a stage")
        with self.connection:
            self.connection.execute(
                "INSERT INTO checkpoints(name, stage, hash) VALUES (?, ?, ?)",
                (checkpoint, stage, manifest_hash),
            )
            self.connection.execute(
                "UPDATE attempts SET state='complete' WHERE id=?",
                (previous.get("attempt"),),
            )
            self._update(
                completed=stage,
                checkpoint=checkpoint,
                manifest_hash=manifest_hash,
                state="complete",
                stage=stage,
            )

    def attempts(self):
        return self.connection.execute(
            "SELECT id, stage, state, time FROM attempts ORDER BY rowid"
        ).fetchall()

    def checkpoints(self):
        return self.connection.execute(
            "SELECT name, stage, hash, pinned FROM checkpoints ORDER BY rowid"
        ).fetchall()

    def pin(self, checkpoint, value=True):
        with self.connection:
            cursor = self.connection.execute(
                "UPDATE checkpoints SET pinned=? WHERE name=?", (int(value), checkpoint)
            )
            if cursor.rowcount != 1:
                raise ValueError("Unknown checkpoint")

    def forget_checkpoint(self, checkpoint):
        with self.connection:
            self.connection.execute(
                "DELETE FROM checkpoints WHERE name=? AND pinned=0", (checkpoint,)
            )

    def generation(self, key, mapping):
        with self.connection:
            self.connection.execute(
                "INSERT INTO generations VALUES (?, ?)", (key, json.dumps(mapping))
            )

    def generations(self):
        return [
            (key, json.loads(mapping))
            for key, mapping in self.connection.execute(
                "SELECT name, mapping FROM generations"
            )
        ]

    def forget_generation(self, key):
        with self.connection:
            self.connection.execute("DELETE FROM generations WHERE name=?", (key,))

    def quarantine(self, database, reason):
        with self.connection:
            self._update(quarantines={**self.quarantines(), database: reason})

    def quarantines(self):
        return self.snapshot().get("quarantines", {})

    def rewind(self, checkpoint):
        row = self.connection.execute(
            "SELECT stage, hash FROM checkpoints WHERE name=?", (checkpoint,)
        ).fetchone()
        if row is None:
            raise ValueError("Unknown checkpoint")
        with self.connection:
            self._update(
                completed=row[0],
                checkpoint=checkpoint,
                manifest_hash=row[1],
                state="restoring",
            )
