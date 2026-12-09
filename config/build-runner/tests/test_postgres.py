import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from minebuild.checkpoints import Checkpoints
from minebuild.journal import Journal
from minebuild.plan import Plan
from minebuild.postgres import Postgres, identifier, literal
from test_contract import example_plan


@unittest.skipUnless(
    os.environ.get("MINEBUILD_TEST_PG") == "1", "disposable PostgreSQL required"
)
class PostgresTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        (self.root / "input").write_text("fixture")
        value = example_plan(self.root)
        value["target"]["port"] = 5432
        self.plan = Plan(value)
        self.database = Postgres(value["target"])
        self.journal = Journal(self.root / "journal.sqlite")
        self.addCleanup(self.journal.connection.close)
        self.journal.initialize(
            "r" + self.root.name.replace("_", ""), self.plan.fingerprint()
        )
        self.checkpoints = Checkpoints(
            self.root, self.plan, self.journal, self.database
        )
        self.addCleanup(self.cleanup_databases)
        self.mapping = self.checkpoints.create_generation()
        self.database.sql(
            "CREATE TABLE genes(id serial PRIMARY KEY, symbol text);"
            "INSERT INTO genes(symbol) VALUES ('ACT1'), ('ADE2');"
            "SELECT lo_from_bytea(18001, decode('001122ff', 'hex'));",
            self.mapping["mine"],
        )

    def cleanup_databases(self):
        for _, mapping in self.journal.generations():
            for database in mapping.values():
                self.database.drop(database, self.journal.snapshot()["run_id"])

    def capture(self, stage):
        key, checksum = self.checkpoints.capture(stage, self.mapping)
        self.journal.complete(stage, key, checksum)
        return key, checksum

    def test_restore_discards_committed_partial_writes_and_preserves_sequences_and_lobs(
        self,
    ):
        key, checksum = self.capture(-1)
        self.database.sql(
            "INSERT INTO genes(symbol) VALUES ('BROKEN'); SELECT lo_unlink(18001);",
            self.mapping["mine"],
        )
        restored = self.checkpoints.restore(key, checksum)
        self.assertNotEqual(self.mapping, restored)
        self.assertEqual(
            self.database.sql(
                "SELECT string_agg(symbol, ',' ORDER BY id) FROM genes",
                restored["mine"],
            ),
            "ACT1,ADE2",
        )
        self.assertEqual(
            self.database.sql(
                "INSERT INTO genes(symbol) VALUES ('NEW') RETURNING id",
                restored["mine"],
            ),
            "3",
        )
        self.assertEqual(
            self.database.sql("SELECT encode(lo_get(18001), 'hex')", restored["mine"]),
            "001122ff",
        )
        self.assertEqual(
            self.database.sql("SELECT count(*) FROM genes", self.mapping["mine"]), "3"
        )

    def test_corrupt_archive_is_refused_before_database_creation(self):
        key, checksum = self.capture(-1)
        manifest = self.checkpoints.verify(key, checksum)
        archive = (
            self.root / "checkpoints" / key / manifest["databases"]["mine"]["archive"]
        )
        archive.write_bytes(b"broken")
        generations = self.journal.generations()
        with self.assertRaisesRegex(ValueError, "checksum"):
            self.checkpoints.restore(key, checksum)
        self.assertEqual(generations, self.journal.generations())

    def test_wrong_owner_database_is_never_dropped(self):
        with self.assertRaisesRegex(ValueError, "ownership"):
            self.database.drop(self.mapping["mine"], "someone-else")
        self.assertEqual(
            self.database.sql("SELECT count(*) FROM genes", self.mapping["mine"]), "2"
        )

    def wait_for_backend(self, condition, present=True):
        query = (
            "SELECT count(*) FROM pg_stat_activity WHERE datname="
            + literal(self.mapping["mine"])
            + " AND "
            + condition
        )
        deadline = time.monotonic() + 20
        while (self.database.sql(query) != "0") != present:
            if time.monotonic() >= deadline:
                self.fail("Expected PostgreSQL backend did not appear: " + condition)
            time.sleep(0.1)

    def test_autovacuum_does_not_block_a_logical_checkpoint(self):
        self.plan.value["storage"]["budget_bytes"] = 512 * 1024**2
        mine = self.mapping["mine"]
        self.database.sql(
            "CREATE TABLE vacuum_probe WITH (autovacuum_vacuum_threshold=0, "
            "autovacuum_vacuum_scale_factor=0, autovacuum_vacuum_insert_threshold=-1, "
            "autovacuum_vacuum_cost_delay=20, autovacuum_vacuum_cost_limit=1) "
            "AS SELECT i, repeat(md5(i::text),32) AS value FROM generate_series(1,40000) i; "
            "DELETE FROM vacuum_probe WHERE i>1",
            mine,
        )
        try:
            self.wait_for_backend("backend_type='autovacuum worker'")
            key, checksum = self.capture(-1)
            manifest = self.checkpoints.verify(key, checksum)
            self.assertEqual(
                manifest["databases"]["mine"]["contents"]["rows"][
                    "public.vacuum_probe"
                ],
                1,
            )
            self.database.drop(mine, self.journal.snapshot()["run_id"])
            self.assertFalse(self.database.exists(mine))
        finally:
            self.database.sql(
                "SELECT pg_cancel_backend(pid) FROM pg_stat_activity WHERE backend_type='autovacuum worker' AND datname="
                + literal(mine)
            )
            self.wait_for_backend("backend_type='autovacuum worker'", present=False)

    def test_client_connection_still_blocks_checkpoint(self):
        environment = {
            **os.environ,
            "PGHOST": self.database.config["host"],
            "PGPORT": str(self.database.config["port"]),
            "PGUSER": self.database.config["user"],
            "PGAPPNAME": "checkpoint-blocker",
        }
        with subprocess.Popen(
            ["psql", "-X", "-d", self.mapping["mine"], "-c", "SELECT pg_sleep(30)"],
            env=environment,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        ) as client:
            try:
                self.wait_for_backend("application_name='checkpoint-blocker'")
                with self.assertRaisesRegex(RuntimeError, "connections"):
                    self.checkpoints.capture(-1, self.mapping)
            finally:
                self.database.sql(
                    "SELECT pg_cancel_backend(pid) FROM pg_stat_activity WHERE application_name='checkpoint-blocker' AND datname="
                    + literal(self.mapping["mine"])
                )
                client.terminate()
                client.wait(timeout=5)
                self.wait_for_backend(
                    "application_name='checkpoint-blocker'", present=False
                )

    def test_cleanup_tolerates_crashes_before_mkdir_and_after_rmtree(self):
        self.journal.generation("not-created", {"mine": "mb_missing_fixture"})
        abandoned = self.checkpoints.create_generation()
        key = next(
            key for key, mapping in self.journal.generations() if mapping == abandoned
        )
        shutil.rmtree(self.root / "generations" / key)
        self.checkpoints.cleanup_generations(self.mapping)
        self.assertEqual(
            [mapping for _, mapping in self.journal.generations()], [self.mapping]
        )

    def test_create_before_ownership_comment_is_quarantined_and_budgeted(self):
        sql = self.database.sql
        created = []

        def interrupted_sql(query, database="postgres"):
            if query.startswith("COMMENT ON DATABASE"):
                raise InterruptedError("create succeeded before ownership marker")
            result = sql(query, database)
            if query.startswith("CREATE DATABASE"):
                created.append(query.removeprefix("CREATE DATABASE ").strip('"'))
            return result

        with (
            patch.object(self.database, "sql", side_effect=interrupted_sql),
            self.assertRaises(InterruptedError),
        ):
            self.checkpoints.create_generation()
        self.addCleanup(lambda: sql("DROP DATABASE " + identifier(created[0])))
        self.checkpoints.cleanup_generations(self.mapping)
        self.assertTrue(self.database.exists(created[0]))
        self.assertIn(created[0], self.journal.quarantines())
        self.assertEqual(
            sql(
                "SELECT coalesce(shobj_description(oid,'pg_database'),'unmarked') FROM pg_database WHERE datname="
                + literal(created[0])
            ),
            "unmarked",
        )
        size = self.database.size
        measurements = []

        def measured_size(mapping):
            result = size(mapping)
            measurements.append((set(mapping.values()), result))
            return result

        with patch.object(self.database, "size", side_effect=measured_size):
            self.checkpoints.capacity(self.mapping, 0)
        self.assertEqual(measurements[0][0], {*self.mapping.values(), created[0]})
        self.assertEqual(
            self.checkpoints.storage.database_bytes,
            measurements[0][1],
        )
        checkpoint, checksum = self.capture(-1)
        restored = self.checkpoints.restore(checkpoint, checksum)
        self.assertEqual(
            self.database.sql("SELECT count(*) FROM genes", restored["mine"]), "2"
        )

    def test_low_budget_keeps_previous_checkpoint(self):
        key, checksum = self.capture(-1)
        self.plan.value["storage"]["budget_bytes"] = 1
        with self.assertRaisesRegex(RuntimeError, "budget"):
            self.checkpoints.capture(0, self.mapping)
        self.assertEqual(self.journal.snapshot()["checkpoint"], key)
        self.checkpoints.verify(key, checksum)

    def test_retention_preserves_pins_and_latest_two(self):
        first, _ = self.capture(-1)
        self.journal.pin(first)
        second, _ = self.capture(0)
        self.capture(1)
        self.checkpoints.prune()
        self.assertEqual(len(list((self.root / "checkpoints").iterdir())), 3)
        self.journal.pin(first, False)
        self.checkpoints.prune()
        self.assertFalse((self.root / "checkpoints" / first).exists())
        self.assertTrue((self.root / "checkpoints" / second).exists())

    def test_generation_publication_selects_all_databases_together(self):
        self.checkpoints.publish(self.mapping)
        active = json.loads((self.root / "current/databases.json").read_text())
        self.assertEqual(active, self.mapping)
        self.assertTrue((self.root / "current").is_symlink())

    def test_restored_generation_publishes_matching_private_java_properties(self):
        self.plan.value["gradle_properties"] = {
            "target": self.plan.value["target"],
            "databases": ["mine", "items", "profile"],
            "mine_name": "fixture",
            "version": "6.0.0-SNAPSHOT",
            "source_databases": [],
            "properties": {},
        }
        key, checksum = self.capture(-1)
        with patch.dict(os.environ, {"PGPASSWORD": "test-only"}):
            restored = self.checkpoints.restore(key, checksum)
        self.checkpoints.publish(restored)
        properties = (self.root / "current/mine.properties").read_text()
        self.assertIn(
            "db.production.datasource.databaseName=" + restored["mine"] + "\n",
            properties,
        )
        self.assertIn(
            "db.common-tgt-items.datasource.databaseName=" + restored["items"] + "\n",
            properties,
        )
        self.assertNotIn(self.mapping["mine"], properties)


if __name__ == "__main__":
    unittest.main()
