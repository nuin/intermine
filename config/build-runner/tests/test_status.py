import json
import shutil
import sqlite3
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Event
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from minebuild.files import digest
from minebuild.journal import Journal
from minebuild.plan import Plan
from minebuild.runner import Runner
from test_contract import example_plan


class StatusTests(unittest.TestCase):
    def test_status_uses_one_journal_revision_during_concurrent_commit(self):
        shutil.copytree(self.manifest.parent, self.root / "checkpoints/c-other")
        written, committed = Event(), Event()

        def update():
            with sqlite3.connect(self.path, timeout=5) as connection:
                connection.execute(
                    "INSERT INTO checkpoints VALUES ('c-other',0,?,0)",
                    (digest(self.manifest),),
                )
                written.set()
            committed.set()

        checkpoints = Journal.checkpoints
        pending = []
        with ThreadPoolExecutor(max_workers=1) as executor:

            def interleaved(journal):
                records = checkpoints(journal)
                if not pending:
                    pending.append(executor.submit(update))
                    self.assertTrue(written.wait(5))
                    committed.wait(0.2)
                return records

            with patch.object(Journal, "checkpoints", interleaved):
                status = self.runner.status()
            pending[0].result(timeout=5)
        self.assertEqual(
            [row[0] for row in status["checkpoints"]],
            [row["name"] for row in status["checkpoint_details"]],
        )

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.path = self.root / "journal.sqlite"
        self.runner = Runner(self.root, Plan(example_plan(self.root)))
        self.created = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
        directory = self.root / "checkpoints/c-test"
        directory.mkdir(parents=True)
        (directory / "mine.dump").write_bytes(b"fixture archive")
        self.manifest = directory / "manifest.json"
        self.manifest.write_text(
            json.dumps(
                {
                    "created_at": self.created,
                    "databases": {
                        "mine": {
                            "archive": "mine.dump",
                            "contents": {
                                "rows": {"public.intermineobject": 3, "public.gene": 2}
                            },
                        }
                    },
                }
            )
        )
        with Journal(self.path) as journal:
            journal.initialize("test", "fingerprint")
            journal.complete(-1, "c-test", digest(self.manifest))

    def test_status_reports_checkpoint_age_size_and_counts_without_database(self):
        status = self.runner.status()
        checkpoint = status["checkpoint_details"][0]
        self.assertEqual(checkpoint["created_at"], self.created)
        self.assertGreaterEqual(checkpoint["age_seconds"], 7200)
        self.assertEqual(checkpoint["archive_bytes"], 15)
        self.assertEqual(checkpoint["databases"]["mine"]["object_count"], 3)
        self.assertEqual(checkpoint["databases"]["mine"]["rows"]["public.gene"], 2)

    def test_readonly_status_preserves_legacy_schema_and_unknown_timestamp(self):
        value = json.loads(self.manifest.read_text())
        del value["created_at"]
        self.manifest.write_text(json.dumps(value))
        with sqlite3.connect(self.path) as connection:
            connection.execute("DROP TABLE IF EXISTS attempt_commands")
            connection.execute(
                "UPDATE checkpoints SET hash=?", (digest(self.manifest),)
            )
            connection.execute(
                "INSERT INTO attempts VALUES ('old', 0, 'failed', '2026-01-01')"
            )
        before = self.path.read_bytes()
        status = self.runner.status()
        self.assertEqual(self.path.read_bytes(), before)
        self.assertIsNone(status["checkpoint_details"][0]["created_at"])
        self.assertIsNone(status["checkpoint_details"][0]["age_seconds"])
        self.assertIsNone(status["attempt_details"][0]["failed_command"])
        self.assertEqual(status["attempt_details"][0]["state"], "failed")

    def test_command_details_are_generated_and_clear_after_command_success(self):
        with Journal(self.path) as journal:
            journal.begin(0, "attempt")
            journal.command(2)
            journal.command(None)
            journal.fail("failed", "attempt")
        attempt = self.runner.status()["attempt_details"][0]
        self.assertEqual(attempt["state"], "failed")
        self.assertIsNone(attempt["failed_command"])
        self.assertIsNotNone(attempt["finished_at"])

    def test_status_does_not_read_logs_or_echo_environment_secrets(self):
        secret = "fixture-password-never-persist"
        directory = self.root / "attempts/attempt"
        directory.mkdir(parents=True)
        (directory / "0.log").write_text(secret)
        with Journal(self.path) as journal:
            journal.begin(0, "attempt")
            journal.command(0)
            journal.fail("failed", "attempt")
        status = self.runner.status()
        self.assertEqual(
            status["attempt_details"][0]["failed_command"],
            {"index": 0, "label": "stage-command"},
        )
        self.assertNotIn(secret, json.dumps(status))
        self.assertNotIn(secret.encode(), self.path.read_bytes())

    def test_corrupt_manifest_is_reported_without_using_its_contents(self):
        self.manifest.write_text('{"password":"secret","databases":{}}')
        status = self.runner.status()
        self.assertEqual(
            status["checkpoint_details"][0]["error"], "manifest-checksum-mismatch"
        )
        self.assertNotIn("secret", json.dumps(status))
