import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from minebuild.journal import Journal
from minebuild.locks import locked
from minebuild.plan import Plan


def example_plan(root):
    return {
        "version": 1,
        "target": {"host": "127.0.0.1", "port": 55497, "user": "builder"},
        "databases": ["mine", "items", "profile"],
        "inputs": [str(root / "input")],
        "storage": {"reserve_bytes": 1048576, "budget_bytes": 100000000},
        "stages": [
            {"name": "convert", "command": ["true"], "effect": "database"},
            {"name": "load", "command": ["true"], "effect": "database"},
        ],
    }


class ContractTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve()
        (self.root / "input").mkdir()
        (self.root / "input/genes.tsv").write_text("A\tB\n")

    def plan(self, value=None):
        path = self.root / "plan.json"
        path.write_text(json.dumps(value or example_plan(self.root)))
        return Plan.load(path)

    def test_input_content_and_new_files_change_fingerprint(self):
        plan = self.plan()
        original = plan.fingerprint()
        (self.root / "input/genes.tsv").write_text("A\tC\n")
        self.assertNotEqual(original, plan.fingerprint())
        changed = plan.fingerprint()
        (self.root / "input/more.tsv").write_text("D\tE\n")
        self.assertNotEqual(changed, plan.fingerprint())

    def test_storage_budget_can_be_raised_without_invalidating_data(self):
        plan = self.plan()
        original = plan.fingerprint()
        plan.value["storage"]["budget_bytes"] *= 2
        self.assertEqual(original, plan.fingerprint())

    def test_symlink_inputs_are_rejected(self):
        (self.root / "input/link").symlink_to(self.root / "plan.json")
        with self.assertRaisesRegex(ValueError, "symlink"):
            self.plan().fingerprint()

    def test_symlink_ancestor_cannot_hide_input_changes(self):
        (self.root / "linked").symlink_to(self.root / "input", target_is_directory=True)
        value = example_plan(self.root)
        value["inputs"] = [str(self.root / "linked/genes.tsv")]
        with self.assertRaisesRegex(ValueError, "symlink"):
            self.plan(value).fingerprint()

    def test_invalid_stage_timeout_is_rejected(self):
        for value in (0, -1, "30", float("nan")):
            plan = example_plan(self.root)
            plan["stages"][0]["timeout_seconds"] = value
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.plan(plan)

    def test_unsafe_or_duplicate_names_are_rejected(self):
        for name in ["../escape", "convert", "a/b", "a,b", ""]:
            with self.subTest(name=name):
                value = example_plan(self.root)
                value["stages"][1]["name"] = name
                with self.assertRaises(ValueError):
                    self.plan(value)

    def test_undeclared_effect_and_remote_rds_are_rejected(self):
        value = example_plan(self.root)
        value["stages"][0]["effect"] = "unknown"
        with self.assertRaises(ValueError):
            self.plan(value)
        value = example_plan(self.root)
        value["target"]["host"] = "production.abc.rds.amazonaws.com"
        with self.assertRaises(ValueError):
            self.plan(value)

    def test_reopened_journal_does_not_promote_running_stage(self):
        path = self.root / "journal.sqlite"
        with Journal(path) as journal:
            journal.initialize("run-test", "fingerprint")
            journal.complete(-1, "initial", "hash0")
            journal.begin(0, "attempt-1")
            journal.complete(0, "checkpoint-1", "hash1")
            journal.begin(1, "attempt-2")
        with Journal(path) as journal:
            snapshot = journal.snapshot()
            self.assertEqual(snapshot["completed"], 0)
            self.assertEqual(snapshot["checkpoint"], "checkpoint-1")
            self.assertEqual(snapshot["state"], "running")
            self.assertEqual(len(journal.attempts()), 2)

    def test_completion_cannot_skip_stage(self):
        with Journal(self.root / "journal.sqlite") as journal:
            journal.initialize("run-test", "fingerprint")
            with self.assertRaises(ValueError):
                journal.complete(2, "bad", "hash")
            self.assertEqual(journal.snapshot()["completed"], -1)

    def test_second_writer_cannot_take_lock(self):
        path = self.root / "writer.lock"
        with locked([path]) as descriptors:
            self.assertEqual(len(descriptors), 1)
            with self.assertRaisesRegex(RuntimeError, "locked"):
                with locked([path]):
                    self.fail("second writer acquired lock")
        with locked([path]):
            self.assertTrue(path.exists())


if __name__ == "__main__":
    unittest.main()
