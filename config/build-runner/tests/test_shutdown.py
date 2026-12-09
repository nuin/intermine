import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from minebuild.locks import locked
from minebuild.ownership import TOKEN_VARIABLE, signal_owned
from minebuild.process import (
    Execution,
    assert_stopped,
    process_group_exists,
    run_command,
)


class ShutdownTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.addCleanup(self.stop_fixture)

    def stop_fixture(self):
        path = self.root / "process.json"
        if path.exists():
            group = json.loads(path.read_text())["group"]
            if process_group_exists(group):
                os.killpg(group, signal.SIGKILL)

    def test_timeout_stops_env_clearing_term_resistant_leader(self):
        command = [
            "/usr/bin/env",
            "-i",
            sys.executable,
            "-c",
            "import signal,time; signal.signal(signal.SIGTERM,signal.SIG_IGN); time.sleep(60)",
        ]
        with locked([self.root / "lock"]) as descriptors:
            execution = Execution(
                self.root, dict(os.environ), descriptors, lambda: None, 1
            )
            with self.assertRaises(TimeoutError):
                run_command(command, execution, "stage")
        with locked([self.root / "lock"]):
            self.assertTrue(
                json.loads((self.root / "process.json").read_text())["stopped"]
            )

    def test_exited_leader_cannot_leave_same_group_env_clearing_worker(self):
        command = [
            sys.executable,
            "-c",
            "import subprocess,sys; subprocess.Popen([sys.executable,'-c','import time; time.sleep(60)'],env={})",
        ]
        execution = Execution(self.root, dict(os.environ), (), lambda: None, 5)
        with self.assertRaisesRegex(RuntimeError, "background processes"):
            run_command(command, execution, "stage")
        group = json.loads((self.root / "process.json").read_text())["group"]
        self.assertFalse(process_group_exists(group))

    def test_verified_cleanup_ignores_reused_unrelated_group(self):
        attempt = self.root / "attempts/old"
        attempt.mkdir(parents=True)
        with subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(60)"],
            start_new_session=True,
        ) as unrelated:
            try:
                (attempt / "process.json").write_text(
                    json.dumps(
                        {
                            "group": unrelated.pid,
                            "token": uuid.uuid4().hex,
                            "stopped": True,
                        }
                    )
                )
                assert_stopped(self.root)
                self.assertIsNone(unrelated.poll())
            finally:
                unrelated.terminate()

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux pidfd required")
    def test_linux_cleanup_signals_pidfd_instead_of_reusable_pid(self):
        token = uuid.uuid4().hex
        with subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(60)"],
            env={**os.environ, TOKEN_VARIABLE: token},
        ) as worker:
            try:
                with patch(
                    "minebuild.ownership.os.kill",
                    side_effect=AssertionError("numeric PID signal"),
                ):
                    signal_owned(token)
                worker.wait(timeout=5)
            finally:
                if worker.poll() is None:
                    worker.kill()

    def wait_for(self, path, process):
        deadline = time.monotonic() + 10
        while not path.exists():
            self.assertIsNone(process.poll())
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.05)

    def test_second_signal_cannot_abort_cleanup_or_leave_lock_held(self):
        worker = self.root / "worker.py"
        worker.write_text(
            "import pathlib,signal,time\n"
            "signal.signal(signal.SIGTERM,lambda *_:pathlib.Path('term-received').touch())\n"
            "pathlib.Path('ready').touch()\n"
            "while True: time.sleep(0.05)\n"
        )
        controller = Path(__file__).with_name("signal_controller.py")
        with subprocess.Popen(
            [sys.executable, str(controller), str(self.root), str(worker)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        ) as process:
            try:
                self.wait_for(self.root / "ready", process)
                process.send_signal(signal.SIGTERM)
                self.wait_for(self.root / "term-received", process)
                process.send_signal(signal.SIGTERM)
                process.wait(timeout=25)
                with locked([self.root / "lock"]):
                    self.assertEqual(process.returncode, 130)
            finally:
                if process.poll() is None:
                    process.kill()
