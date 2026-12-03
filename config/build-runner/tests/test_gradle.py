import copy
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from minebuild.gradle import gradle_plan, mine_properties
from test_contract import example_plan


class GradleTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve()
        self.project = self.root / "project.xml"
        self.project.write_text(
            '<project type="bio"><sources><source name="a" type="example"/><source name="b" type="fasta"/><source name="c" type="intermine-items-xml-file"/></sources><post-processing><post-process name="do-sources"/><post-process name="populate-child-features"/></post-processing></project>'
        )
        self.policy = {
            **example_plan(self.root),
            "mine_name": "fixture",
            "version": "6.0.0-SNAPSHOT",
            "sources": {
                "a": {"kind": "items", "live": True, "postprocess": True},
                "b": {"kind": "direct", "live": False, "postprocess": False},
                "c": {"kind": "xml", "live": False, "postprocess": False},
            },
            "postprocesses": {"populate-child-features": "database"},
            "properties": {},
            "source_databases": [],
            "runtime": {
                "gradle": "/opt/gradle/bin/gradle",
                "java_home": "/opt/java/openjdk",
                "repository": str(self.root / "maven"),
                "cache": str(self.root / "cache"),
            },
        }

    def test_expands_actual_source_operations_and_source_postprocessors(self):
        plan = gradle_plan(self.project, self.policy)
        self.assertEqual(
            [stage["name"] for stage in plan["stages"]],
            [
                "build-model",
                "create-profile",
                "retrieve-a",
                "load-a",
                "load-b",
                "retrieve-c",
                "source-post-a",
                "post-populate-child-features",
                "validate",
            ],
        )
        self.assertTrue(plan["stages"][2]["live"])
        self.assertNotIn("live", plan["stages"][3])

    def test_missing_source_declaration_and_search_side_effects_are_refused(self):
        policy = copy.deepcopy(self.policy)
        del policy["sources"]["a"]
        with self.assertRaisesRegex(ValueError, "source"):
            gradle_plan(self.project, policy)
        policy = copy.deepcopy(self.policy)
        policy["postprocesses"]["populate-child-features"] = "search"
        with self.assertRaisesRegex(ValueError, "side effect"):
            gradle_plan(self.project, policy)

    def test_external_file_locations_must_be_fingerprinted(self):
        self.project.write_text(
            '<project type="bio"><sources><source name="a" type="example"><property name="src.data.file" location="/untracked/input.tsv"/></source></sources></project>'
        )
        self.policy["sources"] = {"a": self.policy["sources"]["a"]}
        with self.assertRaisesRegex(ValueError, "input"):
            gradle_plan(self.project, self.policy)

    def test_write_aliases_cannot_be_overridden(self):
        self.policy["properties"]["db.production.datasource.serverName"] = "production"
        with self.assertRaisesRegex(ValueError, "reserved"):
            gradle_plan(self.project, self.policy)

    def test_external_symlink_into_inputs_is_not_an_immutable_location(self):
        with tempfile.TemporaryDirectory() as external:
            source = self.root / "data.tsv"
            source.write_text("fixture")
            link = Path(external).resolve() / "linked.tsv"
            link.symlink_to(source)
            self.project.write_text(
                '<project type="bio"><sources><source name="a" type="example">'
                f'<property name="src.data.file" location="{link}"/>'
                "</source></sources></project>"
            )
            self.policy["sources"] = {"a": self.policy["sources"]["a"]}
            with self.assertRaisesRegex(ValueError, "symlink"):
                gradle_plan(self.project, self.policy)

    def test_property_key_cannot_inject_another_connection_setting(self):
        self.policy["properties"][
            "project.title\ndb.production.datasource.serverName"
        ] = "bad"
        with self.assertRaisesRegex(ValueError, "property"):
            gradle_plan(self.project, self.policy)

    def test_generation_properties_use_private_targets_and_read_only_sources(self):
        self.policy["source_databases"] = ["sgd"]
        self.policy["properties"] = {
            "db.sgd.datasource.serverName": "source.example.test",
            "db.sgd.datasource.databaseName": "sgd",
            "db.sgd.datasource.user": "reader",
            "db.sgd.datasource.password": {"env": "SOURCE_PASSWORD"},
        }
        with patch.dict(
            os.environ,
            {
                "PGPASSWORD": "private-password",
                "SOURCE_PASSWORD": "secret\\with\nnewline",
            },
        ):
            properties = mine_properties(
                self.policy,
                {"mine": "new_mine", "items": "new_items", "profile": "new_profile"},
            )
        self.assertEqual(
            properties["db.production.datasource.databaseName"], "new_mine"
        )
        self.assertEqual(
            properties["db.common-tgt-items.datasource.databaseName"], "new_items"
        )
        self.assertEqual(properties["db.production.datasource.serverName"], "127.0.0.1")
        self.assertEqual(properties["db.sgd.datasource.readOnly"], "true")
        self.assertEqual(
            properties["db.sgd.datasource.dataSource.options"],
            "-c default_transaction_read_only=on",
        )
        self.assertEqual(
            properties["db.sgd.datasource.password"], "secret\\with\nnewline"
        )


if __name__ == "__main__":
    unittest.main()
