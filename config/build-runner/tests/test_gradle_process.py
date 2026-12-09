import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

SUITE = Path(__file__).resolve().parents[1]


class GradleProcessTests(unittest.TestCase):
    def test_sigterm_stops_daemon_using_preserved_private_home(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            project = root / "project"
            project.mkdir()
            (project / "project.xml").write_text("<project/>")
            cache = root / "seed"
            cache.mkdir()
            (cache / "daemon").mkdir()
            (cache / "daemon/foreign-registry").write_text("do not copy")
            dependency = Path("caches/modules-2/files-2.1/example/daemon")
            (cache / dependency).mkdir(parents=True)
            (cache / dependency / "artifact.jar").write_bytes(b"offline dependency")
            gradle = root / "gradle"
            gradle.write_bytes((SUITE / "tests/fake_gradle.py").read_bytes())
            gradle.chmod(0o700)
            properties = root / "mine.properties"
            properties.write_text("test=true\n")
            attempt = root / "attempt"
            attempt.mkdir()
            policy = {
                "mine_name": "test",
                "version": "test",
                "runtime": {
                    "gradle": str(gradle),
                    "cache": str(cache),
                    "java_home": str(root),
                    "repository": str(root),
                },
            }
            environment = {
                **os.environ,
                "MINE_BUILD_PROPERTIES": str(properties),
                "MINE_BUILD_DATABASES": "{}",
            }
            with (root / "adapter.log").open("w") as log:
                process = subprocess.Popen(
                    [
                        sys.executable,
                        str(SUITE / "minebuild/gradle_step.py"),
                        str(project / "project.xml"),
                        json.dumps(policy),
                        "load",
                    ],
                    env=environment,
                    cwd=attempt,
                    stdout=log,
                    stderr=log,
                    start_new_session=True,
                )
                try:
                    deadline = time.monotonic() + 10
                    while not list(attempt.glob("*/ready")):
                        self.assertIsNone(
                            process.poll(), (root / "adapter.log").read_text()
                        )
                        self.assertLess(time.monotonic(), deadline)
                        time.sleep(0.05)
                    private = next(attempt.glob("*/ready")).parent
                    process.send_signal(signal.SIGTERM)
                    process.wait(timeout=10)
                    self.assertTrue((private / "stop-called").exists())
                    self.assertTrue((private / "gradle-cache").is_dir())
                    self.assertFalse(
                        (private / "gradle-cache/daemon/foreign-registry").exists()
                    )
                    self.assertTrue((cache / "daemon/foreign-registry").exists())
                    self.assertEqual(
                        (
                            private / "gradle-cache" / dependency / "artifact.jar"
                        ).read_bytes(),
                        b"offline dependency",
                    )
                    worker = int(
                        (private / "gradle-cache/daemon/worker.pid").read_text()
                    )
                    deadline = time.monotonic() + 5
                    while True:
                        try:
                            os.kill(worker, 0)
                        except ProcessLookupError:
                            break
                        self.assertLess(
                            time.monotonic(), deadline, "Private daemon survived --stop"
                        )
                        time.sleep(0.05)
                finally:
                    if process.poll() is None:
                        process.kill()
                        process.wait()
                    try:
                        os.killpg(process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    for pid in attempt.glob("*/gradle-cache/daemon/worker.pid"):
                        try:
                            os.kill(int(pid.read_text()), signal.SIGKILL)
                        except ProcessLookupError:
                            pass
