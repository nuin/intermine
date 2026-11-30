import hashlib
import io
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import cdn


class LocalCdnTests(unittest.TestCase):
    def make_archive(self, root):
        archive = root / "cdn.tar.gz"
        with tarfile.open(archive, "w:gz") as output:
            for name in ["js/jquery/jquery.js", "css/font-awesome/4.1.0/font.css"]:
                entry = tarfile.TarInfo(f"CDN-{cdn.REVISION}/{name}")
                content = b"local browser asset"
                entry.size = len(content)
                output.addfile(entry, io.BytesIO(content))
            alias = tarfile.TarInfo(f"CDN-{cdn.REVISION}/css/font-awesome/4.x")
            alias.type = tarfile.SYMTYPE
            alias.linkname = "4.1.0"
            output.addfile(alias)
        return archive

    def test_packages_assets_and_font_alias_as_regular_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive = self.make_archive(root)
            digest = hashlib.sha256(archive.read_bytes()).hexdigest()
            with patch.object(cdn, "SHA256", digest):
                cdn.install(archive, root / "cdn")
            self.assertEqual(
                (root / "cdn/css/font-awesome/4.x/font.css").read_bytes(),
                b"local browser asset",
            )
            self.assertFalse((root / "cdn/css/font-awesome/4.x").is_symlink())
            cdn.verify_references(
                "head.js.all.Ab=CDN/js/jquery/jquery.js\n"
                "head.css.all.C=CDN/css/font-awesome/4.x/font.css\n",
                root / "cdn",
            )

    def test_changed_archive_is_rejected_before_installation(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive = self.make_archive(root)
            with self.assertRaisesRegex(ValueError, "checksum"):
                cdn.install(archive, root / "cdn")
            self.assertFalse((root / "cdn").exists())

    def test_missing_configured_assets_fail_the_build(self):
        with (
            tempfile.TemporaryDirectory() as directory,
            self.assertRaisesRegex(ValueError, "missing.js"),
        ):
            cdn.verify_references(
                "head.js.results.TABLES = CDN/js/missing.js\n", Path(directory)
            )


if __name__ == "__main__":
    unittest.main()
