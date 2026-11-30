"""Exercise preservation guards against the disposable intermine-yeastmine-guard-check container."""

import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import manage


def fixture_sql(sql, database="yeastmine_test_profile"):
    return subprocess.run(
        [
            "docker",
            "exec",
            "intermine-yeastmine-guard-check",
            "psql",
            "-X",
            "-U",
            "postgres",
            "-d",
            database,
            "-Atq",
            "-v",
            "ON_ERROR_STOP=1",
            "-c",
            sql,
        ],
        check=True,
        capture_output=True,
        text=True,
    ).stdout


class ProfilePreservationTests(unittest.TestCase):
    def test_existing_view_and_sequence_block_profile_creation(self):
        for create, drop in [
            ("CREATE VIEW preserve_me AS SELECT 1 AS value", "DROP VIEW preserve_me"),
            ("CREATE SEQUENCE serial", "DROP SEQUENCE serial"),
        ]:
            with self.subTest(create=create):
                fixture_sql(create)
                try:
                    with (
                        tempfile.TemporaryDirectory() as directory,
                        patch.object(manage, "STATE", Path(directory)),
                        patch.object(manage, "database_sql", side_effect=fixture_sql),
                        patch.object(
                            manage,
                            "run_builder",
                            side_effect=AssertionError(
                                "Destructive profile builder was invoked"
                            ),
                        ),
                        self.assertRaisesRegex(ValueError, "empty local database"),
                    ):
                        manage.initialize_profile()
                finally:
                    fixture_sql(drop)


if __name__ == "__main__":
    unittest.main()
