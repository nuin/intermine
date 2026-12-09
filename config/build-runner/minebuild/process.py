import json
import os
import signal
import subprocess
import sys
import time
import uuid
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from .files import atomic_write, encoded
from .ownership import TOKEN_VARIABLE, owned_processes, signal_owned, signal_processes
from .process_scope import cleanup_signals, group_alive, leader_finished


def process_group_exists(group):
    try:
        os.killpg(group, 0)
        return True
    except ProcessLookupError:
        return False


def assert_stopped(root):
    for path in (root / "attempts").glob("*/process.json"):
        record = json.loads(path.read_text())
        if record.get("stopped") is True:
            continue
        if record.get("token"):
            stop_owned(record["token"])
        if process_group_exists(record["group"]):
            raise RuntimeError(
                "Prior build process group is still present: " + str(record["group"])
            )
        atomic_write(path, encoded({**record, "stopped": True}))


def stop_owned(token, process=None):
    with cleanup_signals():
        drain(token, process)


def drain(token, process):
    group = process.pid if process is not None and process.returncode is None else None
    for action, grace in ((signal.SIGTERM, 15), (signal.SIGKILL, 5)):
        processes = owned_processes(token)
        if group is not None:
            os.killpg(group, action)
        signal_processes(token, processes, action, exclude_group=group)
        deadline = time.monotonic() + grace
        while time.monotonic() < deadline:
            if not owned_processes(token) and (group is None or not group_alive(group)):
                if group is not None:
                    process.wait()
                return
            if action == signal.SIGKILL:
                signal_owned(token, action)
            time.sleep(0.1)
    raise RuntimeError("Attempt-owned processes did not stop")


def terminate(process, token):
    stop_owned(token, process)


@contextmanager
def interruptible():
    def interrupted(signum, frame):
        raise InterruptedError("Build interrupted by signal " + str(signum))

    previous = signal.signal(signal.SIGTERM, interrupted)
    try:
        yield
    finally:
        signal.signal(signal.SIGTERM, previous)


@dataclass
class Execution:
    directory: Path
    environment: dict
    descriptors: tuple
    guard: Callable[[], None]
    timeout: int


def run_command(command, execution, label):
    directory = execution.directory
    reader, writer = os.pipe()
    process = None
    token = uuid.uuid4().hex
    try:
        with (directory / (label + ".log")).open("xb") as log:
            process = subprocess.Popen(
                [
                    sys.executable,
                    str(Path(__file__).with_name("child.py")),
                    str(reader),
                    *command,
                ],
                cwd=directory,
                env={**execution.environment, TOKEN_VARIABLE: token},
                stdout=log,
                stderr=subprocess.STDOUT,
                start_new_session=True,
                pass_fds=(*execution.descriptors, reader),
            )
            os.close(reader)
            reader = None
            atomic_write(
                directory / "process.json",
                encoded({"group": process.pid, "token": token}),
            )
            os.write(writer, b"1")
            os.close(writer)
            writer = None
            started = time.monotonic()
            while not leader_finished(process):
                execution.guard()
                if time.monotonic() - started > execution.timeout:
                    raise TimeoutError("Stage exceeded timeout; see " + str(directory))
                time.sleep(0.25)
            if group_alive(process.pid) or owned_processes(token):
                raise RuntimeError(
                    "Stage left background processes; recovery requires them to stop"
                )
            if process.wait():
                raise RuntimeError(
                    "Stage command failed; see " + str(directory / (label + ".log"))
                )
            atomic_write(
                directory / "process.json",
                encoded({"group": process.pid, "token": token, "stopped": True}),
            )
    except BaseException:
        if process is not None:
            terminate(process, token)
            atomic_write(
                directory / "process.json",
                encoded({"group": process.pid, "token": token, "stopped": True}),
            )
        raise
    finally:
        for descriptor in (reader, writer):
            if descriptor is not None:
                os.close(descriptor)
