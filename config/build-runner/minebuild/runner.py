import json
import os
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

from .checkpoints import Checkpoints
from .files import atomic_write, encoded, inventory
from .journal import Journal
from .locks import locked
from .postgres import Postgres
from .process import Execution, assert_stopped, interruptible, run_command
from .status import checkpoint_details


class Runner:
    def __init__(self, root, plan):
        self.root, self.plan = root.resolve(), plan
        self.database = Postgres(plan.value["target"])

    @contextmanager
    def session(self):
        lock_root = Path(
            os.environ.get(
                "MINE_BUILD_LOCK_DIR", "/tmp/intermine-build-locks-" + str(os.getuid())
            )
        )
        lock_root.mkdir(mode=0o700, exist_ok=True)
        cluster = self.database.cluster_id()
        self.cluster = cluster
        with locked(
            [self.root / "run.lock", lock_root / (cluster + ".lock")]
        ) as descriptors:
            self.database.descriptors = descriptors
            with Journal(self.root / "journal.sqlite") as journal, interruptible():
                self.journal = journal
                self.checkpoints = Checkpoints(
                    self.root, self.plan, journal, self.database
                )
                self.descriptors = descriptors
                self.active_attempt = None
                try:
                    yield
                except (Exception, KeyboardInterrupt) as error:
                    if journal.connection.execute(
                        "SELECT count(*) FROM run"
                    ).fetchone()[0]:
                        journal.fail(
                            "interrupted"
                            if isinstance(error, (InterruptedError, KeyboardInterrupt))
                            else "failed",
                            self.active_attempt,
                        )
                    raise
                finally:
                    self.database.descriptors = ()
                    self.database.guard = None

    def start(self):
        fingerprint = self.plan.fingerprint()
        for path in map(Path, self.plan.value["inputs"]):
            if (
                path == self.root
                or path in self.root.parents
                or self.root in path.parents
            ):
                raise ValueError("Run output and immutable inputs must not overlap")
        self.root.mkdir(mode=0o700)
        (self.root / "attempts").mkdir()
        atomic_write(self.root / "plan.json", encoded(self.plan.value))
        with self.session():
            self.journal.initialize(uuid.uuid4().hex, fingerprint, self.cluster)
            self.database.guard = self.checkpoints.storage.check
            self.initial_checkpoint()
            self.advance()

    def initial_checkpoint(self):
        self.journal.state("initializing")
        self.checkpoints.cleanup_generations({})
        self.checkpoints.storage.check()
        mapping = self.checkpoints.create_generation()
        self.checkpoints.publish(mapping)
        key, checksum = self.checkpoints.capture(-1, mapping)
        self.journal.complete(-1, key, checksum)

    def compatible(self):
        if self.journal.snapshot()["cluster"] != self.cluster:
            raise ValueError(
                "PostgreSQL cluster changed; refusing recovery on another cluster"
            )
        if self.plan.fingerprint() != self.journal.snapshot()["fingerprint"]:
            raise ValueError(
                "Input/plan fingerprint changed; use a new run. Dependency-aware replan is not implemented"
            )

    def preview(self, checkpoint=None):
        with Journal(self.root / "journal.sqlite", readonly=True) as journal:
            snapshot = journal.snapshot()
            key = checkpoint or snapshot["checkpoint"]
            record = next((row for row in journal.checkpoints() if row[0] == key), None)
            if key is not None and record is None:
                raise ValueError("Unknown checkpoint")
            completed = record[1] if record else -1
            return {
                "state": snapshot["state"],
                "checkpoint": key,
                "restore_after": completed,
                "next": [stage["name"] for stage in self.plan.stages[completed + 1 :]],
                "checkpoints": journal.checkpoints(),
                "attempts": journal.attempts(),
                "quarantined_databases": journal.quarantines(),
            }

    def resume(self, checkpoint=None, refresh=False):
        with self.session():
            self.compatible()
            assert_stopped(self.root)
            for _, mapping in self.journal.generations():
                self.database.quiescent(mapping)
            self.journal.reconcile()
            self.checkpoints.discard_orphans()
            self.database.guard = self.checkpoints.storage.check
            snapshot = self.journal.snapshot()
            if (
                snapshot["completed"] == len(self.plan.stages) - 1
                and snapshot["state"] == "finished"
                and checkpoint is None
            ):
                self.checkpoints.verify(
                    snapshot["checkpoint"], snapshot["manifest_hash"]
                )
                return
            key = checkpoint or snapshot["checkpoint"]
            if key is None:
                self.initial_checkpoint()
            else:
                self.recover(key, refresh)
            (self.root / "pause.request").unlink(missing_ok=True)
            self.checkpoints.prune()
            self.advance()

    def recover(self, key, refresh):
        snapshot = self.journal.snapshot()
        record = next(
            (row for row in self.journal.checkpoints() if row[0] == key), None
        )
        if record is None:
            raise ValueError("Unknown checkpoint")
        _, stage, checksum, _ = record
        self.refresh_policy(stage, refresh)
        self.checkpoints.recovery_checkpoint(key, checksum)
        active = json.loads((self.root / "current/databases.json").read_text())
        self.database.quiescent(active)
        self.checkpoints.cleanup_generations(active)
        self.journal.rewind(key)
        restored = self.checkpoints.restore(key, checksum)
        self.checkpoints.publish(restored)
        self.checkpoints.cleanup_generations(restored)
        if refresh:
            atomic_write(
                self.root / ("refresh-" + uuid.uuid4().hex + ".json"),
                encoded(
                    {"stage": stage + 1, "previous_attempt": snapshot.get("attempt")}
                ),
            )

    def refresh_policy(self, boundary, refresh):
        attempted = {stage for _, stage, _, _ in self.journal.attempts()}
        live = [
            index
            for index, stage in enumerate(self.plan.stages)
            if index > boundary and stage.get("live") and index in attempted
        ]
        if live and (
            live != [boundary + 1] or self.journal.snapshot()["completed"] >= live[0]
        ):
            raise ValueError(
                "Refreshing a completed live extraction requires a new run"
            )
        if live and not refresh:
            raise ValueError("Interrupted live extraction requires explicit --refresh")
        if refresh and not live:
            raise ValueError(
                "--refresh is only allowed for an interrupted live extraction"
            )

    def advance(self):
        start = self.journal.snapshot()["completed"] + 1
        for index in range(start, len(self.plan.stages)):
            self.compatible()
            self.stage(index)
            self.checkpoints.prune()
            if (self.root / "pause.request").exists():
                self.journal.state("paused")
                return
        self.journal.state("finished")

    def stage(self, index):
        self.checkpoints.completed_outputs()
        stage = self.plan.stages[index]
        key = stage["name"] + "-" + uuid.uuid4().hex
        attempt = self.root / "attempts" / key
        attempt.mkdir(mode=0o700)
        (attempt / "output").mkdir()
        self.active_attempt = key
        self.journal.begin(index, key)
        mapping = json.loads((self.root / "current/databases.json").read_text())
        environment = {
            **os.environ,
            "MINE_BUILD_RUN": str(self.root),
            "MINE_BUILD_DATABASES": json.dumps(mapping),
            "MINE_BUILD_TARGET": json.dumps(self.plan.value["target"]),
            "MINE_BUILD_OUTPUT": str(attempt / "output"),
            "MINE_BUILD_PROPERTIES": str(self.root / "current/mine.properties"),
        }
        commands = [stage["command"], *stage.get("validators", [])]
        execution = Execution(
            attempt,
            environment,
            self.descriptors,
            self.monitor(mapping),
            stage.get("timeout_seconds", 28800),
        )
        for number, command in enumerate(commands):
            if number:
                self.journal.state("validating")
            self.journal.command(number)
            run_command(command, execution, str(number))
            self.journal.command(None)
        inventory([attempt / "output"])
        self.compatible()
        self.journal.state("checkpointing")
        checkpoint, checksum = self.checkpoints.capture(index, mapping)
        self.journal.complete(index, checkpoint, checksum)
        self.active_attempt = None

    def status(self):
        with Journal(self.root / "journal.sqlite", readonly=True) as journal:
            journal.connection.execute("BEGIN")
            snapshot = journal.snapshot()
            records = journal.checkpoints()
            return {
                "state": snapshot["state"],
                "checkpoint": snapshot["checkpoint"],
                "attempts": journal.attempts(),
                "attempt_details": journal.attempt_details(),
                "checkpoints": records,
                "checkpoint_details": [
                    checkpoint_details(self.root, record) for record in records
                ],
                "quarantined_databases": journal.quarantines(),
            }

    def monitor(self, mapping):
        last_checked = 0

        def check():
            nonlocal last_checked
            if time.monotonic() - last_checked >= 1:
                self.checkpoints.capacity(mapping, 1)
                last_checked = time.monotonic()
            self.checkpoints.storage.check()

        return check
