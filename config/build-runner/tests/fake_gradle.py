#!/usr/bin/env python3
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

cache = Path(os.environ["GRADLE_USER_HOME"])
if sys.argv[sys.argv.index("--gradle-user-home") + 1] != str(cache):
    raise RuntimeError("Private Gradle home mismatch")
registry = cache / "daemon"
if "--stop" in sys.argv:
    (cache.parent / "stop-called").touch()
    pid = registry / "worker.pid"
    if pid.exists():
        try:
            os.kill(int(pid.read_text()), signal.SIGTERM)
        except ProcessLookupError:
            pid.unlink(missing_ok=True)
    sys.exit(0)
if (registry / "foreign-registry").exists():
    raise RuntimeError("Copied a foreign daemon registry")
registry.mkdir(exist_ok=True)
worker = subprocess.Popen(
    [sys.executable, "-c", "import time; time.sleep(60)"],
    start_new_session=True,
    close_fds=True,
)
(registry / "worker.pid").write_text(str(worker.pid))
(cache.parent / "ready").touch()
time.sleep(60)
