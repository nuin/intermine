import unittest

import prepare
import supervise


class IsolationTests(unittest.TestCase):
    def test_flymine_requires_successful_completion_and_no_active_work(self):
        complete = "[2026-12-02T00:00:00Z] BUILD_RELEASE_DONE v1-2026-11 rc3\nBUILD_RELEASE_EXIT=0\n"
        self.assertTrue(supervise.flymine_complete(complete, False))
        self.assertFalse(supervise.flymine_complete(complete, True))
        self.assertFalse(supervise.flymine_complete("BUILD_RELEASE_EXIT=0", False))
        self.assertFalse(
            supervise.flymine_complete(complete + "new build starting\n", False)
        )
        self.assertFalse(
            supervise.flymine_complete(complete.replace("EXIT=0", "EXIT=1"), False)
        )
        self.assertFalse(
            supervise.flymine_complete(complete.replace("rc3", "rc2"), False)
        )

    def test_capacity_requires_both_memory_and_disk(self):
        self.assertTrue(supervise.capacity_ready(28 * 2**30, 100 * 2**30))
        self.assertFalse(supervise.capacity_ready(27 * 2**30, 100 * 2**30))
        self.assertFalse(supervise.capacity_ready(28 * 2**30, 50 * 2**30))

    def test_all_writable_aliases_use_private_database(self):
        config = prepare.properties(
            {
                "SGD_DB_HOST": "source.example.test",
                "SGD_DB_PORT": "5432",
                "SGD_DB_NAME": "sgd",
                "SGD_DB_USER": "reader",
                "SGD_DB_PASSWORD": "source-test",
            },
            "local-test",
        )
        for alias, database in [
            ("production", "yeastmine_java21"),
            ("common-tgt-items", "yeastmine_java21_items"),
            ("userprofile-production", "yeastmine_java21_profile"),
        ]:
            self.assertEqual("database", config[f"db.{alias}.datasource.serverName"])
            self.assertEqual(database, config[f"db.{alias}.datasource.databaseName"])
            self.assertEqual("local-test", config[f"db.{alias}.datasource.password"])
        self.assertEqual("true", config["db.sgd.datasource.readOnly"])
        self.assertEqual(
            "-c default_transaction_read_only=on",
            config["db.sgd.datasource.dataSource.options"],
        )


if __name__ == "__main__":
    unittest.main()
