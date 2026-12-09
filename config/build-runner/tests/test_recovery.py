import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from minebuild.journal import Journal
from minebuild.postgres import Postgres
from test_contract import example_plan

SUITE = Path(__file__).resolve().parents[1]


@unittest.skipUnless(
    os.environ.get("MINEBUILD_TEST_PG") == "1", "disposable PostgreSQL required"
)
class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.base = Path(self.temporary.name)
        self.root = self.base / "run"
        (self.base / "input").write_text("fixture")
        self.value = example_plan(self.base)
        self.value["target"]["port"] = 5432
        self.value["storage"]["budget_bytes"] = 1024**3
        self.value["stages"] = [
            {
                "name": action,
                "command": [
                    sys.executable,
                    str(SUITE / "tests/fixture_stage.py"),
                    action,
                ],
                "effect": "database",
            }
            for action in ("convert", "load", "post")
        ]
        self.path = self.base / "plan.json"
        self.database = Postgres(self.value["target"])
        self.addCleanup(self.cleanup)

    def cleanup(self):
        path = self.root / "journal.sqlite"
        if path.exists():
            with Journal(path) as journal:
                for _, mapping in journal.generations():
                    for database in mapping.values():
                        self.database.drop(database, journal.snapshot()["run_id"])

    def arguments(self, action, *extra, fault=None):
        script = SUITE / ("tests/fault_runner.py" if fault else "mine-build.py")
        arguments = (
            [sys.executable, str(script)] + ([fault] if fault else []) + [action]
        )
        if action == "start":
            self.path.write_text(json.dumps(self.value))
            arguments += ["--plan", str(self.path)]
        return arguments + list(extra) + [str(self.root)]

    def call(self, action, *extra, fault=None, success=True):
        result = subprocess.run(
            self.arguments(action, *extra, fault=fault),
            capture_output=True,
            check=False,
            text=True,
            timeout=90,
        )
        if success:
            self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        else:
            self.assertNotEqual(result.returncode, 0, result.stdout)
        return result

    def snapshot(self):
        with Journal(self.root / "journal.sqlite") as journal:
            return journal.snapshot()

    def wait_for(self, path, process):
        deadline = time.monotonic() + 30
        while not path.exists():
            self.assertIsNone(process.poll(), "runner exited before fault point")
            if time.monotonic() > deadline:
                self.fail("timeout waiting for fault point")
            time.sleep(0.05)

    def interrupt_load(self):
        self.value["stages"][0]["validators"] = [
            [
                sys.executable,
                "-c",
                "import os,pathlib; pathlib.Path(os.environ['MINE_BUILD_RUN'],'interrupt-load').touch()",
            ]
        ]
        with (self.base / "process.log").open("w") as log:
            process = subprocess.Popen(self.arguments("start"), stdout=log, stderr=log)
            self.addCleanup(lambda: process.poll() is None and process.kill())
            self.wait_for(self.root / "partial-write", process)
            process.send_signal(signal.SIGTERM)
            process.wait(timeout=15)
        self.assertEqual(self.snapshot()["completed"], 0)
        (self.root / "interrupt-load").unlink()

    def assert_data(self):
        mapping = json.loads((self.root / "current/databases.json").read_text())
        self.assertEqual(
            self.database.sql(
                "SELECT string_agg(id::text||':'||symbol, ',' ORDER BY id) FROM genes",
                mapping["mine"],
            ),
            "1:ACT1,2:ADE2,3:CDC28",
        )
        self.assertEqual(
            self.database.sql(
                "SELECT string_agg(parent::text||':'||child, ',' ORDER BY child) FROM edges",
                mapping["mine"],
            ),
            "1:2,1:3",
        )
        self.assertEqual(
            self.database.sql("SELECT nextval('genes_id_seq')", mapping["mine"]), "4"
        )
        self.assertEqual(
            self.database.sql("SELECT encode(lo_get(18001),'hex')", mapping["mine"]),
            "001122ff",
        )

    def test_committed_partial_write_recovery_skips_completed_conversion(self):
        self.interrupt_load()
        with Journal(self.root / "journal.sqlite", readonly=True) as journal:
            self.assertEqual(journal.attempts()[-1][2], "interrupted")
        self.call("resume")
        self.assert_data()
        self.assertEqual(
            (self.root / "fixture-events").read_text().splitlines(),
            ["convert", "load", "load", "post"],
        )

    def test_detached_database_worker_allows_immediate_resume(self):
        self.value["stages"][1]["command"].append("detach")
        try:
            self.interrupt_load()
            self.call("resume")
            self.assert_data()
        finally:
            marker = self.root / "detached-worker"
            if marker.exists():
                try:
                    os.kill(int(marker.read_text()), signal.SIGKILL)
                except ProcessLookupError:
                    pass

    def test_publication_without_journal_commit_repeats_uncertain_stage(self):
        self.call("start", fault="after-publication", success=False)
        self.assertEqual(self.snapshot()["completed"], -1)
        self.call("resume")
        with Journal(self.root / "journal.sqlite", readonly=True) as journal:
            self.assertEqual(journal.attempts()[0][2], "interrupted")
        self.assert_data()
        self.assertEqual(
            (self.root / "fixture-events").read_text().splitlines().count("convert"), 2
        )

    def test_interrupted_capture_retains_previous_boundary(self):
        self.call("start", fault="during-capture", success=False)
        self.assertEqual(self.snapshot()["completed"], -1)
        self.call("resume")
        self.assert_data()
        self.assertFalse(list((self.root / "checkpoints").glob(".capture-*")))

    def test_interrupted_restore_keeps_old_generation_until_replacement_validates(self):
        self.interrupt_load()
        current = (self.root / "current").readlink()
        self.call("resume", fault="during-restore", success=False)
        self.assertEqual((self.root / "current").readlink(), current)
        self.call("resume")
        self.assert_data()
        self.assertNotEqual((self.root / "current").readlink(), current)

    def test_interrupted_final_restore_must_finish_before_reporting_success(self):
        self.call("start")
        checkpoint = self.snapshot()["checkpoint"]
        mapping = json.loads((self.root / "current/databases.json").read_text())
        self.database.sql("DELETE FROM genes", mapping["mine"])
        self.call(
            "resume", "--checkpoint", checkpoint, fault="during-restore", success=False
        )
        self.call("resume")
        self.assert_data()
        self.assertEqual(self.snapshot()["state"], "finished")

    def test_crash_after_final_commit_still_finalizes_and_prunes(self):
        self.call("start", fault="after-final-commit", success=False)
        self.call("resume")
        self.assertEqual(self.snapshot()["state"], "finished")
        with Journal(self.root / "journal.sqlite") as journal:
            self.assertEqual(len(journal.checkpoints()), 2)
        self.assert_data()

    def test_later_stage_cannot_bless_changed_completed_output(self):
        self.value["stages"][1]["validators"] = [
            [sys.executable, str(SUITE / "tests/fixture_stage.py"), "mutate-conversion"]
        ]
        result = self.call("start", success=False)
        self.assertIn("output", result.stderr)
        self.assertEqual(self.snapshot()["completed"], 0)
        status = json.loads(self.call("status").stdout)
        self.assertEqual(status["attempt_details"][-1]["state"], "failed")
        self.assertIsNone(status["attempt_details"][-1]["failed_command"])

    def test_abandoned_capture_is_reclaimed_before_restore_capacity_check(self):
        self.interrupt_load()
        checkpoint = self.snapshot()["checkpoint"]
        orphan = self.root / "checkpoints" / (".capture-c" + "1" * 32)
        orphan.mkdir()
        with (orphan / "mine.dump").open("wb") as stream:
            stream.truncate(self.value["storage"]["budget_bytes"])
        unrelated = self.root / "checkpoints" / "customer-notes"
        unrelated.mkdir()
        self.call("pin", "--checkpoint", checkpoint)
        self.call("resume")
        self.assertFalse(orphan.exists())
        self.assertTrue(unrelated.exists())
        self.assertTrue((self.root / "checkpoints" / checkpoint).exists())
        self.assert_data()

    def test_validator_failure_cannot_complete_stage(self):
        self.value["stages"][0]["validators"] = [
            [sys.executable, str(SUITE / "tests/fixture_stage.py"), "bad-validator"]
        ]
        self.call("start", success=False)
        self.assertEqual(self.snapshot()["completed"], -1)
        with Journal(self.root / "journal.sqlite", readonly=True) as journal:
            self.assertEqual(journal.attempts()[-1][2], "failed")
        status = json.loads(self.call("status").stdout)
        self.assertEqual(
            status["attempt_details"][-1]["failed_command"],
            {"index": 1, "label": "validator-1"},
        )

    def test_interruption_immediately_after_begin_records_terminal_attempt(self):
        self.call("start", fault="after-begin", success=False)
        with Journal(self.root / "journal.sqlite", readonly=True) as journal:
            self.assertEqual(journal.attempts()[-1][2], "interrupted")

    def test_credentials_and_failure_logs_are_excluded_from_public_diagnostics(self):
        secret = uuid.uuid4().hex
        self.value["stages"][0]["command"] = [
            sys.executable,
            "-c",
            "import os,sys; print(os.environ['PGPASSWORD']); sys.exit(2)",
        ]
        with patch.dict(os.environ, {"PGPASSWORD": secret}):
            self.call("start", success=False)
        status = self.call("status").stdout
        self.assertNotIn(secret, status)
        for filename in ("plan.json", "journal.sqlite"):
            self.assertNotIn(secret.encode(), (self.root / filename).read_bytes())
        log = next((self.root / "attempts").glob("*/0.log"))
        self.assertIn(secret, log.read_text())

    def test_live_extraction_retry_requires_explicit_refresh(self):
        self.value["stages"][0]["live"] = True
        self.call("start", fault="after-publication", success=False)
        result = self.call("resume", success=False)
        self.assertIn("refresh", result.stderr)
        self.call("resume", "--refresh")
        self.assert_data()

    def test_pause_completes_boundary_and_resume_continues(self):
        self.value["stages"][0]["validators"] = [
            [sys.executable, str(SUITE / "tests/fixture_stage.py"), "pause"]
        ]
        self.call("start")
        self.assertEqual(self.snapshot()["state"], "paused")
        self.assertEqual(self.snapshot()["completed"], 0)
        self.call("resume")
        self.assert_data()

    def test_changed_input_is_rejected_before_restore(self):
        self.interrupt_load()
        active = (self.root / "current").readlink()
        (self.base / "input").write_text("changed")
        result = self.call("resume", success=False)
        self.assertIn("fingerprint", result.stderr)
        self.assertEqual((self.root / "current").readlink(), active)

    def test_different_cluster_is_refused_before_restore(self):
        self.interrupt_load()
        with Journal(self.root / "journal.sqlite") as journal:
            record = journal.snapshot()
            record["cluster"] = "another-cluster"
            with journal.connection:
                journal.connection.execute(
                    "UPDATE run SET data=?", (json.dumps(record),)
                )
        result = self.call("resume", success=False)
        self.assertIn("cluster", result.stderr)

    def test_database_growth_stops_before_checkpoint_budget_is_exhausted(self):
        self.value["storage"]["budget_bytes"] = 100000000
        self.value["stages"] = [
            {
                "name": "grow",
                "command": [
                    sys.executable,
                    str(SUITE / "tests/fixture_stage.py"),
                    "grow",
                ],
                "effect": "database",
                "timeout_seconds": 8,
            }
        ]
        result = self.call("start", success=False)
        self.assertIn("budget", result.stderr)
        self.assertEqual(self.snapshot()["completed"], -1)

    def test_missing_completed_conversion_output_is_refused(self):
        self.interrupt_load()
        converted = next(
            (self.root / "attempts").glob("convert-*/output/converted.txt")
        )
        converted.unlink()
        result = self.call("resume", success=False)
        self.assertIn("output", result.stderr)

    def test_corrupt_latest_checkpoint_reports_an_intact_earlier_choice(self):
        self.interrupt_load()
        with Journal(self.root / "journal.sqlite") as journal:
            earlier = journal.checkpoints()[0][0]
        key = self.snapshot()["checkpoint"]
        (self.root / "checkpoints" / key / "mine.dump").write_bytes(b"broken")
        result = self.call("resume", success=False)
        self.assertIn(earlier, result.stderr)
        self.assertEqual(self.snapshot()["checkpoint"], key)

    def test_runner_kill_keeps_lock_until_child_writer_exits(self):
        self.value["stages"][0]["validators"] = [
            [
                sys.executable,
                "-c",
                "import os,pathlib; pathlib.Path(os.environ['MINE_BUILD_RUN'],'interrupt-load').touch()",
            ]
        ]
        with (self.base / "process.log").open("w") as log:
            process = subprocess.Popen(self.arguments("start"), stdout=log, stderr=log)
            self.wait_for(self.root / "partial-write", process)
            child = int((self.root / "partial-write").read_text())
            try:
                process.kill()
                process.wait(timeout=5)
                result = self.call("resume", success=False)
                self.assertIn("locked", result.stderr)
            finally:
                os.killpg(child, signal.SIGTERM)
        (self.root / "interrupt-load").unlink()


if __name__ == "__main__":
    unittest.main()
