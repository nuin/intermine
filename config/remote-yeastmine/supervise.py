"""Wait for the identified FlyMine build, then supervise one isolated YeastMine run."""

import datetime
import fcntl
import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

FLYMINE_DIRECTORY = Path("/home/ec2-user/flymine-deploy")
COMPLETION = "BUILD_RELEASE_DONE v1-2026-11 rc3"
DOCKER = ["docker", "--host", "unix:///var/run/docker.sock"]


def flymine_complete(text, active):
    lines = text.strip().splitlines()
    return bool(
        lines and not active and COMPLETION in text and lines[-1].endswith("_EXIT=0")
    )


def active_flymine():
    names = subprocess.run(
        DOCKER + ["ps", "--format", "{{.Names}}"],
        check=True,
        text=True,
        stdout=subprocess.PIPE,
    ).stdout.lower()
    if any("flymine" in name and "builder" in name for name in names.splitlines()):
        return True
    for process in Path("/proc").iterdir():
        if not process.name.isdigit():
            continue
        try:
            args = (
                (process / "cmdline").read_bytes().decode(errors="replace").split("\0")
            )
            cwd = os.readlink(process / "cwd")
        except (FileNotFoundError, PermissionError, ProcessLookupError):
            continue
        if "flymine" in cwd.lower() and any(
            argument.endswith((".sh", "/gradlew", "/project_build"))
            for argument in args
        ):
            return True
    return False


def memory_available():
    for line in Path("/proc/meminfo").read_text().splitlines():
        if line.startswith("MemAvailable:"):
            return int(line.split()[1]) * 1024
    raise RuntimeError("MemAvailable is unavailable")


def capacity_ready(memory_bytes, disk_bytes):
    return memory_bytes >= 28 * 2**30 and disk_bytes >= 70 * 2**30


def report(root, state, **details):
    record = {
        "state": state,
        "time": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        **details,
    }
    temporary = root / "supervisor.tmp"
    temporary.write_text(json.dumps(record, indent=2) + "\n")
    temporary.replace(root / "supervisor.json")
    print(json.dumps(record), flush=True)


def compose(root):
    return DOCKER + [
        "compose",
        "--project-name",
        "yeastmine-java21-build",
        "--project-directory",
        str(root),
        "--env-file",
        str(root / ".env"),
        "-f",
        str(root / "config/compose.yaml"),
    ]


def wait_for_slot(root):
    deadline = time.monotonic() + 24 * 3600
    while time.monotonic() < deadline:
        log_path = max(
            FLYMINE_DIRECTORY.glob("build-release-rc3*.log"),
            key=lambda path: path.stat().st_mtime,
        )
        with log_path.open("rb") as stream:
            stream.seek(max(0, log_path.stat().st_size - 16384))
            text = stream.read().decode()
        active = active_flymine()
        memory = memory_available()
        disk = shutil.disk_usage(root).free
        if flymine_complete(text, active) and capacity_ready(memory, disk):
            report(root, "READY", memory_bytes=memory, disk_bytes=disk)
            return
        report(
            root,
            "WAITING",
            prerequisite_log=str(log_path),
            flymine_active=active,
            flymine_completed=flymine_complete(text, active),
            memory_bytes=memory,
            disk_bytes=disk,
        )
        time.sleep(60)
    raise TimeoutError("No suitable build slot within 24 hours")


def monitored_run(root, command):
    process = subprocess.Popen(command)
    deadline = time.monotonic() + 8 * 3600
    try:
        while process.poll() is None:
            if time.monotonic() >= deadline:
                raise TimeoutError(
                    "Isolated build exceeded its eight-hour runtime limit"
                )
            if (
                memory_available() < 1024**3
                or shutil.disk_usage(root).free < 10 * 1024**3
            ):
                report(root, "RESOURCE_LIMIT")
                raise RuntimeError("Host resource reserve reached")
            time.sleep(10)
        if process.returncode:
            raise subprocess.CalledProcessError(process.returncode, command)
    finally:
        if process.poll() is None:
            subprocess.run(
                DOCKER + ["stop", "--time", "90", "yeastmine-java21-import"], check=True
            )
            process.wait(timeout=120)


def main(root):
    lock = (root / ".lock").open("w")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    wait_for_slot(root)
    with (root / ".started").open("x") as marker:
        marker.write(datetime.datetime.now(datetime.timezone.utc).isoformat() + "\n")
    report(root, "BUILDING_IMAGE")
    subprocess.run(compose(root) + ["build", "builder"], check=True)
    try:
        subprocess.run(
            compose(root) + ["up", "-d", "--wait", "database", "solr"], check=True
        )
        report(root, "BUILDING_DATABASE")
        monitored_run(
            root,
            compose(root)
            + ["run", "--name", "yeastmine-java21-import", "--no-deps", "builder"],
        )
        report(root, "COMPLETE")
    finally:
        subprocess.run(compose(root) + ["stop", "-t", "90"], check=True)


def interrupted(signum, frame):
    raise SystemExit(128 + signum)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, interrupted)
    run_root = Path(sys.argv[1]).resolve()
    try:
        main(run_root)
    except Exception as error:
        report(run_root, "FAILED", error=type(error).__name__)
        raise
