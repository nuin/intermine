import os
import signal
import subprocess
import sys
import time
from pathlib import Path

TOKEN_VARIABLE = "MINE_BUILD_PROCESS_TOKEN"


def linux_identity_once(pid, token):
    directory = Path("/proc") / str(pid)
    try:
        if directory.stat().st_uid != os.getuid():
            return None
        fields = (directory / "stat").read_text().rsplit(")", 1)[1].split()
        if fields[0] == "Z":
            return None
        environment = (directory / "environ").read_bytes().split(b"\0")
        if (TOKEN_VARIABLE + "=" + token).encode() in environment:
            return fields[19]
    except (FileNotFoundError, ProcessLookupError):
        return None
    return None


def linux_identity(pid, token):
    for retry in range(5):
        try:
            return linux_identity_once(pid, token)
        except PermissionError:
            # /proc can revoke environ access while a task is exiting.
            if retry == 4:
                raise
            time.sleep(0.02)


def posix_processes(token, pid=None):
    selector = ["axeww"] if pid is None else ["eww", "-p", str(pid)]
    result = subprocess.run(
        ["ps", *selector, "-o", "pid=,uid=,stat=,lstart=,command="],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode and (pid is None or result.returncode != 1):
        raise RuntimeError("Cannot inspect build process ownership")
    owned = []
    for line in result.stdout.splitlines():
        fields = line.split(maxsplit=8)
        if (
            len(fields) < 9
            or fields[1] != str(os.getuid())
            or fields[2].startswith("Z")
        ):
            continue
        if TOKEN_VARIABLE + "=" + token in fields[8].split():
            owned.append((int(fields[0]), " ".join(fields[3:8])))
    return owned


def identity(pid, token):
    if sys.platform.startswith("linux"):
        return linux_identity(pid, token)
    return dict(posix_processes(token, pid)).get(pid)


def owned_processes(token):
    if sys.platform.startswith("linux"):
        pids = [
            int(path.name) for path in Path("/proc").iterdir() if path.name.isdigit()
        ]
    else:
        return posix_processes(token)
    return [(pid, born) for pid in pids if (born := identity(pid, token)) is not None]


def signal_identity(token, pid, born, action):
    if sys.platform.startswith("linux"):
        descriptor = os.pidfd_open(pid)
        try:
            if identity(pid, token) == born:
                signal.pidfd_send_signal(descriptor, action)
        finally:
            os.close(descriptor)
    elif identity(pid, token) == born:
        os.kill(pid, action)


def signal_processes(token, processes, action, exclude_group=None):
    for pid, born in processes:
        try:
            if exclude_group is None or os.getpgid(pid) != exclude_group:
                signal_identity(token, pid, born, action)
        except ProcessLookupError:
            continue


def signal_owned(token, action=signal.SIGTERM):
    signal_processes(token, owned_processes(token), action)
