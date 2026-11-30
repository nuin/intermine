import importlib.util
import tempfile
import unittest
from pathlib import Path

SPEC = importlib.util.spec_from_file_location(
    "runtime", Path(__file__).with_name("runtime.py")
)
runtime = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(runtime)


class RuntimeTests(unittest.TestCase):
    def test_prepared_model_must_match_database(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "model.xml"
            path.write_text('<model name="genomic"><class name="Gene"/></model>')
            with self.assertRaisesRegex(ValueError, "database model"):
                runtime.validate_database_model(
                    path, '<model name="genomic"><class name="Protein"/></model>'
                )

    def test_obsolete_model_classes_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            model = root / "model.xml"
            model.write_text(
                '<model name="genomic" package="org.intermine.model.bio"><class name="Gene"/></model>'
            )
            classes = root / "classes/org/intermine/model/bio"
            classes.mkdir(parents=True)
            (classes / "Gene.class").write_bytes(b"compiled fixture")
            (classes / "Obsolete.class").write_bytes(b"compiled stale fixture")
            with self.assertRaisesRegex(ValueError, "model classes"):
                runtime.validate_model_classes(model, root / "classes")

    def test_generated_interface_shadow_is_part_of_model(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            model = root / "model.xml"
            model.write_text(
                '<model name="genomic" package="org.intermine.model.bio"><class name="Gene" is-interface="true"/></model>'
            )
            classes = root / "classes/org/intermine/model/bio"
            classes.mkdir(parents=True)
            for name in ["Gene.class", "GeneShadow.class"]:
                (classes / name).write_bytes(b"compiled fixture")
            runtime.validate_model_classes(model, root / "classes")

    def test_damaged_tomcat_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "tomcat.zip"
            path.write_bytes(b"damaged archive")
            with self.assertRaisesRegex(ValueError, "checksum"):
                runtime.validate_tomcat(path)

    def test_rebuild_keeps_existing_admin_password(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "admin-profile.xml"
            path.write_text(
                '<userprofiles><userprofile password="existing-local-password"/></userprofiles>'
            )
            self.assertEqual(runtime.admin_password(path), "existing-local-password")

    def test_only_stored_genomic_model_is_accepted(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "model.xml"
            for xml in [
                "<model name='testmodel'/>",
                "<model name='genomic' package='wrong'/>",
            ]:
                path.write_text(xml)
                with self.assertRaises(ValueError):
                    runtime.validate_model(path)
            path.write_text(
                "<model name='genomic' package='org.intermine.model.bio'><class name='Gene'/></model>"
            )
            runtime.validate_model(path)

    def test_properties_have_only_local_connections(self):
        props = runtime.local_properties("secret", "admin-secret")
        self.assertIn("datasource.serverName=database", props)
        self.assertIn("datasource.databaseName=yeastmine_test\n", props)
        self.assertIn("datasource.databaseName=yeastmine_test_profile", props)
        self.assertNotIn("amazonaws", props)
        for password in ["bad\nproperty=true", "bad\\password"]:
            with self.assertRaises(ValueError):
                runtime.local_properties(password, "admin-secret")


if __name__ == "__main__":
    unittest.main()
