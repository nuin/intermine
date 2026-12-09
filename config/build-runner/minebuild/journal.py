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
            "CREATE TABLE IF NOT EXISTS attempt_commands (attempt TEXT PRIMARY KEY, command_index INTEGER, command_label TEXT, finished_at TEXT, reason TEXT);"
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
            self.connection.execute(
                "INSERT INTO attempt_commands(attempt) VALUES (?)", (attempt,)
            )

    def command(self, index):
        label = (
            None
            if index is None
            else ("stage-command" if index == 0 else "validator-" + str(index))
        )
        with self.connection:
            self.connection.execute(
                "UPDATE attempt_commands SET command_index=?, command_label=? WHERE attempt=?",
                (index, label, self.snapshot()["attempt"]),
            )

    def finish_attempt(self, attempt, state, reason):
        changed = self.connection.execute(
            "UPDATE attempts SET state=? WHERE id=? AND state='running'",
            (state, attempt),
        ).rowcount
        if changed:
            self.connection.execute(
                "INSERT INTO attempt_commands(attempt, finished_at, reason) VALUES (?, ?, ?) "
                "ON CONFLICT(attempt) DO UPDATE SET finished_at=excluded.finished_at, reason=excluded.reason",
                (attempt, datetime.now(timezone.utc).isoformat(), reason),
            )

    def fail(self, state, attempt=None):
        if state not in ("failed", "interrupted"):
            raise ValueError("Invalid failure state")
        with self.connection:
            self.finish_attempt(
                attempt, state, "signal" if state == "interrupted" else "error"
            )
            self._update(state=state)

    def reconcile(self):
        with self.connection:
            for attempt, _, state, _ in self.attempts():
                if state == "running":
                    self.finish_attempt(attempt, "interrupted", "unrecorded-exit")

    def complete(self, stage, checkpoint, manifest_hash):
        previous = self.snapshot()
        if stage not in (-1, previous["completed"] + 1):
            raise ValueError("Completion cannot skip a stage")
        with self.connection:
            self.connection.execute(
                "INSERT INTO checkpoints(name, stage, hash) VALUES (?, ?, ?)",
                (checkpoint, stage, manifest_hash),
            )
            self.finish_attempt(previous.get("attempt"), "complete", None)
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

    def attempt_details(self):
        available = self.connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='attempt_commands'"
        ).fetchone()
        details = {}
        if available:
            details = {
                row[0]: row[1:]
                for row in self.connection.execute(
                    "SELECT attempt, command_index, command_label, finished_at, reason FROM attempt_commands"
                )
            }
        result = []
        for attempt, stage, state, started in self.attempts():
            index, label, finished, reason = details.get(attempt, (None,) * 4)
            result.append(
                {
                    "id": attempt,
                    "stage": stage,
                    "state": state,
                    "started_at": started,
                    "finished_at": finished,
                    "reason": reason,
                    "failed_command": {"index": index, "label": label}
                    if index is not None and state in ("failed", "interrupted")
                    else None,
                }
            )
        return result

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
