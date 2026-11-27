import hashlib
import importlib.util
import tempfile
import unittest
from pathlib import Path

SPEC = importlib.util.spec_from_file_location(
    "manage", Path(__file__).with_name("manage.py")
)
manage = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(manage)


class LocalSetupTests(unittest.TestCase):
    def test_archive_bytes_must_match_named_checksum(self):
        with tempfile.TemporaryDirectory() as directory:
            archive = Path(directory) / "mine.dump"
            checksum = archive.with_suffix(".sha256")
            archive.write_bytes(b"PGDMPfixture")
            expected = hashlib.sha256(archive.read_bytes()).hexdigest()
            checksum.write_text(expected + "  mine.dump\n")
            self.assertEqual(manage.verify_archive(archive, checksum), expected)
            archive.write_bytes(b"PGDMPchanged")
            with self.assertRaisesRegex(ValueError, "checksum"):
                manage.verify_archive(archive, checksum)
            checksum.write_text(expected + "  other.dump\n")
            with self.assertRaisesRegex(ValueError, "filename"):
                manage.verify_archive(archive, checksum)

    def test_invalid_archive_header_or_checksum_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            archive = Path(directory) / "mine.dump"
            checksum = archive.with_suffix(".sha256")
            archive.write_bytes(b"not a postgres archive")
            checksum.write_text(
                hashlib.sha256(archive.read_bytes()).hexdigest() + "  mine.dump\n"
            )
            with self.assertRaisesRegex(ValueError, "PostgreSQL"):
                manage.verify_archive(archive, checksum)
            checksum.write_text("not-a-hash")
            with self.assertRaisesRegex(ValueError, "checksum"):
                manage.verify_archive(archive, checksum)

    def test_local_credentials_are_private_and_never_overwritten(self):
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory)
            manage.initialize(state)
            original = (state / ".env").read_bytes()
            self.assertEqual((state / ".env").stat().st_mode & 0o777, 0o600)
            self.assertIn(b"TESTMINE_DB_PASSWORD=", original)
            with self.assertRaises(FileExistsError):
                manage.initialize(state)
            self.assertEqual((state / ".env").read_bytes(), original)

    def test_restore_refuses_nonempty_database(self):
        manage.require_empty_database("0\n")
        for count in ["1\n", "290", "", "oops"]:
            with self.subTest(count=count), self.assertRaises(ValueError):
                manage.require_empty_database(count)


if __name__ == "__main__":
    unittest.main()
