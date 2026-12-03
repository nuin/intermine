import json
import os
import signal
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from minebuild.process import Execution, process_group_exists, run_command


class ProcessTests(unittest.TestCase):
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
