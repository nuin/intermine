import importlib.util
import os
import unittest
from pathlib import Path
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location(
    "benchmark", Path(__file__).with_name("benchmark.py")
)
benchmark = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(benchmark)


class BenchmarkIsolationTests(unittest.TestCase):
    def test_ambient_database_routes_and_tokens_are_removed(self):
        with patch.dict(
            os.environ,
            {
                "PGHOSTADDR": "198.51.100.10",
                "PGSERVICE": "production",
                "PGSERVICEFILE": "/private/services",
                "INTERMINE_BENCHMARK_TOKEN": "production-token",
                "PATH": "/usr/bin",
            },
            clear=True,
        ):
            environment = benchmark.local_environment("local-password")
        for name in [
            "PGHOSTADDR",
            "PGSERVICE",
            "PGSERVICEFILE",
            "INTERMINE_BENCHMARK_TOKEN",
        ]:
            self.assertNotIn(name, environment)
        self.assertEqual(environment["PGHOST"], "127.0.0.1")
        self.assertEqual(environment["PGPASSWORD"], "local-password")
        self.assertEqual(environment["PATH"], "/usr/bin")

    def test_unknown_snapshot_cannot_use_october_expectations(self):
        with self.assertRaisesRegex(ValueError, "snapshot"):
            benchmark.require_snapshot("0" * 64)

    def test_empty_non_lookup_result_cannot_become_initial_baseline(self):
        reference = {
            "modelSha256": "model",
            "queries": [{"id": "go", "rowCount": 21, "sha256": "expected"}],
        }
        report = {
            "mine": {"modelSha256": "model"},
            "queries": [{"id": "go", "rowCount": 0, "sha256": "empty"}],
        }
        with self.assertRaisesRegex(ValueError, "snapshot reference"):
            benchmark.validate_reference(report, reference)


if __name__ == "__main__":
    unittest.main()
