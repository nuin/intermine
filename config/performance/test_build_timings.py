import importlib.util
import unittest
from pathlib import Path

SPEC = importlib.util.spec_from_file_location(
    "build_timings", Path(__file__).with_name("build-timings.py")
)
timings = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(timings)


class BuildTimingTests(unittest.TestCase):
    def test_actions_are_ranked_without_counting_the_summary_twice(self):
        report = timings.parse_actions(
            "action sgd took 10 seconds\n"
            "action children took 30 seconds\n"
            "action name                  time in seconds\n"
            "sgd                          10\n"
            "children                     30\n"
            "total                        40\n"
        )
        self.assertEqual(report["totalSeconds"], 40)
        self.assertEqual(report["actions"][0]["name"], "children")
        self.assertEqual(report["actions"][0]["sharePercent"], 75)
        self.assertEqual(len(report["actions"]), 2)

    def test_incomplete_or_inconsistent_logs_are_rejected(self):
        for log in [
            "action sgd took 10 seconds\n",
            "action sgd took 10 seconds\ntotal 20\n",
            "total 20\n",
        ]:
            with self.subTest(log=log), self.assertRaises(ValueError):
                timings.parse_actions(log)

    def test_concatenated_or_retried_actions_are_not_silently_combined(self):
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            timings.parse_actions(
                "action sgd took 10 seconds\naction sgd took 20 seconds\ntotal 30\n"
            )


if __name__ == "__main__":
    unittest.main()
