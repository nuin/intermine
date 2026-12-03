"""Crash injection belongs to the test harness, not the runner."""

import os
import signal
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from minebuild.checkpoints import Checkpoints
from minebuild.cli import main
from minebuild.journal import Journal
from minebuild.postgres import Postgres


def crash():
    os.kill(os.getpid(), signal.SIGKILL)


mode = sys.argv.pop(1)
if mode == "after-publication":
    capture = Checkpoints.capture

    def fault_capture(self, stage, mapping):
        result = capture(self, stage, mapping)
        if stage == 0:
            crash()
        return result

    Checkpoints.capture = fault_capture
elif mode == "during-capture":
    dump = Postgres.dump

    def fault_dump(self, database, path):
        dump(self, database, path)
        if (Path(sys.argv[-1]) / "fixture-events").exists():
            crash()

    Postgres.dump = fault_dump
elif mode == "during-restore":
    restore = Postgres.restore

    def fault_restore(self, database, path):
        restore(self, database, path)
        crash()

    Postgres.restore = fault_restore
elif mode == "after-final-commit":
    complete = Journal.complete

    def fault_complete(self, stage, checkpoint, checksum):
        complete(self, stage, checkpoint, checksum)
        if stage == 2:
            crash()

    Journal.complete = fault_complete

raise SystemExit(main())
