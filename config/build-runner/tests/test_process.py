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
from minebuild.ownership import TOKEN_VARIABLE
from minebuild.process import (
    Execution,
    assert_stopped,
    process_group_exists,
    run_command,
    terminate,
)


class ProcessTests(unittest.TestCase):
    def test_cleanup_does_not_signal_a_reaped_leaders_group(self):
        def group_probe(group, action):
            self.assertEqual(
                action, 0, "Only existence checks are safe after ownership ends"
            )
            raise ProcessLookupError()

        with subprocess.Popen(
            [sys.executable, "-c", "pass"], start_new_session=True
        ) as process:
            process.wait(timeout=5)
            with patch("minebuild.process.os.killpg", side_effect=group_probe):
                terminate(process, uuid.uuid4().hex)

    def assert_group_stops(self, group):
        deadline = time.monotonic() + 5
        while process_group_exists(group) and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertFalse(process_group_exists(group))

    def orphan_command(self):
        return [
            sys.executable,
            "-c",
            (
                "import pathlib,subprocess,sys,time; "
                "p=subprocess.Popen([sys.executable,'-c','import time; time.sleep(60)'], "
                "start_new_session=True,close_fds=True); "
                "pathlib.Path('worker.pid').write_text(str(p.pid)); time.sleep(0.2)"
            ),
        ]

    def test_successful_leader_cannot_leave_detached_worker(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            execution = Execution(root, dict(os.environ), (), lambda: None, 5)
            with self.assertRaisesRegex(RuntimeError, "background processes"):
                run_command(self.orphan_command(), execution, "stage")
            self.assert_group_stops(int((root / "worker.pid").read_text()))

    def test_resume_cleans_owned_detached_worker_after_leader_is_gone(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            attempt = root / "attempts/stage"
            attempt.mkdir(parents=True)
            token = uuid.uuid4().hex
            with subprocess.Popen(
                self.orphan_command(),
                cwd=attempt,
                start_new_session=True,
                env={**os.environ, TOKEN_VARIABLE: token},
            ) as process:
                process.wait(timeout=5)
                (attempt / "process.json").write_text(
                    json.dumps({"group": process.pid, "token": token})
                )
            worker = int((attempt / "worker.pid").read_text())
            try:
                self.assertTrue(process_group_exists(worker))
                assert_stopped(root)
                self.assert_group_stops(worker)
            finally:
                if process_group_exists(worker):
                    os.killpg(worker, signal.SIGKILL)

    def test_timeout_stops_detached_worker_but_preserves_unrelated_process(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            marker = root / "writes"
            worker = root / "worker.py"
            worker.write_text(
                "import time\n"
                f"with open({str(marker)!r}, 'ab', buffering=0) as stream:\n"
                "    while True:\n"
                "        stream.write(b'x')\n"
                "        time.sleep(0.05)\n"
            )
            leader = root / "leader.py"
            leader.write_text(
                "import pathlib,subprocess,sys,time\n"
                f"p = subprocess.Popen([sys.executable, {str(worker)!r}], start_new_session=True, close_fds=True)\n"
                "pathlib.Path('worker.pid').write_text(str(p.pid))\n"
                "time.sleep(60)\n"
            )
            with subprocess.Popen(
                [sys.executable, "-c", "import time; time.sleep(60)"]
            ) as unrelated:
                try:
                    execution = Execution(root, dict(os.environ), (), lambda: None, 2)
                    with self.assertRaises(TimeoutError):
                        run_command([sys.executable, str(leader)], execution, "timeout")
                    self.assertTrue(marker.exists())
                    size = marker.stat().st_size
                    time.sleep(0.3)
                    self.assertEqual(size, marker.stat().st_size)
                    self.assertIsNone(unrelated.poll())
                finally:
                    unrelated.terminate()
                    pid = root / "worker.pid"
                    if pid.exists():
                        try:
                            os.kill(int(pid.read_text()), signal.SIGKILL)
                        except ProcessLookupError:
                            pass

    def test_timeout_stops_term_resistant_descendant_after_leader_exits(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            child = root / "writer.py"
            marker = root / "writes"
            child.write_text(
                "import signal,time\n"
                "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
                f"with open({str(marker)!r}, 'ab', buffering=0) as stream:\n"
                "    while True:\n"
                "        stream.write(b'x')\n"
                "        time.sleep(0.05)\n"
            )
            leader = root / "leader.py"
            leader.write_text(
                "import subprocess,sys,time\n"
                f"subprocess.Popen([sys.executable, {str(child)!r}])\n"
                "time.sleep(60)\n"
            )
            execution = Execution(root, dict(os.environ), (), lambda: None, 2)
            try:
                with self.assertRaises(TimeoutError):
                    run_command([sys.executable, str(leader)], execution, "timeout")
                self.assertTrue(marker.exists())
                size = marker.stat().st_size
                time.sleep(0.3)
                self.assertEqual(size, marker.stat().st_size)
                group = json.loads((root / "process.json").read_text())["group"]
                self.assertFalse(process_group_exists(group))
            finally:
                record = root / "process.json"
                if record.exists():
                    group = json.loads(record.read_text())["group"]
                    if process_group_exists(group):
                        os.killpg(group, signal.SIGKILL)
