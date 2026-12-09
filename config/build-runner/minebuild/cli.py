import argparse
import json
import os
import sys
from pathlib import Path

from .files import atomic_write, encoded
from .gradle import gradle_plan
from .journal import Journal
from .locks import locked
from .plan import Plan
from .runner import Runner


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(
        description="Recoverable builds on dedicated PostgreSQL"
    )
    commands = parser.add_subparsers(dest="command", required=True)
    adapter = commands.add_parser("plan-gradle")
    adapter.add_argument("--project", type=Path, required=True)
    adapter.add_argument("--policy", type=Path, required=True)
    adapter.add_argument("--output", type=Path, required=True)
    for command in ("start", "status", "preview", "resume", "pause", "pin", "unpin"):
        subparser = commands.add_parser(command)
        subparser.add_argument("run", type=Path)
        if command == "start":
            subparser.add_argument("--plan", type=Path, required=True)
        if command in ("resume", "preview", "pin", "unpin"):
            subparser.add_argument("--checkpoint", required=command in ("pin", "unpin"))
        if command == "resume":
            subparser.add_argument("--refresh", action="store_true")
    args = parser.parse_args()
    try:
        if args.command == "plan-gradle":
            if args.output.exists():
                raise FileExistsError("Plan output already exists")
            value = gradle_plan(args.project, json.loads(args.policy.read_text()))
            atomic_write(args.output, encoded(value))
            return 0
        plan = Plan.load(
            args.plan if args.command == "start" else args.run / "plan.json"
        )
        runner = Runner(args.run, plan)
        if args.command == "start":
            runner.start()
        elif args.command == "resume":
            runner.resume(args.checkpoint, args.refresh)
        elif args.command == "pause":
            atomic_write(args.run / "pause.request", b"pause\n")
        elif args.command in ("pin", "unpin"):
            with (
                locked([args.run / "run.lock"]),
                Journal(args.run / "journal.sqlite") as journal,
            ):
                journal.pin(args.checkpoint, args.command == "pin")
        else:
            result = (
                runner.status()
                if args.command == "status"
                else runner.preview(args.checkpoint)
            )
            json.dump(result, sys.stdout, indent=2)
            sys.stdout.write("\n")
        return 0
    except (OSError, ValueError, RuntimeError, KeyError, KeyboardInterrupt) as error:
        sys.stderr.write(str(error) + "\n")
        return 1
