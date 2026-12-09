import os
import signal
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def cleanup_signals():
    previous = {
        action: signal.signal(action, signal.SIG_IGN)
        for action in (signal.SIGTERM, signal.SIGINT)
    }
    try:
        yield
    finally:
        for action, handler in previous.items():
            signal.signal(action, handler)


def leader_finished(process):
    # WNOWAIT reserves the child's PID until its group has been drained.
    return (
        os.waitid(os.P_PID, process.pid, os.WEXITED | os.WNOHANG | os.WNOWAIT)
        is not None
    )


def group_alive(group):
    if not sys.platform.startswith("linux"):
        result = subprocess.run(
            ["ps", "ax", "-o", "pgid=,stat="],
            capture_output=True,
            text=True,
            check=True,
        )
        return any(
            fields[0] == str(group) and not fields[1].startswith("Z")
            for line in result.stdout.splitlines()
            if (fields := line.split())
        )
    for directory in Path("/proc").iterdir():
        if not directory.name.isdigit():
            continue
        try:
            fields = (directory / "stat").read_text().rsplit(")", 1)[1].split()
            if fields[2] == str(group) and fields[0] not in ("Z", "X"):
                return True
        except (FileNotFoundError, ProcessLookupError):
            continue
    return False
