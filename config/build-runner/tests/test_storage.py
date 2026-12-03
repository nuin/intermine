import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from minebuild.storage import Storage


class StorageTests(unittest.TestCase):
    def test_temporary_file_disappearing_during_scan_is_not_a_build_failure(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "stable").write_bytes(b"12345")
            vanished = root / "vanished"
            vanished.write_bytes(b"abc")
            original = Path.stat
            original_lstat = Path.lstat
            original_is_file = Path.is_file

            def racing_stat(path, *args, **kwargs):
                if path == vanished:
                    vanished.unlink(missing_ok=True)
                return original(path, *args, **kwargs)

            def racing_lstat(path, *args, **kwargs):
                if path == vanished:
                    vanished.unlink(missing_ok=True)
                return original_lstat(path, *args, **kwargs)

            storage = Storage(root, {"reserve_bytes": 10, "budget_bytes": 100})
            with (
                patch.object(Path, "stat", racing_stat),
                patch.object(Path, "lstat", racing_lstat),
                patch.object(
                    Path,
                    "is_file",
                    lambda path: True if path == vanished else original_is_file(path),
                ),
            ):
                self.assertEqual(storage.used(), 5)
